import json,sys
r=json.loads(open(sys.argv[1]).readline())
for d in r["paths"]:
 for stage,p in enumerate(r["paths"][d]["probes"],1):
  a=p["methods"]["propagation"]; b=p["methods"]["rebased_propagation"]
  vals=[abs(x-y) for x,y in zip(a["target_loss"],b["target_loss"])]
  vals += [abs(a["retained_loss"]-b["retained_loss"])]
  vals += [abs(x-y) for x,y in zip(a["additional_retained_loss"],b["additional_retained_loss"])]
  print(d,stage,max(vals))

