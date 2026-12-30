"""Personal 0.26.00. Integrate the public R34 still-film IDs with the PRO UI."""
from pathlib import Path

FEATURES = ()
TARGETS = ("packer/menu_builder.py", "payload/src/pro_native_menus.c",
           "payload/src/pro_menu_cancel.inc", "payload/src/gfxp_film_menu.inc",
           "payload/src/pro_hw_lut_rawconv.c")
NATIVE = (2, 4)
RAW = (19, 20)
FC_TABLE = 0x00871000  # R34 film_simulations/fc-core/0100.asm


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"field26 film: expected one {before!r}")
    return text.replace(before, after)


def builder(text):
    start = text.index("            if p_idx == PARENT_CONV_FILM:")
    end = text.index("            elif p_idx in (PARENT_FACE_EYE,", start)
    # Either pristine menu tables or the pair installed together by ra + fc.
    # Reuse the original row positions if present; all glyphs belong to PRO.
    block = '''            if p_idx == PARENT_CONV_FILM or exp_dgrp in (0x451, 0x454):
                raw26 = p_idx == PARENT_CONV_FILM
                native26 = (19, 20) if raw26 else (2, 4) if exp_dgrp == 0x451 else ()
                rows26 = [struct.unpack_from("<I", ram, r_ent + i * 8)[0] for i in range(stock_n)]
                if not stock_n or any(v in rows26 for v in range(PRO_FSIM_VAL_BASE, PRO_FSIM_VAL_BASE + PRO_FSIM_VAL_COUNT)):
                    raise ValueError(f"Film Simulation parent {p_idx} already extended or empty")
                if native26 and tuple(rows26.count(v) for v in native26) not in ((0, 0), (1, 1)):
                    raise ValueError(f"Film Simulation parent {p_idx}: partial or duplicate RA/FC")
                for k in range(PRO_FSIM_VAL_COUNT):
                    if raw26 and k in (2, 3):
                        continue
                    if not raw26 and ((k == 3 and not has_cube) or (k >= 4 and exp_dgrp == 0x454)):
                        continue
                    value26 = native26[k] if k < len(native26) else PRO_FSIM_VAL_BASE + k
                    at26 = rows26.index(value26) if value26 in rows26 else n
                    if at26 == n:
                        if n + 1 >= pool_cap:
                            raise ValueError(f"Film Simulation parent {p_idx} overflow")
                        n += 1
                    row_lbl, long_lbl, rail_ic, s36_ic, tile = k_fsim_opts[k]
                    write_entry(dst_ent_va + at26 * 8, value26, 0)
                    w = [0] * 12
                    if raw26:
                        w[1], w[3] = s36_ic, intern(row_lbl)
                    elif exp_kind == 2:
                        w[0] = struct.unpack_from("<I", ram, r_prp)[0]
                        w[4] = tile
                    else:
                        w[0] = header_msg_id
                        if p_idx in (PARENT_FS_SETTINGS, PARENT_MOV_FS_SETTINGS):
                            w[1] = rail_ic
                        w[2], w[3] = intern(row_lbl), intern(long_lbl)
                        w[4] = w[6] = s36_ic
                    write_props(dst_prp_va + at26 * 48, w)
'''
    if "PRO_FSIM_VAL_BASE + k" not in text[start:end]:
        raise ValueError("field26 film menu source changed")
    return text[:start] + block + text[end:]


