"""Offline regression. --project also uses the two named local camera JPEGs
and the 0.17.03 package tables. Never enumerates or opens a video source.
SPDX-License-Identifier: GPL-2.0-only
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import unittest

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageOps

if __package__:
    from .live_analysis import VERSION, VERDICTS, analyze, analyze_burst
else:
    from live_analysis import VERSION, VERDICTS, analyze, analyze_burst

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
SIZE = (800, 600)


def palette():
    html = (HERE / "target.html").read_text("utf8")
    values = re.findall(r'<i style="background:#([0-9a-f]{6})"></i>', html)
    if (len(values) != 48 or len(set(values)) != 48 or VERSION not in html
            or re.search(r"<script|\b(?:src|href)\s*=|url\(", html, re.I)):
        raise ValueError("Expected a self-contained 48-colour HTML target")
    return np.frombuffer(bytes.fromhex("".join(values)), dtype=np.uint8).reshape(48, 3)


def picture(rgb):
    pixels = np.rint(rgb).clip(0, 255).astype(np.uint8)
    return Image.frombytes("RGB", (8, 6), pixels.tobytes()).resize(SIZE, Image.Resampling.NEAREST)


def compressed(im, quality=72):
    """Approximate capture compression on synthetic frames, always in RAM."""
    with BytesIO() as stream:
        im.save(stream, "JPEG", quality=quality, subsampling=2)
        stream.seek(0)
        with Image.open(stream, formats=("JPEG",)) as result:
            return result.copy()


def flagged(im, seq, origin="SIM", **extra):
    out = im.copy()
    out.info["gfx_live"] = dict(seq=seq, elapsed_s=seq/10, origin=origin,
                                filename="not-for-export.jpg", device="private-device", **extra)
    return out


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = picture(palette())
        cls.old = ImageOps.colorize(cls.base.convert("L"), (12, 5, 0), (250, 235, 190))
        cls.look = ImageEnhance.Color(cls.base).enhance(1.45)
        cls.dark = Image.new("RGB", SIZE, (16, 16, 16))

    def expect(self, expected, candidate, *, ref=None, **kwargs):
        check = analyze_burst if isinstance(candidate, (tuple, list)) else analyze
        result = check(self.base if ref is None else ref, candidate, **kwargs)
        self.assertIn(result["verdict"], VERDICTS)
        self.assertEqual(result["verdict"], expected, result)
        self.assertRegex(result["reason"], "[一-龥]")
        encoded = json.dumps(result, allow_nan=False, ensure_ascii=False)
        self.assertEqual(json.loads(encoded), result)
        self.assertNotRegex(encoded, "not-for-export|private-device|sensitive-exif")
        return result["metrics"]


class Synthetic(Comparison):
    def test_black_overlay_and_dark_baseline(self):
        occluded = self.dark.copy()
        ImageDraw.Draw(occluded).rectangle((0, 0, 125, 599), fill=(235, 232, 200))
        self.expect("black", occluded, previous=self.old, confirmed=self.look)
        self.expect("black", Image.new("RGB", SIZE))
        # 0.16.00 failure shape: the menu stays visible while the scene goes dark.
        for region, box in (("right", (0, 0, 360, 600)), ("left", (440, 0, 800, 600))):
            screen = self.dark.copy()
            screen.paste(self.base.crop(box), box)
            m = self.expect("black", screen)
            self.assertEqual(m["black_region"], region)
            self.expect("near_reference", screen.copy(), ref=screen)
        self.expect("incomparable", self.dark, ref=self.dark)
        self.expect("incomparable", Image.new("RGB", SIZE, "#eeeeee"))
        self.expect("incomparable", self.base, ref=Image.new("RGB", SIZE, "#777777"))

    def test_structure_and_exposure(self):
        for amount in (.55, .8, .90, 1.09, 1.2, 1.5):
            with self.subTest(brightness=amount):
                m = self.expect("incomparable", ImageEnhance.Brightness(self.base).enhance(amount))
                self.assertEqual(m["alignment"]["candidate"]["issue"], "exposure")
        for altered in (ImageChops.offset(self.base, 35, 0), ImageOps.flip(self.base),
                        ImageOps.mirror(self.base), self.base.crop((72, 62, 730, 536)).resize(SIZE)):
            self.expect("incomparable", altered)
        moved = self.base.copy()
        ImageDraw.Draw(moved).rectangle((280, 230, 530, 410), fill=(24, 25, 26))
        self.expect("incomparable", moved)
        self.expect("incomparable", self.look, confirmed=ImageOps.flip(self.look))
        self.expect("incomparable", self.look, previous=self.dark, confirmed=self.look)

    def test_noise_small_motion_and_overlay(self):
        photo = compressed(ImageChops.offset(self.base, 8, -4), 65)
        ImageDraw.Draw(photo).rectangle((0, 0, 799, 49), fill=(0, 0, 0))
        m = self.expect("near_reference", photo)
        self.assertEqual((m["alignment"]["candidate"]["dx"], m["alignment"]["candidate"]["dy"]), (2, -1))
        noise = np.random.default_rng(18).normal(0, 3, (600, 800, 3))
        noisy = Image.fromarray((np.asarray(self.base)+noise).round().clip(0, 255).astype("uint8"))
        self.expect("near_reference", noisy)
        self.expect("near_reference", self.base.copy(), previous=self.old, confirmed=self.base)
        self.expect("inconclusive", ImageEnhance.Color(self.base).enhance(1.1))

    def test_two_controls_and_no_guess(self):
        strong = compressed(self.look)
        brown = compressed(self.old)
        self.expect("color_changed", strong)
        self.expect("color_changed", strong, previous=self.old)
        self.expect("matches_previous", brown, previous=self.old)
        self.expect("matches_previous", brown, previous=self.old, confirmed=self.look)
        self.expect("matches_confirmed", strong, confirmed=self.look)
        self.expect("matches_confirmed", strong, previous=self.old, confirmed=self.look)
        # The previous and confirmed controls can be effectively identical.
        self.expect("inconclusive", strong, previous=self.look.copy(), confirmed=self.look)
        similar = ImageEnhance.Color(self.look).enhance(1.04)
        self.expect("inconclusive", strong, previous=similar, confirmed=self.look)
        midway = Image.blend(self.old, self.look, .5)
        self.expect("color_changed", midway, previous=self.old, confirmed=self.look)
        # Opposite colour changes have the same global mean. Tiles must see both.
        rgb = palette().astype(int)
        rgb[:, 0] += np.tile([16, -16], 24)
        self.expect("color_changed", picture(rgb))

    def test_source_guards_and_privacy(self):
        c = flagged(self.look, 3)
        c.info["exif"] = b"sensitive-exif"
        original = dict(c.info)
        self.expect("matches_confirmed", c, ref=flagged(self.base, 1),
                    previous=flagged(self.old, 2), confirmed=flagged(self.look, 4))
        self.assertEqual(c.info, original)
        self.expect("incomparable", c, ref=flagged(self.base, 1, "USB"))
        self.expect("incomparable", flagged(self.dark, 2, standby=True))
        self.expect("inconclusive", flagged(self.look, 3, freeze_candidate=True), confirmed=self.look)
        self.expect("inconclusive", c, confirmed=flagged(self.look, 3))
        self.expect("black", flagged(self.dark, 4, freeze_candidate=True))

    def test_burst(self):
        live = [flagged(compressed(self.look, q), n) for n, q in enumerate((92, 74, 60), 2)]
        control = dict(previous=flagged(self.old, 1), confirmed=flagged(self.look, 5))
        m = self.expect("matches_confirmed", live, **control)
        self.assertTrue(m["burst"]["stable"])
        self.expect("inconclusive", live[::-1], **control)
        self.expect("inconclusive", [self.old, self.old, self.look], **control)
        m = self.expect("inconclusive", [self.look, self.old, self.look])
        self.assertEqual(m["burst"]["drift_pair"], [1, 2])
        m = self.expect("black", [self.look, self.dark, self.look])
        self.assertEqual(m["burst"]["sample"], 2)
        self.expect("incomparable", [self.look, ImageOps.flip(self.base), self.look])

    def test_contract(self):
        with self.assertRaises(TypeError):
            analyze(self.base, b"raw")
        for invalid in (self.base.convert("L"), self.base.convert("RGBA"), self.base.resize((640, 480))):
            with self.assertRaises(ValueError):
                analyze(self.base, self.look, previous=invalid)
        for invalid in ([], [self.look]*2, [self.look]*10, iter([self.look]*3)):
            with self.assertRaises(ValueError):
                analyze_burst(self.base, invalid)


class Archive(Comparison):
    def test_packaged_looks(self):
        # Reuse the existing PC reference interpolation. This is a synthetic
        # chart, not a camera observation and not the algorithm under test.
        sys.path.insert(0, str(PROJECT/"field1504"))
        try:
            from scene_check import LOOKS, evaluate, table
        finally:
            sys.path.pop(0)
        directory = PROJECT/"packages/0.17.03/card/LUTS"
        source = palette().astype(float)
        targets = {k: picture(evaluate(table(directory/name), source)) for k, name in LOOKS.items()}
        self.assertEqual(set(targets), {"RA", "FC", "W+"})
        for k, target in targets.items():
            current = compressed(target)
            m = self.expect("color_changed", current)
            print(f"SIM 0.17.03 {k} chroma={m['chroma']:.2f} coverage={m['color_fraction']:.1%}")
            for old in [self.old, *(v for code, v in targets.items() if k != code)]:
                self.expect("matches_previous", compressed(old), previous=old, confirmed=target)
                self.expect("matches_confirmed", current, previous=old, confirmed=target)
            third = [v for code, v in targets.items() if k != code]
            self.expect("color_changed", current, previous=third[0], confirmed=third[1])

    def test_known_camera_jpegs(self):
        root = PROJECT/"field16/usb/sessions/20261227-211401-316236/photos"

        def read(number):
            path = root/f"_DSF{number:04d}.JPG"
            self.assertEqual(path.resolve(strict=True), path)
            with Image.open(path, formats=("JPEG",)) as im:
                self.assertEqual(im.size, (11648, 8736))
                self.assertEqual(im.mode, "RGB")
                im.draft("RGB", (1456, 1092))
                self.assertEqual(im.size, (1456, 1092))
                return im.copy()

        first, second = read(66), read(67)
        self.expect("near_reference", first.copy(), ref=first)
        self.expect("near_reference", second.copy(), ref=second)
        m = self.expect("color_changed", second, ref=first)
        a = m["alignment"]["candidate"]
        self.assertGreater(a["scene_corr"], .95)
        print(f"ARCHIVE 0.16.00 STD to FC JPEG only, scene_corr={a['scene_corr']:.4f} "
              f"rgb_mae={m['rgb_mae']:.2f} chroma={m['chroma']:.2f} color_changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", action="store_true", help="Also check the local 0.17.03 tables and 0.16.00 JPEG pair")
    args = parser.parse_args()
    cases = [Synthetic, Archive] if args.project else [Synthetic]
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in cases)
    if not unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    print("PASS ANALYSIS", VERSION)


if __name__ == "__main__":
    main()
