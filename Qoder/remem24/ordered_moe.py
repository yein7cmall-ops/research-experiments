"""Deterministic expert order before normalization for the locked MiniCPM5 MoE inference process only.
No parameters or installation files are modified. Attention is not split; MLPs are token-local.
"""
from types import MethodType


def install_stable(net,t):
    def stable_gate(g,x):
        flat=x.reshape(-1,g.hidden_dim)
        logits=t.nn.functional.linear(flat.float(),g.weight.float())
        scores=logits.sigmoid()
        ranked=scores+g.e_score_correction_bias
        groups=ranked.reshape(-1,g.num_group,g.num_experts//g.num_group)
        top2=groups.sort(dim=-1,descending=True,stable=True).values[:,:,:2].sum(dim=-1)
        which=top2.argsort(dim=-1,descending=True,stable=True)[:,:g.topk_group]
        allowed=t.zeros_like(top2,dtype=t.bool).scatter_(1,which,True)
        masked=groups.masked_fill(~allowed[:,:,None],float('-inf')).reshape_as(ranked)
        chosen=masked.argsort(dim=-1,descending=True,stable=True)[:,:g.top_k].contiguous()
        weight=scores.gather(1,chosen)
        if g.norm_topk_prob:weight=weight/(weight.sum(dim=-1,keepdim=True)+1.e-20)
        return logits,weight*g.routed_scaling_factor,chosen
    assert net.config.model_type=='minicpm5_moe'
    n=0
    for layer in net.model.layers:
        if hasattr(layer.mlp,'gate'):
            layer.mlp.gate.forward=MethodType(stable_gate,layer.mlp.gate);n+=1
    assert n==27


def bound_mlp(net,limit):
    def chunk(original):
        def forward(hidden_states):
            if hidden_states.shape[1]<=limit:return original(hidden_states)
            return __import__('torch').cat([original(x.contiguous())for x in hidden_states.split(limit,dim=1)],dim=1)
        return forward
    for layer in net.model.layers:
        layer.mlp.forward=chunk(layer.mlp.forward)
