"""Lossless packing for the recurrent checkpoint in the v3 Qwen audit."""

from dataclasses import dataclass
from typing import Any

import lz4.block
import numpy as np
import torch


@dataclass(frozen=True)
class PackedTensor:
    shape: tuple[int, ...]
    dtype: torch.dtype
    codec: str
    data: bytes

    @property
    def raw_bytes(self) -> int:
        return int(np.prod(self.shape)) * self.dtype.itemsize

    @classmethod
    def pack(cls, tensor: torch.Tensor) -> "PackedTensor":
        # Viewing as bytes also supports bfloat16 and preserves signed zeros
        # and NaN payloads without converting through float32.
        raw = tensor.detach().cpu().contiguous().reshape(-1).view(torch.uint8).numpy()
        planes = raw.reshape(-1, tensor.element_size()).T.copy()
        compressed = lz4.block.compress(planes, store_size=False)
        if len(compressed) < raw.nbytes:
            return cls(tuple(tensor.shape), tensor.dtype, "shuffled_lz4", compressed)
        return cls(tuple(tensor.shape), tensor.dtype, "raw", raw.tobytes())

    def unpack(self, device: str | torch.device) -> torch.Tensor:
        if self.codec == "raw":
            data = bytearray(self.data)
        elif self.codec == "shuffled_lz4":
            planes = lz4.block.decompress(
                self.data, uncompressed_size=self.raw_bytes, return_bytearray=True
            )
            data = np.frombuffer(planes, dtype=np.uint8).reshape(self.dtype.itemsize, -1).T.copy()
        else:
            raise ValueError(f"Unknown codec {self.codec}")
        if self.raw_bytes == 0:
            return torch.empty(self.shape, dtype=self.dtype, device=device)
        return torch.frombuffer(data, dtype=torch.uint8).view(self.dtype).reshape(self.shape).to(device)


def map_tensors(value: Any, transform: Any) -> Any:
    if isinstance(value, dict):
        return {key: map_tensors(child, transform) for key, child in value.items()}
    if isinstance(value, (torch.Tensor, PackedTensor)):
        return transform(value)
    return value


def packed_tensors(value: Any):
    if isinstance(value, dict):
        for child in value.values():
            yield from packed_tensors(child)
    elif isinstance(value, PackedTensor):
        yield value
