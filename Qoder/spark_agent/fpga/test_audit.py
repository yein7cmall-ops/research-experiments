"""Negative controls, not measurements: no serial I/O, no test file output."""
from functools import reduce
from operator import xor
import runpy
from pathlib import Path
import unittest
import audit_frames as af


class TestChecks(unittest.TestCase):
    # The single reset vector is specified by the circuit; not a capture.
    first = af.Record(0, 7, 1, 128, 244, (41, 41, 41), 32, 32, 0)

    def test_rom(self):
        hh = runpy.run_path(str(Path(__file__).resolve().parent.parent/'neuro'/'check_soma.py'))['hh_first']
        self.assertEqual(tuple(hh(i) for i in range(41)), af.HH)

    def test_reset(self):
        state = af.check_step(af.State(), self.first, 0, 0, False)
        self.assertEqual((state.budget, state.priority, state.loads, state.traces, state.biases),
                         (243, 1, (48,0,0), (3,0,0), (-1,0,0)))
        # First positive feedback: error=127; 254 + 63 + 15 + 7 = 339.
        self.assertEqual([w for w in state.weights if w], [205,221,254,339,339,339])

    def test_single_field_fault(self):
        for field, bad in dict(action=1, sense=3, feedback=0, prediction=0, budget=255,
                               motor=(32,41,41), dark=31, light=29, weight_sum=1).items():
            with self.subTest(field=field), self.assertRaises(af.AuditError):
                af.check_step(af.State(), self.first._replace(**{field:bad}), 0, 0, False)

    def test_xor_blind_spot(self):
        lane = bytes([60,128,244,41,41,41,32,32,0,0])
        payload = bytes.fromhex('b4000000') + 2*lane
        frame = bytearray(b'\xa5\x5a' + payload + bytes([reduce(xor, payload)]))
        self.assertEqual(af.parse_frame(frame, 0, 0, 0), (self.first,self.first))
        frame[7] ^= 128
        frame[17] ^= 128
        self.assertEqual(frame[-1], reduce(xor, frame[2:-1]))
        for bad in af.parse_frame(frame, 0, 0, 0):
            with self.assertRaisesRegex(af.AuditError, '预测值'):
                af.check_step(af.State(), bad, 0, 0, False)

    def test_input_shape(self):
        for n in (0, 27, af.SIZE-1, af.SIZE, af.SIZE+1):
            with self.assertRaises(af.AuditError):
                af.audit(bytes(n))

    def test_readout(self):
        for x in set(af.HH[2:27]):
            for y in set(af.HH[2:27]):
                if x==y:
                    self.assertEqual(af.check_readout(x,y),128)
                else:
                    p=af.check_readout(x,y)
                    self.assertEqual(p+af.check_readout(y,x),255)
                    self.assertEqual(p>128,x>y)
        self.assertEqual(af.check_readout(21, 21), 128)  # I=26 is a valid output drive
        for t in sorted(set(range(256)) - set(af.HH[2:27])):
            with self.assertRaises(af.AuditError):
                af.check_readout(t,32)


if __name__=='__main__':
    unittest.main()