def menus(text):
    # Move two unused movie Q positions to RAW, preserving total arena size.
    text = once(text, "#define CAP_CONV_FILM    22u /* 19 stock +  2 Pro + 1 sentinel (0x01522C10) */",
                "#define CAP_MOV_FS_QMENU 24u /* 19 + 4 + sentinel */\n#define CAP_CONV_FILM    24u /* 19 + RA/FC + 2 Pro + sentinel */")
    for phrase in ("CAP_FS_FN_QUICK + CAP_FS_QMENU)", "OFF_MOV_FS_QMENU + CAP_FS_QMENU)",
                   "OFF_MOV_FS_QMENU, CAP_FS_QMENU,"):
        text = once(text, phrase, phrase.replace("CAP_FS_QMENU", "CAP_MOV_FS_QMENU"))
    a = text.index("    if (p_idx == PARENT_CONV_FILM) {")
    b = text.index("    } else if (p_idx == PARENT_FACE_EYE ||", a)
    block = '''    if (p_idx == PARENT_CONV_FILM || is_film_sim_group(ps->expected_dgrp)) {
        unsigned raw = p_idx == PARENT_CONV_FILM;
        unsigned still = ps->expected_dgrp == FUJI_DGRP_FILM_SIM;
        unsigned seen = 0u;
        if (!stock_n) return 0u;
        for (unsigned i = 0; i < stock_n; ++i) {
            unsigned v = src_ent[i].item_val;
            if (v - PRO_FSIM_VAL_BASE < PRO_FSIM_VAL_COUNT) return 0u;
            unsigned mask = raw ? (v == 19u ? 1u : v == 20u ? 2u : 0u) :
                            still ? (v == 2u ? 1u : v == 4u ? 2u : 0u) : 0u;
            if (seen & mask) return 0u;
            seen |= mask;
        }
        if (seen && seen != 3u) return 0u;
        for (unsigned k = 0; k < PRO_FSIM_VAL_COUNT; ++k) {
            if (raw && (k == 2u || k == 3u)) continue;
            unsigned v = PRO_FSIM_VAL_BASE + k;
            if (k < 2u && (raw || still)) v = raw ? 19u+k : 2u+2u*k;
            if (!raw && unsupported_row(ps->expected_dgrp, v)) continue;
            unsigned at = 0;
            while (at < stock_n && src_ent[at].item_val != v) ++at;
            if (at == stock_n) {
                if (n + 1u >= ps->pool_cap) return 0u;
                at = n++;
            }
            const ProFilmSimDesc *fs = &k_pro_fsim_opts[k];
            dst_ent[at].item_val = v;
            dst_ent[at].sub_tbl = NULL;
            pro_zero_u32(dst_prp[at].w, 12u);
            if (raw) {
                dst_prp[at].w[1] = fs->small36_icon;
                dst_prp[at].w[3] = menu_intern_u32(fs->row_label);
            } else if (ps->expected_kind == 2u) {
                dst_prp[at].w[0] = dst_prp[0].w[0];
                dst_prp[at].w[4] = fs->qmenu80_icon;
            } else {
                dst_prp[at].w[0] = ps->header_msg_id;
                if (p_idx == PARENT_FS_SETTINGS || p_idx == PARENT_MOV_FS_SETTINGS)
                    dst_prp[at].w[1] = fs->rail_icon;
                dst_prp[at].w[2] = menu_intern_u32(fs->row_label);
                dst_prp[at].w[3] = menu_intern_u32(fs->long_label);
                dst_prp[at].w[4] = dst_prp[at].w[6] = fs->small36_icon;
            }
        }
'''
    text = text[:a] + block + text[b:]
    text = once(text, "        if (card_film) fs = card_film;",
                """        if (card_film) fs = card_film;
        if (disp_grp == FUJI_DGRP_FILM_SIM && fs - PRO_FSIM_VAL_BASE < 2u) fs = 0u;""")
    text = once(text, "    if (shortcut) {", """    if (disp_grp == FUJI_DGRP_FILM_SIM && item_val - PRO_FSIM_VAL_BASE < 2u)
        return 1u; /* retired still SD rows; explicit CUSTOM shortcuts remain valid */
    if (shortcut) {""")
    return once(text, "GP_IN_USE <= 21u", "GP_IN_USE <= 22u")


def cancel(text):
    return once(text, "is_film_sim_group(disp_grp) && (item_val - PRO_FSIM_VAL_BASE < 3u ||",
                """is_film_sim_group(disp_grp) &&
        !(disp_grp == FUJI_DGRP_FILM_SIM && item_val - PRO_FSIM_VAL_BASE < 2u) &&
        (item_val - PRO_FSIM_VAL_BASE < 3u ||""")


def focus(text):
    text = once(text, "is_film_sim_group(t->disp_grp) ? film : value;",
                """is_film_sim_group(t->disp_grp) &&
           !(t->disp_grp == FUJI_DGRP_FILM_SIM && film - PRO_FSIM_VAL_BASE < 2u) ? film : value;""")
    return once(once(text, "w > 21u", "w > 22u"), "old > 21u", "old > 22u")


def tables(text):
    text = once(text, "#define PRO_LUT_MONITOR_ID (PRO_HWLUT_STOCK_LUT_COUNT + 1u)",
                """#define GP_FC_ID PRO_HWLUT_STOCK_LUT_COUNT
#define GP_PERSONAL_ID (GP_FC_ID + 1u)
#define PRO_LUT_MONITOR_ID (GP_PERSONAL_ID + 1u)""")
    text = once(text, "(PRO_HWLUT_STOCK_LUT_COUNT + 2u)", "(GP_PERSONAL_ID + 2u)")
    text = once(text, "    } else if (lut_id == PRO_LUT_CONVERTED_ID) {",
                f"""    }} else if (lut_id == GP_FC_ID) {{
        *out_ptr = (void *)(uintptr_t)0x{FC_TABLE:08X}u; /* R34 FC, separate from PRO buffers */
    }} else if (lut_id == PRO_LUT_CONVERTED_ID) {{""")
    for prefix in ("*index = ", "? PRO_LUT_MONITOR_ID : ", "*out_lut_id == "):
        text = once(text, prefix + "PRO_HWLUT_STOCK_LUT_COUNT", prefix + "GP_PERSONAL_ID")
    return text.replace("under id 4.", "under id 5.").replace("a real ID4 user", "a real personal LUT user")


def apply(root: Path):
    paths = [Path(root) / name for name in TARGETS]
    edits = [fn(path.read_text(encoding="utf8"))
             for fn, path in zip((builder, menus, cancel, focus, tables), paths)]
    compile(edits[0], TARGETS[0], "exec")
    for path, data in zip(paths, edits):
        path.write_text(data, encoding="utf8", newline="\n")
