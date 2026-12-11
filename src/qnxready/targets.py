"""QNX 8.0 target descriptions.

Only 64-bit targets are listed: QNX SDP 8.0 builds aarch64le and x86_64 images.
Each entry carries the compiler variant qcc needs, the extra link libraries, and
the run recipe.  The recipes are templates with ${...} placeholders; nothing is
executed by the checker itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class Target:
    key: str
    name: str
    gcc_arch: str            # qcc -V value
    qemu_machine: str        # "" when the target is not emulated
    board: str               # hardware description
    deploy: str              # "qemu" or "ssh"
    notes: str


TARGETS: Dict[str, Target] = {
    "qemu-x86_64": Target(
        key="qemu-x86_64",
        name="QEMU x86_64 (no hardware needed)",
        gcc_arch="gcc_ntox86_64",
        qemu_machine="x86_64",
        board="QEMU virtual machine",
        deploy="qemu",
        notes="Fastest loop: build an IFS and boot it with -kernel. Works on any host.",
    ),
    "rpi5": Target(
        key="rpi5",
        name="Raspberry Pi 5 (aarch64le)",
        gcc_arch="gcc_ntoaarch64le",
        qemu_machine="aarch64",
        board="Raspberry Pi 5",
        deploy="ssh",
        notes="QNX Everywhere documents the Pi 5 image; deploy over the network.",
    ),
    "aarch64le-generic": Target(
        key="aarch64le-generic",
        name="Generic aarch64le board",
        gcc_arch="gcc_ntoaarch64le",
        qemu_machine="aarch64",
        board="any aarch64 board with a QNX BSP",
        deploy="ssh",
        notes="Use your BSP's startup binary in the image build file.",
    ),
}

DEFAULT_TARGET = "qemu-x86_64"


def get(key: Optional[str]) -> Target:
    if not key:
        return TARGETS[DEFAULT_TARGET]
    if key not in TARGETS:
        raise KeyError(f"unknown target '{key}'. Known targets: {', '.join(TARGETS)}")
    return TARGETS[key]


def keys() -> List[str]:
    return list(TARGETS)
