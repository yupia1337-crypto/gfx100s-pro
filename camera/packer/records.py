# SPDX-License-Identifier: GPL-2.0-only
# Record types from Yuting Xu, hyb2_sd_pack.py.
from dataclasses import dataclass

@dataclass(frozen=True)
class OverlayRegion:
    name: str
    address: int
    data: bytes


@dataclass(frozen=True)
class PatchWord:
    name: str
    address: int
    old: int
    new: int
