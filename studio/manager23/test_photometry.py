"""Controlled optical test at fixed exposure, with two explicit negative controls."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
import unittest
import numpy as np
from PIL import Image
from pathlib import Path
import tempfile
import lab,store,observe,optic_target


def chart_case(dest,mode):
    pic=optic_target.pattern()
    reference=dest/"00-reference.jpg"
    if not reference.exists():pic.save(reference,quality=98,subsampling=0)
    alt=dest/(mode+".jpg")
    output=lab.develop(pic,lab.Recipe(red=3 if mode in ("red","both","reverse") else 0,
                                     glow=3 if mode in ("bloom","both") else 0))[0]
    if mode=="reverse":
        val=np.asarray(pic).astype(np.int16)
        diff=np.asarray(output)-val
        output=Image.fromarray(np.clip(val+diff[:,:,::-1],0,255).astype(np.uint8))
    if mode=="tint":
        output=Image.fromarray(np.minimum(np.asarray(output,dtype=int)+[24,0,0],255).astype(np.uint8))
    output.save(alt,quality=98,subsampling=0)
    return observe.compare(reference,alt)


class Photometry(unittest.TestCase):
    def test_controlled_jpeg(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            rows={}
            for m in ("idle","red","bloom","both","reverse","tint"):
                pair=chart_case(root,m)
                rows[m]=pair
                self.assertTrue(pair["comparable"])
                self.assertEqual(len(pair["regions"]),12)
                print(m,*(pair[k] for k in ("red_halo","blue_halo","glow","common_gain")))
            for mode in ("tint","idle"):
                self.assertLess(abs(rows[mode]["red_halo"]),1)
                self.assertLess(abs(rows[mode]["common_gain"]),1)
            self.assertGreater(rows["red"]["red_halo"],14)
            self.assertLess(rows["red"]["blue_halo"],-6)
            self.assertGreater(rows["reverse"]["blue_halo"],14)
            self.assertIn("蓝色增强",rows["reverse"]["optical_hint"])
            self.assertLess(abs(rows["bloom"]["red_halo"]),1)
            self.assertGreater(rows["bloom"]["common_gain"],2)
            self.assertGreater(rows["both"]["red_halo"],14)
            self.assertGreater(rows["both"]["common_gain"],rows["red"]["common_gain"]+2)
            for mode in rows:
                dest=observe.export_report(root/(mode+".html"),{"comparison":rows[mode]})
                report=Path(dest).read_text("utf-8-sig")
                self.assertIn("蓝色偏移",report)
                self.assertIn("共同增亮",report)

if __name__=="__main__":unittest.main()
