"""0.26.00 local-only packaging for a complete, already merged RAM image.

Use the pinned Cinema fast/packed builder. No feature application or profile
selection belongs here. No card paths and no replacement of existing output.
SPDX-License-Identifier: GPL-2.0-only
"""
from importlib import util
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRO = HERE.parent
CINEMA = PRO / "field25/cinema"
VENDOR = CINEMA / "vendor/gfx100s"
SDK = VENDOR / "src/gfx_sd"
DAT = PRO.parent / "inputs/GXUP0004.DAT"
CONFIG = VENDOR / "configs/gfx100s-2.13.json"
BOOT, INIT = "FFBOOT.BIN", "FFINIT.BIN"
PAGE = 4096
MAX_IMAGE = 128 * 1024**2     # field25/cinema/build_local.unpack
MAX_STAGE = 8192


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _load(path):
    spec = util.spec_from_file_location("_gfx26_cinema_" + path.stem, path)
    mod = util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _reader():
    # The existing reader imports the local 'source' module by its short name.
    # Never import a different checkout's build.py or call its main routine.
    previous = sys.modules.get("source")
    try:
        sys.modules["source"] = _load(CINEMA / "source.py")
        reader = _load(CINEMA / "build_local.py")
    finally:
        if previous is None:
            sys.modules.pop("source", None)
        else:
            sys.modules["source"] = previous
    _require(reader.VENDOR == VENDOR and reader.DAT == DAT, "Unexpected Cinema parent")
    return reader


def _target(path):
    out = Path(path).absolute()
    # Check the volume lexically before probing an output path. All candidates
    # and private test folders must live on the project's local volume.
    _require(out.anchor.casefold() == HERE.anchor.casefold() and ".." not in out.parts
             and out != Path(out.anchor), "Expected a local staging directory")
    for directory in reversed((out, *out.parents)):
        if os.path.lexists(directory):
            _require(not directory.is_symlink() and not directory.is_junction()
                     and directory.is_dir(), "Redirected or invalid output directory")
    _require(out.resolve() == out, "Redirected output")
    _require(not any(os.path.lexists(out / name) for name in (BOOT, INIT)),
             "Refusing to overwrite an existing BIN or a partial pair")
    return out


def _build(raw, cfg):
    # Same vendor calls, order and default options as scripts/build.py, from
    # the point where the caller has already supplied the fully merged image.
    firmware = _load(SDK / "image.py").FirmwareImage(DAT, cfg)
    stock = firmware.ram()
    _require(len(stock) == cfg["ram_bytes"], "Unexpected GFX100S 2.13 input size")
    loader = _load(SDK / "loader.py").SdLoader(VENDOR, cfg)
    init = loader.build(firmware.data, raw)
    init, boot, stage = _load(SDK / "packing.py").PackedImage(VENDOR).pack(init, raw)
    init = loader.fast(init, stage)
    init = loader.early_led(init, stock)
    return init, boot, stage


def _readback(folder, init, boot, stage, raw, reader):
    _require((folder / INIT).read_bytes() == init, "FFINIT copy differs")
    packed = (folder / BOOT).read_bytes()
    _require(packed == boot, "FFBOOT copy differs")
    restored, copies, zeros = reader.unpack(packed, stage)
    _require(restored == raw, "Full RAM readback differs from the supplied image")
    used = stage["records"] + 12 * copies + 8 * zeros
    _require((used + 31) // 32 * 32 == stage["size"] <= MAX_STAGE,
             "Unexpected packed record accounting")
    return copies, zeros


def emit(image: bytearray, out: Path) -> dict:
    """Write and verify a fresh pair. Only public, non-private sizes are returned."""
    _require(isinstance(image, (bytes, bytearray)), "Expected complete RAM bytes")
    target = _target(out)
    cfg = json.loads(CONFIG.read_text("utf8"))
    _require((cfg["model"], cfg["firmware"], cfg["filename"]) == ("GFX100S", "2.13", DAT.name),
             "Unexpected Cinema model or firmware")
    _require(cfg["ram_bytes"] <= len(image) <= MAX_IMAGE, "RAM size outside readback bounds")
    raw = bytes(image)
    reader = _reader()
    init, boot, stage = _build(raw, cfg)
    _require(len(init) == reader.NAMES[INIT] and stage["raw_bytes"] == len(raw) and
             stage["packed_bytes"] == len(boot) and len(boot) % PAGE == 0 and
             0 < len(boot) <= (len(raw) + PAGE - 1) // PAGE * PAGE, "Unexpected BIN lengths")
    target.mkdir(parents=True, exist_ok=True)
    _target(target)
    with tempfile.TemporaryDirectory(dir=target, prefix=".pack26-") as temp:
        staging = Path(temp)
        for name, body in ((BOOT, boot), (INIT, init)):
            with (staging / name).open("xb") as stream:
                _require(stream.write(body) == len(body), "Short write for " + name)
                stream.flush()
                os.fsync(stream.fileno())
        _readback(staging, init, boot, stage, raw, reader)
        created = []
        try:
            for name in (BOOT, INIT):
                # Local hard links expose each complete file without replacing
                # a competing writer's output. INIT is always exposed last.
                os.link(staging / name, target / name)
                created.append(name)
            copies, zeros = _readback(target, init, boot, stage, raw, reader)
            _require(image == raw, "Input changed during packaging")
        except BaseException:
            for name in reversed(created):
                path = target / name
                if path.is_file() and not path.is_symlink() and path.samefile(staging / name):
                    path.unlink()
            raise
    return dict(model="GFX100S", firmware="2.13", loader="fast", layout="packed",
                early_green_led=True, sizes={INIT: len(init), BOOT: len(boot)},
                raw_bytes=len(raw), packed_bytes=len(boot), restored_bytes=len(raw),
                packing={k: stage[k] for k in ("address", "header", "records", "size",
                                               "raw_bytes", "packed_bytes", "workers")},
                copies=copies, zeros=zeros, stage_free_bytes=MAX_STAGE - stage["size"],
                readback="PASS", hardware="PENDING")
