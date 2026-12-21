import sys, torch
root=sys.argv[1]
sys.path[:0]=[root+"\\work\\unwrite-triton37",root+"\\work\\unwrite-gdn-env",root+"\\work\\unwrite-upstream\\unwrite"]
import gdn_sequential_sota as s
x=s.RebasedPropagationTracker.__new__(s.RebasedPropagationTracker)
x.runner=None; x.propagator=None; x.cache={"h":torch.zeros(1,1,2,2)}
x.saved_differences={0:[torch.ones(1,1,2,2)],1:[torch.ones(1,1,2,2)*2]}
x.gain=.06; x.count=0
x.delete(0)
print("after1",x.cache["h"],x.count)
x.delete(1)
print("after2",x.cache["h"],x.count)

