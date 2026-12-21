"""自实现 LoRA —— 直接移植 v17 的纯 PyTorch 实现，不引入 peft 依赖。

与 v17 的差异：
  - 支持 snapshot / restore，用于 Pareto 回滚门（v32 需要）
  - 支持 flat 向量视图，零空间投影需要
  - LoRA 参数统一 fp32，保证 AdamW 更新数值清晰
"""
from __future__ import annotations

import math

import torch
import torch.nn as nn


class LoRALinear(nn.Module):
    def __init__(self, base: nn.Linear, r: int = 8, alpha: float = 16.0, dropout: float = 0.05):
        super().__init__()
        self.base = base
        self.base.weight.requires_grad_(False)
        if self.base.bias is not None:
            self.base.bias.requires_grad_(False)
        self.r = r
        self.scaling = alpha / r
        self.dropout = nn.Dropout(dropout)
        self.lora_A = nn.Parameter(
            torch.empty(r, base.in_features, dtype=torch.float32, device=base.weight.device)
        )
        self.lora_B = nn.Parameter(
            torch.zeros(base.out_features, r, dtype=torch.float32, device=base.weight.device)
        )
        nn.init.kaiming_uniform_(self.lora_A, a=math.sqrt(5))
        self.enabled = True

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out = self.base(x)
        if not self.enabled:
            return out
        dx = self.dropout(x.float()) @ self.lora_A.t() @ self.lora_B.t()
        return out + (dx * self.scaling).to(out.dtype)


def inject_lora(model: nn.Module, target_names=("q_proj", "k_proj", "v_proj", "o_proj"),
                r: int = 8, alpha: float = 16.0, dropout: float = 0.05) -> list[LoRALinear]:
    """给每个 attention 层的目标投影挂 LoRA。兼容 Qwen2 / Qwen3 的 model.model.layers 结构。"""
    mods: list[LoRALinear] = []
    layers = model.model.layers
    for layer in layers:
        attn = layer.self_attn
        for name in target_names:
            if not hasattr(attn, name):
                continue
            orig = getattr(attn, name)
            if not isinstance(orig, nn.Linear):
                continue
            wrapped = LoRALinear(orig, r=r, alpha=alpha, dropout=dropout)
            setattr(attn, name, wrapped)
            mods.append(wrapped)
    return mods


def set_lora_enabled(mods: list[LoRALinear], flag: bool):
    for m in mods:
        m.enabled = flag


def lora_parameters(mods: list[LoRALinear]) -> list[nn.Parameter]:
    ps: list[nn.Parameter] = []
    for m in mods:
        ps.append(m.lora_A)
        ps.append(m.lora_B)
    return ps


def snapshot(mods: list[LoRALinear]) -> list[torch.Tensor]:
    """深拷贝当前 LoRA 权重，用于回滚。"""
    return [p.detach().clone() for p in lora_parameters(mods)]


def restore(mods: list[LoRALinear], snap: list[torch.Tensor]):
    """原子恢复：一次写入全部权重，避免半回滚状态。"""
    ps = lora_parameters(mods)
    assert len(ps) == len(snap), "snapshot 长度不匹配"
    with torch.no_grad():
        for p, s in zip(ps, snap):
            p.copy_(s)


def flat_view(mods: list[LoRALinear]) -> torch.Tensor:
    """把全部 LoRA 参数摊平成一个向量，供零空间投影使用。"""
    return torch.cat([p.detach().reshape(-1) for p in lora_parameters(mods)])


def flat_grad(mods: list[LoRALinear]) -> torch.Tensor:
    """当前梯度摊平（无梯度处补 0）。"""
    parts = []
    for p in lora_parameters(mods):
        parts.append(p.grad.reshape(-1) if p.grad is not None else torch.zeros(p.numel(), device=p.device))
    return torch.cat(parts)


def assign_flat_grad(mods: list[LoRALinear], vec: torch.Tensor):
    """把摊平梯度写回各参数。"""
    i = 0
    for p in lora_parameters(mods):
        n = p.numel()
        chunk = vec[i:i + n].reshape(p.shape)
        if p.grad is None:
            p.grad = chunk.clone()
        else:
            p.grad.copy_(chunk)
        i += n


def drift(mods: list[LoRALinear], snap: list[torch.Tensor]) -> float:
    """当前权重相对快照的 L2 漂移量 —— 长程污染的锚点漂移指标。"""
    tot = 0.0
    for p, s in zip(lora_parameters(mods), snap):
        tot += float(torch.sum((p.detach() - s) ** 2))
    return math.sqrt(tot)


def save_lora(mods: list[LoRALinear], path: str):
    state = {}
    for i, m in enumerate(mods):
        state[f"layer_{i}_A"] = m.lora_A.detach().cpu()
        state[f"layer_{i}_B"] = m.lora_B.detach().cpu()
    torch.save(state, path)


def load_lora(mods: list[LoRALinear], path: str, strict: bool = True):
    state = torch.load(path, map_location="cpu")
    for i, m in enumerate(mods):
        ka, kb = f"layer_{i}_A", f"layer_{i}_B"
        if ka not in state or kb not in state:
            if strict:
                raise KeyError(f"checkpoint 缺少 {ka}/{kb}")
            continue
        m.lora_A.data.copy_(state[ka].to(m.lora_A.device))
        m.lora_B.data.copy_(state[kb].to(m.lora_B.device))
