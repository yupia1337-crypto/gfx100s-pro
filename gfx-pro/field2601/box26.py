"""0.26.01, isolated BB sequence. Apply only to a fresh application source copy."""
from pathlib import Path

FEATURES = ()
TARGETS = (
    "payload/src/gfxp_blackbox_writer.inc",
    "payload/src/gfxp_blackbox.h",
    "payload/src/gfxp_capture_writer.inc",
)
VERSION = "0.26.01"
DIRECTORY = "GFXBOX"  # create at the card root alongside GFXLOG when staging
FLAG = "GFXLOG/BLACKBOX.TXT"
MARKER = b"GFXPRO-BLACKBOX-0.09.00\n"
PAGE = "A:\\" + DIRECTORY + "\\BB000001.CSV"
BASE = "run-20261230-161448-736368"


def _edit(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError("0.26.00 log source does not match: " + old)
    return text.replace(old, new)


def apply(root: Path):
    """Preserve the GP protocol, opt-in files, card owner and existing stop rules."""
    root = Path(root).resolve(strict=True)
    if BASE in root.parts:
        raise ValueError("Do not modify the baseline")
    paths = [root / rel for rel in TARGETS]
    bb, header, gp = [p.read_text(encoding="utf-8") for p in paths]
    header = _edit(header, "0.09.00 black-box ABI", "0.26.01 black-box sequence, 0.09.00 columns")
    header = _edit(header, '#define GFXP_BB_VERSION "0.09.00"',
                   f'#define GFXP_BB_VERSION "{VERSION}"\n'
                   r'#define GFXP_LOG_ROOT "A:\\GFXLOG\\"' '\n'
                   '#define GFXP_BB_PAGE "' + PAGE.replace("\\", "\\\\") + '"')
    # Only the BB data file moves. Neither flag, nor any GP path, moves with it.
    gp = _edit(gp, r'"A:\\GFXLOG\\ENABLE.TXT"', 'GFXP_LOG_ROOT "ENABLE.TXT"')
    gp = _edit(gp, r'"A:\\GFXLOG\\GP000001.CSV"', 'GFXP_LOG_ROOT "GP000001.CSV"', 2)
    bb = _edit(bb, "Optional 0.09.00, included immediately after the unmodified GP writer.",
               "0.26.01 BB pages in GFXBOX. Both opt-ins and GP pages remain in GFXLOG.")
    bb = _edit(bb, r'"A:\\GFXLOG\\BLACKBOX.TXT"', 'GFXP_LOG_ROOT "BLACKBOX.TXT"')
    bb = _edit(bb, r'"A:\\GFXLOG\\BB000001.CSV"', "GFXP_BB_PAGE", 2)
    bb = _edit(bb, "case 0x80du: case 0x80fu: return value<3u;\n    case 0x80eu: return value<4u;",
               "case 0x80fu: return value<3u;\n    case 0x80du: case 0x80eu: return value<4u;")
    # Raw contact has its own kind, separate from the AF result lane.
    header = _edit(header,"GFXP_BB_WALL = 18", "GFXP_BB_DOWN = 19, /* touch mode, initial guard */\n"
                    "    GFXP_BB_WALL = 18")
    bb = _edit(bb, "kind==GFXP_BB_WALL))", "kind==GFXP_BB_WALL || kind==GFXP_BB_DOWN))")
    bb = _edit(bb, "case GFXP_BB_FOCUS:", "case GFXP_BB_DOWN:\n"
               "        return a-1u<3u && (b==1u || (b>=12u && b<=23u));\n"
               "    case GFXP_BB_FOCUS:")
    bb = _edit(bb, "case GFXP_BB_STORAGE: return (a>=1u",
               "case GFXP_BB_STORAGE:\n"
               "        if (a==26u) return b>=1u && b<=6u;\n"
               "        return (a>=1u")
    # Let already accepted touch results and refusal details share the existing
    # short video follow-up *only* when safe back in STILL. No wake from touch.
    bb = _edit(bb, "else if (kind==GFXP_BB_VIDEO && e->a-12u<4u) BB_PUT(bb_movie_head,h+1u);",
               "else if ((kind==GFXP_BB_VIDEO && e->a-12u<4u) ||\n"
               "             (kind==GFXP_BB_FOCUS && e->a-2u<2u)) BB_PUT(bb_movie_head,h+1u);")
    for path, text in zip(paths, (bb, header, gp)):
        path.write_text(text, encoding="utf-8", newline="\n")
