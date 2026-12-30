import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image
import tifffile
import looks as L

class LooksTest(unittest.TestCase):
    def test_real_data(self):
        for name in L.NAMES:
            with self.subTest(name=name):
                data=L.read_cube(L.BANK/(name+'.cube'))
                self.assertEqual(data.shape,(35937,3))
                if name!='MyStyle':
                    ref=L.preset(name)
                    np.testing.assert_allclose(data,ref,atol=1e-6)
                    np.testing.assert_array_equal(data[[32,1056,34848]].argmax(axis=1),[0,1,2])

    def test_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp)
            dest=base/'名字.cube'
            nodes=L.GRID[:,[2,0,1]]
            L.write_cube(dest,nodes)
            with patch.object(L,'HOME',base):
                L.write_cube(dest,L.GRID,backup=True)
            inputs=np.random.default_rng(66).random((7,10,3)).astype('f')
            np.testing.assert_allclose(L.apply(L.read_cube(dest),inputs),inputs,atol=2e-6)
            old=L.read_cube(next((base/'history').glob('*.cube')))
            np.testing.assert_allclose(L.apply(old,inputs),inputs[:,:,[2,0,1]],atol=2e-6)
            self.assertFalse(list(base.glob('*.tmp')))

    def test_invalid_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'a.cube'
            for s in ('LUT_3D_SIZE 33\n0 0 0','LUT_3D_SIZE 2\n'+'nan 0 0\n'*8,'LUT_3D_SIZE 0\n'):
                p.write_text(s)
                self.assertRaises(ValueError,L.read_cube,p)
            with self.assertRaises(ValueError):L.learn([(p,p)])

    def test_pair(self):
        # Known, independent sRGB transform on synthetic RGB data, using 16-bit TIFF.
        def grade(x):
            return x*np.array([0.88,0.94,0.84])+[0.06,0.01,0.04]
        with tempfile.TemporaryDirectory() as tmp:
            p,q=Path(tmp)/'中性.tif',Path(tmp)/'风格.tif'
            gen=np.random.default_rng(451)
            src=gen.random((90,110,3))
            for path,img in [(p,src),(q,grade(src))]:
                tifffile.imwrite(path,np.rint(img*65535).astype('uint16'),photometric='rgb')
            table,count=L.learn([(p,q)])
            test=gen.random((54,65,3))
            err=np.abs(L.apply(table,test)-grade(test))
            print(f'Independent synthetic test, mean absolute channel error {err.mean():.6f}')
            self.assertLess(float(err.mean()),0.0002)
            self.assertGreater(count,800)
            tifffile.imwrite(q,(src[::-1]*65535).astype('uint16'),photometric='rgb')
            self.assertRaises(ValueError,L.learn,[(p,q)])
            tifffile.imwrite(q,(src[:40]*65535).astype('uint16'),photometric='rgb')
            self.assertRaises(ValueError,L.learn,[(p,q)])

    def test_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'sample.png'
            target=np.zeros((300,400,3),np.uint8)
            target[120:180,170:230]=255
            Image.fromarray(target).save(path)
            before=L.read_photo(path,400)
            after=L.halation(before)
            self.assertGreater(after[150,169,0],after[150,169,1])
            self.assertEqual(after[0,0,0],0)
            self.assertEqual(before[150,169,0],0)
        data=L.preset('Cinestill800T')
        np.testing.assert_array_equal(L.adjust(data, mix=0),L.GRID)
        adjusted=L.adjust(data,red=1,blue=2,color=-2,highlights=-1,shadows=2)
        self.assertTrue(np.isfinite(adjusted).all())
        self.assertGreater(float(np.abs(adjusted-data).mean()),.002)

if __name__ == '__main__':
    unittest.main()

