"""Publication failures, no-op updates, concurrent writers and retry behavior."""
import asyncio
from pathlib import Path
import tempfile
import unittest

from publication import PublicationGate, IncompleteEdit


class Backend:
    def __init__(self):
        self.memory={"A":"old","B":"copy","C":"independent"}
        self.fail=None
        self.calls=[]

    async def read(self):
        return self.memory.copy()

    async def replace_all(self,value):
        self.memory=value.copy()
        if self.fail=="after":
            raise OSError

    async def put(self,k,v):
        self.calls.append(k)
        if self.fail=="before":
            raise OSError
        if self.fail=="drop":
            return
        if v is None:
            del self.memory[k]
        else:
            self.memory[k]=v
        if self.fail=="after":
            raise OSError
        if self.fail=="cancel":
            raise asyncio.CancelledError


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"gate.sqlite"
        self.db=Backend()
        self.gate=PublicationGate(self.db,self.path,"project")
        await self.gate.initialize()
        self.token,_=await self.gate.capture()

    async def test_noop_and_scope(self):
        self.assertEqual(await self.gate.change(self.token,{"A":"old"}),0)
        self.assertEqual(self.token,(await self.gate.capture())[0])
        other=PublicationGate(self.db,self.path,"other")
        with self.assertRaises(IncompleteEdit):
            await other.capture()
        await other.initialize()
        self.assertFalse(await other.publish(self.token,lambda: self.fail("wrong scope")))
        with self.assertRaises(ValueError):
            await self.gate.change(self.token,{"absent":"x"})

    async def test_writer_conflict(self):
        outcomes=await asyncio.gather(self.gate.change(self.token,{"A":"new"}),
                                      self.gate.change(self.token,{"B":"other"}),return_exceptions=True)
        self.assertEqual(sum(isinstance(v,ValueError) for v in outcomes),1)
        self.assertEqual(len(self.db.calls),1)
        self.assertFalse(await self.gate.publish(self.token,lambda:self.fail("old write")))

    async def test_lost_ack_after_last_write(self):
        self.db.fail="after"
        with self.assertRaises(OSError):
            await self.gate.change(self.token,{"A":None})
        self.gate=PublicationGate(self.db,self.path,"project")
        with self.assertRaises(IncompleteEdit):
            await self.gate.capture()
        self.assertEqual(await self.gate.recover(),0)
        self.assertEqual(self.db.calls,["A"])
        token,actual=await self.gate.capture()
        self.assertNotIn("A",actual)
        self.assertEqual(token[1],2)

    async def test_cancellation_and_retry(self):
        self.db.fail="cancel"
        with self.assertRaises(asyncio.CancelledError):
            await self.gate.change(self.token,{"A":None,"B":"updated"})
        with self.assertRaises(IncompleteEdit):
            await self.gate.change(self.token,{"A":"replace"})
        self.db.fail=None
        self.assertEqual(await self.gate.recover(),1)
        self.assertEqual(await self.gate.recover(),0)
        self.assertEqual(self.db.calls,["A","B"])

    async def test_external_change_refuses_recovery(self):
        self.db.fail="before"
        with self.assertRaises(OSError):
            await self.gate.change(self.token,{"A":None,"B":None})
        self.db.fail=None
        self.db.memory["C"]="someone else's change"
        with self.assertRaises(IncompleteEdit):
            await self.gate.recover()
        self.assertEqual(self.db.calls,["A"])
        self.assertEqual(self.db.memory["C"],"someone else's change")
        with self.assertRaises(IncompleteEdit):
            await self.gate.capture()

    async def test_silent_write_failure(self):
        self.db.fail="drop"
        with self.assertRaises(IncompleteEdit):
            await self.gate.change(self.token,{"A":"new"})
        self.db.fail=None
        self.assertEqual(await self.gate.recover(),1)
        self.db.memory["B"]="changed"
        with self.assertRaises(IncompleteEdit):
            await self.gate.capture()

    async def test_fence_before_resync_lost_ack(self):
        saved=self.db.memory.copy()
        self.db.memory["A"]="old snapshot"
        with self.assertRaises(IncompleteEdit):
            await self.gate.resync(self.db.memory)
        self.db.fail="after"
        with self.assertRaises(OSError):
            await self.gate.resync(saved)
        replacement=PublicationGate(self.db,self.path,"project")
        self.assertFalse(await replacement.publish(self.token,lambda:self.fail("pre-restore token")))
        fresh,read=await replacement.capture()
        self.assertEqual(read,saved)
        self.assertEqual(fresh[1],self.token[1]+1)


if __name__=="__main__":
    unittest.main(verbosity=2)
