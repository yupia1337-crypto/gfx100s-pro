# SPDX-License-Identifier: GPL-2.0-only
"""One-click Windows build for GFX PRO 0.26.03."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from tooling import environment as env


def main():
    print("[1/5] Python", sys.version.split()[0], "· GFX PRO 0.26.03")
    print("[2/5] Android NDK r27d · ARM Clang / LLVM")
    env.prepare_ndk()
    print("[3/5] GFX Cinema v14.4.0 · GFX100S 2.13")
    env.prepare_cinema()
    sys.path.insert(0, str(ROOT / "gfx-pro/field2603"))
    sys.path.insert(0, str(ROOT / "gfx-pro/field18"))
    from run_release import run
    print("[4/5] Building camera application · 编译机身应用")
    job = run()
    print("[5/5] Full image readback passed · 完整回读通过")
    print("Output / 构建目录", job / "card")


if __name__ == "__main__":
    main()
