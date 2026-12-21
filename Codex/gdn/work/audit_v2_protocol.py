import hashlib,json,sys
root=sys.argv[1]
m=json.load(open(root+"\\work\\gdn-study\\tofu-transfer-v2-manifest.json"))
raw=open(root+"\\work\\gdn-study\\tofu-transfer-v2-manifest.json","rb").read()
lock=json.load(open(root+"\\work\\gdn-study\\v2-manifest-lock.json"))
assert hashlib.sha256(raw).hexdigest()==lock["manifest_sha256"]
assert lock["manifest_sha256"] != lock["prior_v1_manifest_sha256"]
ids=[x["episode"] for x in m["episodes"] if x["split"]=="test"]
assert len(ids)==m["test"] and len(set(ids))==len(ids)
assert all(x["split"]=="test" for x in m["episodes"] if x["episode"] in ids)
print({"manifest_sha256":hashlib.sha256(raw).hexdigest(),"prior_differs":True,"test_count":len(ids),"test_ids":ids[:3]+ids[-3:]})

