import json, sys
r=json.loads(open(sys.argv[1]).readline())
base="rank32_every64"
methods=["rank32_every64","rebased_0.060","propagation","rank_propagation"]
for m in methods:
 n=d=ae=0
 for path in r["paths"].values():
  q=path["probes"][-1]; ref=q["reference"]; orig=q["no_edit"]; score=q["methods"][m]
  for j in q["deleted"]:
   n += ref["target_loss"][j]-score["target_loss"][j]
   ae += abs(ref["target_loss"][j]-score["target_loss"][j])
   d += ref["target_loss"][j]-orig["target_loss"][j]
 print(m, "signed_residual_pct",100*n/d,"absolute_target_error_pct",100*ae/d)

