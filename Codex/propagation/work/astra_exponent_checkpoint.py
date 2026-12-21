"""GPU-resident lossless BF16 checkpoint for eager Qwen v3 replay.

Each 128-value tile stores the sign and seven fraction bits verbatim. Four
neighboring exponents are encoded into 0..4 bytes using their offsets from
the tile minimum, in widths of 0, 2, 4, 6 or 8 bits per exponent. An int32
offset directory and the tile minimum make each tile independently decodable.
No floating-point arithmetic occurs in either codec kernel.
"""

from dataclasses import dataclass
from weakref import WeakSet

import torch
import triton
import triton.language as tl


TILE = 128


@triton.jit
def _address(source, i, block, B: tl.constexpr, conv: tl.constexpr, recurrent: tl.constexpr):
    if conv:
        period = conv + recurrent
        layer = (block * B) // period
        slot = ((block * B) % period) >= conv
        base = tl.load(source + layer * 2 + slot.to(tl.int32)).to(tl.pointer_type(tl.uint16))
        return base + (i % period) - tl.where(slot, conv, 0)
    else:
        return source + i


@triton.jit
def _measure(source, sizes, n: tl.constexpr, B: tl.constexpr, conv: tl.constexpr = 0,
             recurrent: tl.constexpr = 0):
    block = tl.program_id(0)
    i = block * B + tl.arange(0, B)
    upper = (tl.load(_address(source, i, block, B, conv, recurrent), i < n, other=0).to(tl.int32) >> 7) & 255
    low = tl.min(tl.where(i < n, upper, 255), 0)
    spread = tl.max(upper, 0) - low
    # Number of bytes required for a group of four exponents.
    width = ((spread > 0).to(tl.int32) + (spread > 3).to(tl.int32)
             + (spread > 15).to(tl.int32) + (spread > 63).to(tl.int32))
    tl.store(sizes + block + 1, 1 + B + (B // 4) * width)


@triton.jit
def _pack(source, offsets, data, n: tl.constexpr, B: tl.constexpr, conv: tl.constexpr = 0,
          recurrent: tl.constexpr = 0):
    block = tl.program_id(0)
    i = block * B + tl.arange(0, B)
    word = tl.load(_address(source, i, block, B, conv, recurrent), i < n, other=0).to(tl.uint32)
    e = (word >> 7) & 255
    low = tl.min(tl.where(i < n, e, 255), 0)
    begin = tl.load(offsets + block)
    width = (tl.load(offsets + block + 1) - begin - B - 1) // (B // 4)
    tl.store(data + begin, low.to(tl.uint8))
    sign_frac = ((word >> 8) & 128) | (word & 127)
    tl.store(data + begin + 1 + tl.arange(0, B), sign_frac.to(tl.uint8))
    residual = tl.where(i < n, e - low, 0)
    lane = tl.arange(0, B) % 4
    groups = tl.sum(tl.reshape(residual << (lane * width * 2), (B // 4, 4)), 1)
    for plane in tl.static_range(4):
        ptr = data + begin + 1 + B + plane * (B // 4) + tl.arange(0, B // 4)
        tl.store(ptr, (groups >> (plane * 8)).to(tl.uint8), plane < width)


@triton.jit
def _unpack(offsets, data, destination, n: tl.constexpr, B: tl.constexpr, conv: tl.constexpr = 0,
            recurrent: tl.constexpr = 0):
    block = tl.program_id(0)
    lane = tl.arange(0, B)
    begin = tl.load(offsets + block)
    width = (tl.load(offsets + block + 1) - begin - B - 1) // (B // 4)
    low = tl.load(data + begin).to(tl.uint32)
    sign_frac = tl.load(data + begin + 1 + lane).to(tl.uint32)
    groups = tl.full((B,), 0, tl.uint32)
    for plane in tl.static_range(4):
        ptr = data + begin + 1 + B + plane * (B // 4) + lane // 4
        groups = groups | (tl.load(ptr, plane < width, other=0).to(tl.uint32) << (plane * 8))
    e = low + ((groups >> ((lane % 4) * 2 * width)) & ((1 << (width * 2)) - 1))
    word = ((sign_frac & 128) << 8) | (e << 7) | (sign_frac & 127)
    i = block * B + lane
    tl.store(_address(destination, i, block, B, conv, recurrent), word.to(tl.uint16), i < n)


@triton.jit
def _copy_raw(addresses, raw, n: tl.constexpr, B: tl.constexpr, conv: tl.constexpr,
              recurrent: tl.constexpr, restore: tl.constexpr):
    block = tl.program_id(0)
    i = block * B + tl.arange(0, B)
    address = _address(addresses, i, block, B, conv, recurrent)
    if restore:
        tl.store(address, tl.load(raw + i))
    else:
        tl.store(raw + i, tl.load(address))


@dataclass
class Frame:
    payload: torch.Tensor
    offsets: torch.Tensor | None
    count: int

    @property
    def nbytes(self):
        return self.payload.nbytes + (self.offsets.nbytes if self.offsets is not None else 0)

    @classmethod
    def pack(cls, words):
        """Take ownership of a freshly gathered, contiguous GPU uint16 vector."""
        assert words.is_cuda and words.dtype == torch.uint16 and words.is_contiguous()
        n = words.numel()
        if n >= 1 << 29:
            raise ValueError("single frame too large for 32-bit offsets")
        blocks = triton.cdiv(n, TILE)
        if blocks == 0:
            return cls(words, None, 0)
        sizes = torch.empty(blocks + 1, device=words.device, dtype=torch.int32)
        sizes[:1].zero_()
        _measure[(blocks,)](words, sizes, n, TILE, num_warps=4)
        offsets = torch.cumsum(sizes, 0, dtype=torch.int32)
        encoded = int(offsets[-1].item())
        if encoded + offsets.nbytes >= words.nbytes:
            return cls(words, None, n)
        payload = torch.empty(encoded, device=words.device, dtype=torch.uint8)
        _pack[(blocks,)](words, offsets, payload, n, TILE, num_warps=4)
        return cls(payload, offsets, n)

    def unpack(self):
        if self.offsets is None:
            return self.payload
        words = torch.empty(self.count, dtype=torch.uint16, device=self.payload.device)
        _unpack[(triton.cdiv(self.count, TILE),)](self.offsets, self.payload, words,
                                                  self.count, TILE, num_warps=4)
        return words


@dataclass(frozen=True)
class Span:
    start: int
    length: int
    shape: tuple


def _walk(state, fn):
    if isinstance(state, dict):
        return {key: _walk(child, fn) for key, child in state.items()}
    return fn(state)


@dataclass
class Snapshot:
    tree: dict
    frame: Frame
    additional_tensor_bytes: int

    @property
    def nbytes(self):
        return self.frame.nbytes + self.additional_tensor_bytes

    @classmethod
    def pack(cls, state):
        vectors = []
        n = other_bytes = 0

        def take(leaf):
            nonlocal n, other_bytes
            if not isinstance(leaf, torch.Tensor):
                return leaf
            if leaf.dtype != torch.bfloat16:
                other_bytes += leaf.nbytes
                return leaf.detach().clone()
            vector = leaf.detach().reshape(-1).view(torch.uint16)
            vectors.append(vector)
            span = Span(n, vector.numel(), tuple(leaf.shape))
            n += vector.numel()
            return span

        tree = _walk(state, take)
        if not vectors:
            raise ValueError("no BF16 tensors in checkpoint")
        return cls(tree, Frame.pack(torch.cat(vectors)), other_bytes)

    def unpack(self):
        flat = self.frame.unpack().view(torch.bfloat16)

        def restore(leaf):
            if isinstance(leaf, Span):
                return flat.narrow(0, leaf.start, leaf.length).view(leaf.shape)
            return leaf

        return _walk(self.tree, restore)


def pack_cache(model, cache, audit):
    """Borrow cache tensors until pack returns; the frame owns its storage."""
    state = {}
    for i, kind in enumerate(audit._layer_types(model)):
        if kind == "linear_attention":
            layer = cache.layers[i]
            state[i] = {field: getattr(layer, field) for field in (
                "conv_states", "recurrent_states", "has_previous_state",
                "is_conv_states_initialized", "is_recurrent_states_initialized")}
    owner = audit._rope_owner(model)
    return Snapshot.pack({"length": audit._cache_length(cache), "linear": state,
                          "rope_deltas": None if owner is None else owner.rope_deltas})


FLAGS = ("has_previous_state", "is_conv_states_initialized", "is_recurrent_states_initialized")


def _is_dense(t):
    step = 1
    for stride, size in sorted((st, sz) for st, sz in zip(t.stride(), t.shape) if sz > 1):
        if stride != step:
            return False
        step *= size
    return True


@dataclass(eq=False, frozen=True)
class DirectCheckpoint:
    frame: Frame
    length: int
    flags: tuple
    rope: torch.Tensor | None
    signature: tuple

    @property
    def nbytes(self):
        return self.frame.nbytes + (0 if self.rope is None else self.rope.nbytes)


class DirectPlan:
    """Bind stable eager-cache storage. GPU kernels gather/scatter physical words.

    The plan's GPU pointer table is shared by snapshots on this live cache.
    Only initialized, dense BF16 fields with identical per-layer layouts and
    tile-aligned element counts are eligible for this specialized fast path.
    Each plan belongs to one live cache. The caller may append to its current
    history and rewind through this plan. External changes that can alter an
    existing checkpoint's KV prefix, including beam reordering, require a new plan. Checkpoints from
    another plan and invalidated descendants are rejected before mutation.
    """

    def __init__(self, model, cache, audit):
        self.model, self.cache, self.audit = model, cache, audit
        ids = [i for i, kind in enumerate(audit._layer_types(model)) if kind == "linear_attention"]
        self.layers = [cache.layers[i] for i in ids]
        fields = [t for layer in self.layers for t in (layer.conv_states, layer.recurrent_states)]
        if not fields or any(t is None or t.dtype != torch.bfloat16 or not t.is_cuda
                             or t.device != fields[0].device or not _is_dense(t) for t in fields):
            raise ValueError("direct plan requires initialized dense BF16 fields on one GPU")
        layouts = [(tuple(t.shape), t.stride()) for t in fields]
        if any(layout != layouts[i % 2] for i, layout in enumerate(layouts)):
            raise ValueError("per-layer cache layouts differ")
        self.conv, self.recurrent = (t.numel() for t in fields[:2])
        if self.conv <= 0 or self.recurrent <= 0 or self.conv % TILE or self.recurrent % TILE:
            raise ValueError("unsupported tile alignment")
        self.n = (self.conv + self.recurrent) * len(self.layers)
        if self.n >= 1 << 29:
            raise ValueError("single frame too large for 32-bit offsets")
        self.blocks = self.n // TILE
        self.signature = (tuple(ids), tuple(layouts[:2]), str(fields[0].device))
        self.pointers = [t.data_ptr() for t in fields]
        self.device = fields[0].device
        self.addresses = torch.tensor(self.pointers, dtype=torch.int64, device=self.device)
        self._active = WeakSet()

    def _validate(self):
        ptrs = [t.data_ptr() for layer in self.layers for t in (layer.conv_states, layer.recurrent_states)]
        if ptrs != self.pointers:
            raise RuntimeError("live cache storage changed; build a fresh plan")

    def pack(self):
        self._validate()
        sizes = torch.empty(self.blocks + 1, dtype=torch.int32, device=self.device)
        sizes[:1].zero_()
        _measure[(self.blocks,)](self.addresses, sizes, self.n, TILE,
                                 self.conv, self.recurrent, num_warps=4)
        offsets = torch.cumsum(sizes, 0, dtype=torch.int32)
        encoded = int(offsets[-1].item())
        if encoded + offsets.nbytes < self.n * 2:
            payload = torch.empty(encoded, dtype=torch.uint8, device=self.device)
            _pack[(self.blocks,)](self.addresses, offsets, payload, self.n, TILE,
                                  self.conv, self.recurrent, num_warps=4)
        else:
            offsets = None
            payload = torch.empty(self.n, dtype=torch.uint16, device=self.device)
            _copy_raw[(self.blocks,)](self.addresses, payload, self.n, TILE, self.conv,
                                      self.recurrent, False, num_warps=4)
        flags = tuple(tuple(bool(getattr(layer, f)) for f in FLAGS) for layer in self.layers)
        owner = self.audit._rope_owner(self.model)
        rope = None if owner is None or owner.rope_deltas is None else owner.rope_deltas.detach().clone()
        checkpoint = DirectCheckpoint(Frame(payload, offsets, self.n), self.audit._cache_length(self.cache),
                                      flags, rope, self.signature)
        self._active.add(checkpoint)
        return checkpoint

    @torch.inference_mode()
    def restore(self, checkpoint):
        if checkpoint not in self._active:
            raise ValueError("checkpoint is from a different plan or an invalidated branch")
        self._validate()
        if checkpoint.signature != self.signature:
            raise ValueError("saved and live cache layouts differ")
        if self.audit._cache_length(self.cache) < checkpoint.length:
            raise ValueError("cannot restore beyond the current cache length")
        self.cache.crop(checkpoint.length)
        frame = checkpoint.frame
        if frame.offsets is None:
            _copy_raw[(self.blocks,)](self.addresses, frame.payload, self.n, TILE, self.conv,
                                      self.recurrent, True, num_warps=4)
        else:
            _unpack[(self.blocks,)](frame.offsets, frame.payload, self.addresses, self.n,
                                    TILE, self.conv, self.recurrent, num_warps=4)
        for layer, flags in zip(self.layers, checkpoint.flags):
            for key, value in zip(FLAGS, flags):
                setattr(layer, key, value)
        owner = self.audit._rope_owner(self.model)
        if owner is not None:
            owner.rope_deltas = None if checkpoint.rope is None else checkpoint.rope.detach().clone()
        if self.audit._cache_length(self.cache) != checkpoint.length:
            raise RuntimeError("cache length restore failed")
        for descendant in tuple(self._active):
            if descendant.length > checkpoint.length:
                self._active.discard(descendant)
