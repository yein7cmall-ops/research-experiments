"""定位训练阶段卡点。逐步打印，每步 flush。"""
import json
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from engine import train_on_examples, generate_adversarial, encode_prompt, make_source_prompt, format_source_history
from lora_core import inject_lora, lora_parameters

b = json.load(open("datasets.json", encoding="utf-8"))
d_src = tuple(b["meta"]["desc_source"])
tok = AutoTokenizer.from_pretrained("models/Qwen2.5-1.5B-Instruct")
m = AutoModelForCausalLM.from_pretrained("models/Qwen2.5-1.5B-Instruct", dtype=torch.bfloat16, device_map="cuda:0")
m.eval()
pad = tok.pad_token_id or tok.eos_token_id
iA = tok.encode("A", add_special_tokens=False)[0]
iB = tok.encode("B", add_special_tokens=False)[0]
mods = inject_lora(m, r=8, alpha=16.0)
print("STEP lora ok", len(mods), flush=True)

# 手工构一条样本，看 encode 是否慢
it = b["source_risk"]["anchor"][0]
hist = format_source_history(it["utterances"], 0, is_focal_only=True)
t = time.time()
ids = encode_prompt(tok, make_source_prompt(hist, False, d_src))
print(f"STEP encode ok {time.time()-t:.2f}s len={len(ids)}", flush=True)

ex = [{"ids_f": ids, "ids_s": ids, "label": it["label"], "weight": 1.0}]
print("STEP about to train 1 example", flush=True)
t = time.time()
tr = train_on_examples(m, tok, ex, pad, iA, iB, mods, lr=1.5e-4, bs=4)
print(f"STEP train1 ok {time.time()-t:.2f}s loss={tr['loss']:.4f}", flush=True)

# 4 条样本一个 batch
ex4 = ex * 4
t = time.time()
tr = train_on_examples(m, tok, ex4, pad, iA, iB, mods, lr=1.5e-4, bs=4)
print(f"STEP train4 ok {time.time()-t:.2f}s loss={tr['loss']:.4f}", flush=True)

t = time.time()
l = generate_adversarial(m, tok, "早呀，上次你推荐的那家米线我周末去吃了。")
print(f"STEP gen ok {time.time()-t:.2f}s lines={len(l)}", flush=True)

print(f"PEAK {torch.cuda.max_memory_allocated()/1024**3:.2f} GB", flush=True)
print("ALL DONE", flush=True)
