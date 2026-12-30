"""Temporary files only. No keyboard, pointer or real card access."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import tifffile

import import_looks as I
import lightroom_chart as chart
import looks as L
import slot_store as slots
import preflight as P


def preset(attributes='', children=''):
    return f'''<?xpacket begin=""?>
        <x:xmpmeta xmlns:x="adobe:ns:meta/">
        <rdf:RDF xmlns:rdf="{I.RDF[1:-1]}" xmlns:crs="{I.CRS[1:-1]}">
        <rdf:Description rdf:about="" {attributes}>{children}</rdf:Description>
        </rdf:RDF></x:xmpmeta><?xpacket end="w"?>'''


def curve(*points, channel=''):
    name='crs:ToneCurvePV2012'+channel
    items=''.join(f'<rdf:li>{pt}</rdf:li>' for pt in points)
    return f'<{name}><rdf:Seq>{items}</rdf:Seq></{name}>'


class ImportTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.card=self.root/'我的测试包'
        self.folder=self.card/'LUTS'
        self.folder.mkdir(parents=True)
        self.enterContext(patch.multiple(slots, OUTPUT=self.root/'导入'/'LUTS',
                                         DEFAULT=self.folder, HISTORY=self.root/'history'))
        self.cube=self.root/'任意 名 字.Q1.CuBe'
        self.xmp=self.root/'任意 名 字.XMP'
        self.tif=self.root/'色卡.tiff'

    def write_cube(self, size=2, header='', data=None):
        if data is None:
            data=L.fit.cube_grid(size)
        with self.cube.open('w', encoding='utf-8-sig') as out:
            out.write(f'# 任意标题\nTITLE "蓝调"\nLUT_3D_SIZE {size} # size\n{header}')
            np.savetxt(out,data,fmt='%.8e')

    def write_xmp(self, *args):
        self.xmp.write_text(preset(*args),encoding='utf-8-sig')
        return I.load(self.xmp)

    def test_sizes_axes_and_spaces(self):
        for n in (2,17,33,65):
            self.write_cube(n,data=L.fit.cube_grid(n)[:,[2,0,1]])
            np.testing.assert_allclose(I.load(self.cube).table,L.GRID[:,[2,0,1]],atol=2e-7)
        self.write_cube(data=L.fit.cube_grid(2)*.25)
        for space, power in zip(I.SPACES[1:], (2.4,1)):
            expected=L.ft.linear_to_srgb(L.ft.srgb_to_linear(L.GRID)*(.25**power))
            np.testing.assert_allclose(I.load(self.cube,space).table,expected,atol=2e-7)
        self.assertRaises(ValueError,I.load,self.cube,'F-Log')

    def test_domain_range_and_clipping(self):
        self.write_cube(header='DOMAIN_MIN -.5 0 0\nDOMAIN_MAX 1.5 .5 1\n')
        look=I.load(self.cube)
        self.assertIn('边界',look.report)
        expected=(L.GRID+[.5,0,0])/[2,.5,1]
        np.testing.assert_allclose(look.table,expected.clip(0,1))
        self.write_cube(header='LUT_3D_INPUT_RANGE -1 1\n')
        np.testing.assert_allclose(I.load(self.cube).table,.5+.5*L.GRID)
        self.write_cube(data=L.fit.cube_grid(2)*1.2-.1)
        look=I.load(self.cube)
        self.assertIn('限幅',look.report)
        np.testing.assert_allclose(look.table,(1.2*L.GRID-.1).clip(0,1),atol=2e-7)

    def test_bad_cubes(self):
        for header in ('LUT_1D_SIZE 2','LUT_3D_SIZE 3','DOMAIN_MIN 0 0 1',
                       'DOMAIN_MIN nan 0 0','DOMAIN_MAX 1 1 1\nDOMAIN_MAX 1 1 1',
                       'LUT_3D_INPUT_RANGE 0 1\nDOMAIN_MAX 1 1 1','UNKNOWN 1 2'):
            self.write_cube(header=header+'\n')
            self.assertRaises(ValueError,I.load,self.cube)
        for data in ('0 1 2\n'*7,'0 0 0\n'*9,'-inf 0 0\n'*8,'1e800 0 0\n'*8,
                     '0 255 0\n'*8,'0 0 1_2\n'*8):
            self.cube.write_text('LUT_3D_SIZE 2\n'+data)
            self.assertRaises(ValueError,I.load,self.cube)
        self.write_cube(66,data=np.zeros((1,3)))
        self.assertRaises(ValueError,I.load,self.cube)
        self.assertRaises(ValueError,I.load,self.tif)

    def test_global_only_xmp(self):
        nested='<crs:MaskGroupBasedCorrections><rdf:Description crs:Exposure2012="-5"/></crs:MaskGroupBasedCorrections>'
        look=self.write_xmp('crs:Exposure2012="+1.0" crs:Clarity2012="50"',nested)
        self.assertIn('MaskGroup',look.report)
        self.assertIn('Clarity2012',look.report)
        expected=L.ft.linear_to_srgb(L.ft.srgb_to_linear(L.GRID)*2).clip(0,1)
        np.testing.assert_allclose(look.table,expected,atol=2e-7)
        self.assertRaises(ValueError,self.write_xmp,'crs:GrainAmount="20"',nested)
        self.assertRaises(ValueError,self.write_xmp,'crs:EnableBasic="False" crs:Exposure2012="+1"')
        self.assertRaises(ValueError,self.write_xmp,'crs:CameraProfile="Raw"',curve('0,0','255,255'))

    def test_profile_and_incompatible_flags(self):
        for attr in ('PresetType="Look"', 'PresetType="Profile"', 'RequiresRGBTables="True"',
                     'HasSettings="False"', 'SupportsColor="False"', 'SupportsOutputReferred="0"',
                     'SupportsNormalDynamicRange="false"', 'ConvertToGrayscale="True"',
                     'AutoTone="True"', 'HDRMode="1"', 'RGBTable="embedded"', 'Table_Example="data"'):
            with self.subTest(setting=attr):
                self.assertRaises(ValueError,self.write_xmp,'crs:Exposure2012="+0.25" crs:'+attr)
        for attr in ('crs:CameraProfile="Adobe Color"', 'crs:ToneCurveName2012="Medium Contrast"',
                     'crs:ColorGradeGlobalSat="40"', 'crs:Exposure2012="0.00000001"',
                     'crs:ParametricMidtoneSplit="45"'):
            self.assertRaises(ValueError,self.write_xmp,attr)
        self.assertRaises(ValueError,self.write_xmp,'',curve('0, 50','255, 50'))
        self.assertRaises(ValueError,self.write_xmp,'','<crs:Look><rdf:Description crs:Exposure2012="1"/></crs:Look>')

    def test_normal_lightroom_subset(self):
        # Representative Camera Raw 15 structure, including a nested profile.
        normal=('crs:PresetType="Normal" crs:Version="15.0" crs:ProcessVersion="11.0" '
                'crs:SupportsColor="True" crs:SupportsOutputReferred="True" crs:HasSettings="True" '
                'crs:RequiresRGBTables="False" crs:ConvertToGrayscale="False" crs:ToneCurveName2012="Custom" '
                'crs:ParametricLights="+14" crs:ParametricShadowSplit="23" crs:ParametricMidtoneSplit="47" '
                'crs:ParametricHighlightSplit="79" crs:Exposure2012="-0.2"')
        points=curve('0, 4','128, 114','255, 240')+''.join(
            curve('0, 0','255, 255',channel=c) for c in I.CHANNELS[1:])
        base=self.write_xmp(normal,points)
        self.assertFalse(base.partial)
        self.assertIn('23 / 47 / 79',base.report)
        nested='<crs:Look><rdf:Description crs:Exposure2012="+5"/></crs:Look>'
        partial=self.write_xmp(normal+' crs:Texture="-5" crs:CameraProfile="Adobe Color"',points+nested)
        self.assertTrue(partial.partial)
        for label in ('部分近似','CameraProfile','Look','Texture'):
            self.assertIn(label,partial.report)
        self.assertIn('partial',partial.credit)
        np.testing.assert_array_equal(partial.table,base.table)

    def test_parametric_anchors(self):
        for i,key in enumerate(I.REGIONS):
            for sign in (-1,1):
                look=self.write_xmp(f'crs:{key}="{sign*100}"')
                axis=look.table[:33,0]
                target=np.arange(1,8,2)/8
                target[i]+=sign*.1125
                np.testing.assert_allclose(axis[[4,12,20,28]],target,atol=1e-7)
                np.testing.assert_allclose(axis[[0,-1]],[0,1],atol=1e-7)
                self.assertTrue((np.diff(axis)>0).all())
        extreme=self.write_xmp('crs:ParametricShadows="100" crs:ParametricDarks="-100" '
                               'crs:ParametricLights="100" crs:ParametricHighlights="-100" '
                               'crs:ParametricMidtoneSplit="26"')
        self.assertTrue((np.diff(extreme.table[:33,0])>0).all())
        for attr in ('ParametricDarks="101"','ParametricShadowSplit="50"','ParametricHighlightSplit="100"',
                     'ParametricMidtoneSplit="nan"','EnableToneCurve="False"'):
            self.assertRaises(ValueError,self.write_xmp,'crs:ParametricLights="40" crs:'+attr)

    def test_disguised_inputs(self):
        valid=preset('crs:Contrast2012="5"')
        rdf=valid[valid.index('<rdf:RDF'):valid.index('</rdf:RDF>')+10]
        for raw in (f'<svg>{rdf}</svg>',f'<x:xmpmeta xmlns:x="adobe:ns:meta/">{rdf}{rdf}</x:xmpmeta>',
                    rdf.replace('</rdf:RDF>','<rdf:Description crs:Exposure2012="1"/></rdf:RDF>'),
                    'LUT_3D_SIZE 2\n'+'0 0 1\n'*8, '<html>not XMP</html>'):
            self.xmp.write_text(raw,encoding='utf8')
            self.assertRaises(ValueError,I.load,self.xmp)
        for raw in (b'PK\x03\x04\x00',b'\xff\x00\x01',b'<html/>',valid.encode(),b'LUT_3D_SIZE 2\n'+b'1 0 0\n'*8):
            self.cube.write_bytes(raw)
            self.assertRaises(ValueError,I.load,self.cube)
        fake=self.root/'preset.cube.exe'
        fake.write_text(valid)
        self.assertRaises(ValueError,I.load,fake)
        self.assertRaises(ValueError,I.load,self.folder)

    def test_mixer_and_tone(self):
        look=self.write_xmp('', '<crs:Saturation>-100</crs:Saturation>')
        expected=np.repeat(((L.GRID.max(1)+L.GRID.min(1))/2)[:,None],3,axis=1)
        np.testing.assert_allclose(look.table,expected,atol=2e-7)
        look=self.write_xmp('crs:HueAdjustmentRed="100" crs:LuminanceAdjustmentGreen="-100"')
        np.testing.assert_allclose(look.table[32],[1,.5,0])
        np.testing.assert_allclose(look.table[1056],[0,.5,0])
        np.testing.assert_allclose(look.table[34848],[0,0,1])
        look=self.write_xmp('crs:Contrast2012="25" crs:Shadows2012="+20" crs:Vibrance="+45"')
        self.assertTrue(np.isfinite(look.table).all())
        self.assertTrue(np.all((look.table>=0)&(look.table<=1)))
        self.assertGreater(look.table[8*(1+33+1089),0],.25)

    def test_curves(self):
        look=self.write_xmp('',curve('0,0','128,64','255,255')+curve('0, 255','255,0',channel='Red'))
        expected=np.interp(L.GRID,[0,128/255,1],[0,64/255,1])
        expected[:,0]=1-expected[:,0]
        np.testing.assert_allclose(look.table,expected,atol=2e-7)
        for bad in ('-1,0','0,12','255,256','1,NaN','1.5,1'):
            self.assertRaises(ValueError,self.write_xmp,'',curve('0,0',bad))
        for bad in ('nan','-inf','5.1','1_0',''):
            self.assertRaises(ValueError,self.write_xmp,f'crs:Exposure2012="{bad}"')

    def test_xml_refusal(self):
        base=preset('crs:Contrast2012="5"')
        for raw in ('<!DOCTYPE x>'+base,'<!DOCTYPE x [<!ENTITY t "bad">]>'+base,
                    '<!DOCTYPE x SYSTEM "file:///not-available">'+base,
                    preset('crs:Saturation="1"','<xi:include xmlns:xi="http://www.w3.org/2001/XInclude"/>'),
                    preset('crs:Saturation="1"','<crs:Saturation>2</crs:Saturation>'),
                    base[:-25],' '*2097153,base.replace(I.CRS[1:-1],'fake')):
            self.xmp.write_text(raw,encoding='utf-8')
            self.assertRaises(ValueError,I.load,self.xmp)

    def rendered(self):
        chart.write(self.tif)
        np.testing.assert_allclose(chart.read(self.tif).table,L.GRID,atol=8e-6)
        self.assertRaises(ValueError,chart.write,self.tif)
        with tifffile.TiffFile(self.tif) as tif:
            pixels=tif.asarray()
            profile=tif.pages[0].tags.valueof(34675)
        return pixels,profile

    def test_rendered_chart(self):
        pixels,profile=self.rendered()
        pixels=np.rint(pixels[:,:,[2,0,1]]*.6+1000).astype('uint16')
        tifffile.imwrite(self.tif,pixels,photometric='rgb',iccprofile=profile)
        np.testing.assert_allclose(chart.read(self.tif).table,
                                   L.GRID[:,[2,0,1]]*.6+1000/65535,atol=1.4e-5)
        for bad in (pixels[:400],pixels.astype('u1'),pixels[::-1],pixels.transpose(1,0,2)):
            tifffile.imwrite(self.tif,bad,photometric='rgb',iccprofile=profile)
            self.assertRaises(ValueError,chart.read,self.tif)
        tifffile.imwrite(self.tif,pixels,photometric='rgb')
        self.assertRaises(ValueError,chart.read,self.tif)
        solid=np.full_like(pixels,[500,20000,65000])
        tifffile.imwrite(self.tif,solid,photometric='rgb',iccprofile=profile)
        self.assertRaises(ValueError,chart.read,self.tif)
        pixels[-3,-3]=0
        tifffile.imwrite(self.tif,pixels,photometric='rgb',iccprofile=profile)
        self.assertRaises(ValueError,chart.read,self.tif)

    def test_slot_limits(self):
        for folder in (self.root/'absent', L.BANK, L.CARD, slots.OUTPUT):
            self.assertRaises(ValueError,slots.paths,'MyStyle',folder)
        self.assertRaises(ValueError,slots.paths,'../bad',self.folder)
        self.assertRaises(ValueError,slots.paths,'MyStyle',self.folder,self.folder/'MyStyle.cube')
        targets,backup=slots.save('MyStyle',L.GRID,'test')
        self.assertEqual(targets,[slots.OUTPUT/'MyStyle.cube'])
        self.assertIsNone(backup)
        self.assertFalse(list(self.folder.iterdir()))

    def test_card_build_and_slot_save_are_exclusive(self):
        with slots.card_write(self.root):
            with self.assertRaisesRegex(RuntimeError,'测试包正在生成'):
                slots.save('MyStyle',L.GRID,'overlap',self.folder)
            self.assertFalse((self.folder/'MyStyle.cube').exists())
            self.assertFalse((slots.OUTPUT/'MyStyle.cube').exists())
        slots.save('MyStyle',L.GRID,'OK',self.folder)
        self.assertTrue((self.folder/'MyStyle.cube').is_file())

    def mock_package(self,root,version):
        folder=root/'card'/'LUTS'
        folder.mkdir(parents=True)
        (root/'verification.txt').write_text('\n'.join((
            'GFX PRO '+version,'run-20261226-000000-000001',
            'FFINIT.BIN 7 bytes','FFBOOT.BIN 7 bytes',
            'PASS published file pair','PASS published menu tree and card inputs',
            'PASS published card dispatch A/B',f'PASS local publish {folder.parent}'))+'\n',encoding='utf8')
        for name in ('FFINIT.BIN','FFBOOT.BIN'):
            (folder.parent/name).write_bytes(b'fixture')
        for name in L.NAMES:
            (folder/(name+'.cube')).write_text('fixture',encoding='ascii')
        L.write_cube(folder/'MyStyle.cube',L.GRID)
        return folder

    def test_release_evidence_and_mutable_slots(self):
        pro=self.root/'gfx-pro'
        new=self.mock_package(pro/'packages'/'0.03.00','0.03.00')
        prev=self.mock_package(pro/'packages'/'0.02.02','0.02.02')
        old=self.mock_package(pro,'0.02.01')
        self.enterContext(patch.multiple(slots,PRO=pro,CURRENT=new,PREVIOUS=prev,LEGACY=old))
        for folder in (new,prev,old):
            self.assertEqual(slots.package_status(folder),'ready')
        path=new.parent.parent/'verification.txt'
        proof=path.read_text('utf8')
        for incomplete in (proof.splitlines()[0]+'\n',proof.replace('run-','bad-'),
                           proof.replace('FFINIT.BIN 7','FFINIT.BIN 5'),
                           proof.replace('FFBOOT.BIN 7','FFBOOT.BIN 5'),
                           proof.replace('PASS published card','FAIL published card'),
                           proof.replace('PASS published file','FAIL published file'),
                           proof.replace('PASS published menu','FAIL published menu'),
                           proof.replace(str(new.parent),str(prev.parent))):
            path.write_text(incomplete,encoding='utf8')
            self.assertIsNone(slots.default_folder())
            self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'bad',new)
        path.write_text(proof,encoding='utf8')
        L.write_cube(new/'MyStyle.cube',L.GRID*.55,'a longer user supplied title')
        self.assertEqual(slots.default_folder(),new)

    def test_protected_and_external_targets(self):
        pro=self.root/'gfx-pro'
        self.enterContext(patch.object(slots,'PRO',pro))
        for part in ('history/old/previous','work/run-test/inputs','lut/work/run-test/card','import/history/backup'):
            folder=pro/part/'LUTS'
            folder.mkdir(parents=True)
            self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'bad',folder.parent)
            self.assertRaises(ValueError,slots.export_path,folder.parent/'file.cube')
            self.assertEqual(list(folder.iterdir()),[])
        external=self.root/'ordinary'/'work'/'LUTS'
        external.mkdir(parents=True)
        targets,_=slots.save('MyStyle',L.GRID,'copy',external,local=False)
        self.assertEqual(targets,[external/'MyStyle.cube'])
        redirect=self.root/'outside'
        if os.name=='nt':
            subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(redirect),str(folder.parent)],
                           check=True,capture_output=True)
        else:
            redirect.symlink_to(folder.parent,target_is_directory=True)
        self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'bad',redirect)
        self.assertEqual(list(folder.iterdir()),[])

    def test_diagnostic_and_experimental_banks_stay_read_only(self):
        pro=self.root/'gfx-pro'
        current=pro/'packages'/'0.04.00'/'card'/'LUTS'
        self.enterContext(patch.multiple(slots,PRO=pro,CURRENT=current,
                         PREVIOUS=pro/'packages/0.03.00/card/LUTS',LEGACY=pro/'card/LUTS'))
        diagnostic=self.root/'diagnostic.cube'
        L.write_cube(diagnostic,L.GRID[:,[2,0,1]],'diagnostic cycle')
        original=diagnostic.read_bytes()
        for relative in ('diagnostics/0.03.01/card','packages/0.05.00/card',
                         'packages/0.08.00/card','personal/0.04.00/run-private/card'):
            card=pro/relative
            bank=card/'LUTS'
            bank.mkdir(parents=True)
            for name in L.NAMES:
                (bank/(name+'.cube')).write_bytes(original)
            for choice in (card,bank):
                with self.subTest(target=relative,choice=choice.name):
                    self.assertRaises(ValueError,slots.sync_folder,choice)
                    self.assertRaises(ValueError,slots.checked_folder,choice)
                    self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'neutral',choice)
                    self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'restore',choice,local=False)
            self.assertRaises(ValueError,slots.export_path,card/'file.cube')
            self.assertRaises(ValueError,slots.local_file,bank/'MyStyle.cube')
            self.assertEqual(len(list(bank.iterdir())),6)
            self.assertTrue(all(p.read_bytes()==original for p in bank.iterdir()))
        self.assertFalse(slots.OUTPUT.exists())
        self.assertFalse(slots.HISTORY.exists())
        self.assertIsNone(slots.default_folder())
        self.mock_package(current.parent.parent,'0.04.00')
        with (current.parent.parent/'verification.txt').open('a',encoding='utf8') as report:
            report.write('SLOTS '+json.dumps(slots.names.defaults())+'\n')
        self.assertEqual(slots.default_folder(),current)
        external=self.root/'outside/diagnostics/0.03.01/card/LUTS'
        external.mkdir(parents=True)
        for folder in (external,current):
            (folder/'MyStyle.cube').write_bytes(original)
            changed,backup=slots.save('MyStyle',L.GRID,'neutral',folder.parent,local=False,changes=True)
            self.assertEqual(changed,[folder/'MyStyle.cube'])
            self.assertEqual((backup/'sync-MyStyle.cube').read_bytes(),original)
            np.testing.assert_array_equal(L.read_cube(changed[0]),L.GRID)

    def test_long_rows_require_normalization(self):
        path=self.folder/'MyStyle.cube'
        L.write_cube(path,L.GRID)
        rows=path.read_bytes().splitlines(keepends=True)
        rows[4]=rows[4].rstrip()+b' #'+b'x'*84+b'\n'
        self.assertEqual(len(rows[4].rstrip()),112)
        path.write_bytes(b''.join(rows))
        self.assertFalse(slots.matches(path,L.GRID))
        result,batch=slots.save('MyStyle',L.GRID,'fixed',self.folder,local=False,changes=True)
        self.assertEqual(result,[path])
        self.assertTrue(slots.matches(path,L.GRID))
        self.assertEqual((batch/'sync-MyStyle.cube').read_bytes().splitlines()[4],rows[4].rstrip())
        self.assertEqual(max(map(len,path.read_bytes().splitlines()[4:])),26)

    def test_published_package_selection(self):
        pro=self.root/'gfx-pro'
        stage=pro/'packages'/'0.02.02'
        old=pro/'card'/'LUTS'
        new=stage/'card'/'LUTS'
        self.enterContext(patch.multiple(slots,PRO=pro,PREVIOUS=new,LEGACY=old,
                                         CURRENT=pro/'packages'/'0.03.00'/'card'/'LUTS'))
        self.mock_package(pro/'work'/'0.02.02'/'run-test','0.02.02')
        self.mock_package(pro/'packages'/'0.02.03','0.02.03')
        self.assertIsNone(slots.default_folder())
        self.mock_package(pro,'0.02.01')
        stage.mkdir()
        (stage/'README.md').touch()
        self.assertEqual(slots.default_folder(),old)
        with slots.card_write(pro):
            self.assertRaises(RuntimeError,slots.save,'MyStyle',L.GRID,'old',old,automatic=True)
        self.assertRaisesRegex(RuntimeError,'旧版',slots.save,'MyStyle',L.GRID*.8,'old',old,automatic=True)
        slots.save('MyStyle',L.GRID*.8,'old',old)
        self.mock_package(stage,'0.02.02')
        self.assertEqual(slots.default_folder(),new)
        # A new package appeared while the legacy confirmation was open.
        with self.assertRaisesRegex(RuntimeError,'发布目录已变化'):
            slots.save('MyStyle',L.GRID*.3,'stale',old,automatic=True)
        with slots.card_write(stage):
            self.assertRaises(RuntimeError,slots.save,'MyStyle',L.GRID,'new',new,automatic=True)
            self.assertRaises(RuntimeError,slots.save,'MyStyle',L.GRID,'manual',new.parent)
        with slots.card_write(pro):
            self.assertRaisesRegex(RuntimeError,'旧版',slots.save,'MyStyle',L.GRID*.6,'new',new,automatic=True)
            targets,batch=slots.save('MyStyle',L.GRID*.6,'new',new)
        self.assertEqual(targets[1],new/'MyStyle.cube')
        np.testing.assert_allclose(L.read_cube(batch/'sync-MyStyle.cube'),L.GRID)
        slots.save('MyStyle',L.GRID*.4,'custom',self.card)
        for folder,scale in ((old,.8),(new,.6),(self.folder,.4)):
            np.testing.assert_allclose(L.read_cube(folder/'MyStyle.cube'),L.GRID*scale,atol=1e-6)

    def test_incomplete_package_never_targets_backup(self):
        pro=self.root/'gfx-pro'
        old=self.mock_package(pro,'0.02.01')
        stage=pro/'packages'/'0.02.02'
        new=self.mock_package(stage,'0.02.02')
        self.enterContext(patch.multiple(slots,PRO=pro,PREVIOUS=new,LEGACY=old,
                                         CURRENT=pro/'packages'/'0.03.00'/'card'/'LUTS'))
        extra=new/'extra.cube'
        extra.touch()
        self.assertIsNone(slots.default_folder())
        extra.unlink()
        self.assertEqual(slots.default_folder(),new)
        for item in (stage/'verification.txt',new.parent/'FFBOOT.BIN',new/'FujiSuperia.cube'):
            with self.subTest(item=item.name):
                saved=item.read_bytes()
                item.write_bytes(b'')
                self.assertIsNone(slots.default_folder())
                item.unlink()
                self.assertIsNone(slots.default_folder())
                item.write_bytes(saved)
        (stage/'verification.txt').write_text('GFX PRO 0.02.01\n',encoding='ascii')
        self.assertIsNone(slots.default_folder())
        self.assertRaisesRegex(ValueError,'版本不符',slots.save,'MyStyle',L.GRID*.3,'invalid',new,automatic=True)
        self.assertFalse(slots.OUTPUT.exists())
        np.testing.assert_allclose(L.read_cube(old/'MyStyle.cube'),L.GRID)

    def test_0300_handover_and_manual_guard(self):
        pro=self.root/'gfx-pro'
        old=self.mock_package(pro,'0.02.01')
        prev=self.mock_package(pro/'packages'/'0.02.02','0.02.02')
        root=pro/'packages'/'0.03.00'
        new=root/'card'/'LUTS'
        self.enterContext(patch.multiple(slots,PRO=pro,CURRENT=new,LEGACY=old,PREVIOUS=prev))
        self.assertEqual(slots.default_folder(),prev)
        root.mkdir()
        with slots.card_write(root):
            self.assertRaisesRegex(RuntimeError,'正在生成',slots.save,'MyStyle',L.GRID*.3,
                                   'first stage',prev,automatic=True)
            self.assertRaisesRegex(RuntimeError,'正在生成',slots.save,'MyStyle',L.GRID*.3,
                                   'first stage manual',prev)
        pending=root/'.stage-pending.json'
        pending.write_text('{}')
        self.assertIsNone(slots.default_folder())
        self.mock_package(root,'0.03.00')
        self.assertIsNone(slots.default_folder())
        self.assertRaisesRegex(ValueError,'中断',slots.save,'MyStyle',L.GRID*.3,'manual',new.parent)
        self.assertRaisesRegex(ValueError,'中断',slots.save,'MyStyle',L.GRID*.3,'manual',prev)
        pending.unlink()
        self.assertEqual(slots.default_folder(),new)
        for target in (new,prev,old):
            with slots.card_write(target.parent.parent):
                self.assertRaisesRegex(RuntimeError,'正在生成',slots.save,'MyStyle',L.GRID*.5,'manual',target)
        with slots.card_write(prev.parent.parent):
            slots.save('MyStyle',L.GRID*.5,'new',new,automatic=True)
        for folder,scale in ((new,.5),(prev,1),(old,1)):
            np.testing.assert_allclose(L.read_cube(folder/'MyStyle.cube'),L.GRID*scale,atol=1e-6)
        self.assertIn('0.03.00',slots.target_label(new))
        self.assertIn('旧版',slots.target_label(prev))
        self.assertRaises(ValueError,slots.export_path,new.parent/'other.cube')
        self.assertRaises(ValueError,slots.export_path,old.parent/'chart.tif')
        (new/'MyStyle.cube').unlink()
        self.assertIsNone(slots.default_folder())
        self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'manual',new)

    def test_source_and_separate_restore(self):
        local=slots.OUTPUT/'MyStyle.cube'
        remote=self.folder/'MyStyle.cube'
        L.write_cube(local,L.GRID*.7)
        L.write_cube(remote,L.GRID*.2)
        table=L.read_cube(local)
        changed,batch=slots.save('MyStyle',table,'copy',self.card,local,changes=True)
        self.assertEqual(changed,[remote])
        self.assertEqual([p.name for p in batch.iterdir()],['sync-MyStyle.cube'])
        self.assertEqual(slots.save('MyStyle',table,'again',self.card,changes=True),([],None))
        self.assertEqual(list(slots.HISTORY.iterdir()),[batch])
        self.assertRaises(ValueError,slots.save,'MyStyle',table*.8,'unsafe',self.card,local)
        restore=batch/'sync-MyStyle.cube'
        targets,old=slots.save('MyStyle',L.read_cube(restore),'restore',self.card,restore,local=False)
        self.assertEqual(targets,[remote])
        self.assertTrue((old/'sync-MyStyle.cube').is_file())
        np.testing.assert_allclose(L.read_cube(local),table)
        np.testing.assert_allclose(L.read_cube(remote),L.GRID*.2,atol=1e-6)
        with slots.card_write(slots.OUTPUT.parent):
            self.assertRaisesRegex(RuntimeError,'正在生成',slots.save,'MyStyle',L.GRID,'local')
        self.assertRaises(ValueError,slots.save,'MyStyle',L.GRID,'none',local=False)

    def test_preflight_effect(self):
        self.assertIn('中性表',P.inspect(L.GRID).status)
        near=np.clip(L.GRID+.002,0,1)
        self.assertIn('近中性',P.inspect(near).status)
        narrow=L.GRID.copy()
        # The first two positions of a 16³ axis sample 0 and 32/15.
        # Interpolation touches 0, 2 and 3 but skips the 33³ index 1.
        narrow[1]=1
        tiny=P.inspect(narrow)
        self.assertGreater(tiny.full.peak,200)
        self.assertLess(tiny.camera.peak,1)
        self.assertIn('丢失',tiny.status)
        swapped=L.GRID[:,[2,0,1]]
        self.assertIn('有调色',P.inspect(swapped).status)
        self.assertLess(P.photo(swapped,np.ones((3,4,3),'f')*.5).peak,.001)
        self.assertEqual(P.photo(swapped,np.eye(3,dtype='f')).coverage,100)
        L.write_cube(self.cube,swapped)
        self.assertIn('输出相同',P.compare(swapped,self.cube))
        self.assertIn('输出不同',P.compare(L.GRID,self.cube))
        self.assertRaises(ValueError,P.inspect,np.full_like(L.GRID,np.nan))
        self.assertRaises(ValueError,P.inspect,L.GRID[:-1])

    def test_strength_roundtrip(self):
        self.write_cube(data=L.fit.cube_grid(2)[:,[2,0,1]])
        source=I.load(self.cube).table
        original=source.copy()
        for mix in (100,0,37,68,100,0,100):
            table=L.adjust(source,mix=mix)
            expected=(1-mix/100)*L.GRID+mix/100*original
            np.testing.assert_allclose(table,expected,atol=2e-7)
            np.testing.assert_array_equal(source,original)
            np.testing.assert_allclose(P.projected(table),L.apply(table,P.GRID16,xp4=True),atol=1e-7)
            if mix in (0,37,100):
                L.write_cube(self.root/'out.cube',table)
                np.testing.assert_allclose(L.read_cube(self.root/'out.cube'),expected,atol=1e-6)
        np.testing.assert_array_equal(I.load(self.cube).table,original)
        part=self.write_xmp('crs:Exposure2012="0.5" crs:Texture="25"')
        self.assertTrue(part.partial)
        self.assertIn('有调色',P.inspect(part.table).status)
        self.assertIn('中性表',P.inspect(L.adjust(part.table,mix=0)).status)

    def test_backup_and_failed_sync(self):
        dest=self.folder/'MyStyle.cube'
        L.write_cube(dest,L.GRID)
        targets,backup=slots.save('MyStyle',L.GRID*.7,'test',self.folder)
        np.testing.assert_allclose(L.read_cube(backup/'sync-MyStyle.cube'),L.GRID)
        L.write_cube(dest,L.GRID*.8)
        replace=os.replace
        def fail_sync(src,path):
            if path==dest:raise PermissionError('simulated sync failure')
            return replace(src,path)
        with patch('os.replace',side_effect=fail_sync):
            self.assertRaises(RuntimeError,slots.save,'MyStyle',L.GRID*.3,'test',self.folder)
        for path,scale in zip(targets,[.7,.8]):
            np.testing.assert_allclose(L.read_cube(path),L.GRID*scale,atol=1e-6)
            self.assertEqual(list(path.parent.iterdir()),[path])

    def test_single_slot_and_restore(self):
        other=self.folder/'FujiSuperia.cube'
        L.write_cube(other,L.GRID*.8)
        targets,_=slots.save('Portra400',L.GRID*.7,'first',slots.DEFAULT)
        _,batch=slots.save('Portra400',L.GRID*.9,'second',slots.DEFAULT)
        old=batch/'sync-Portra400.cube'
        restored=I.load(old)
        slots.save('Portra400',restored.table,restored.credit,self.card,old)
        for path in targets:
            np.testing.assert_allclose(L.read_cube(path),L.GRID*.7,atol=1e-6)
        np.testing.assert_allclose(L.read_cube(other),L.GRID*.8,atol=1e-6)
        self.assertEqual(len(list(self.folder.glob('*.cube'))),2)

    def test_camera_reader(self):
        self.write_cube(33,data=L.fit.cube_grid(33)[:,[2,0,1]])
        first=I.load(self.cube)
        np.testing.assert_allclose(first.table,L.GRID[:,[2,0,1]],atol=1e-7)
        self.write_cube(65,data=.05+.9*L.fit.cube_grid(65)**2)
        large=I.load(self.cube)
        np.testing.assert_allclose(large.table,.05+.9*L.GRID**2,atol=1e-7)
        pixels,profile=self.rendered()
        tifffile.imwrite(self.tif,65535-pixels,photometric='rgb',iccprofile=profile)
        looks=[first,self.write_xmp('crs:Exposure2012="-0.8"'),chart.read(self.tif),
               self.write_xmp('crs:ParametricLights="+20"',curve('0, 5','255, 235')),large,
               self.write_xmp('crs:Saturation="-30" crs:HueAdjustmentBlue="-20"')]
        sources=('CUBE 33','XMP exposure','TIFF 16-bit','XMP points + parametric','CUBE 65','XMP HSL')
        for name,look in zip(L.NAMES,looks,strict=True):
            targets,_=slots.save(name,look.table,look.credit,self.card)
            for path in targets:
                data,size,lo,hi=L.cube_source(path)
                self.assertEqual(size,33)
                self.assertTrue((lo==0).all() and (hi==1).all())
                self.assertTrue(((0<=data)&(data<=1)).all())
                np.testing.assert_allclose(data,look.table,atol=1e-6)
            self.assertTrue(np.isfinite(L.apply(look.table,L.GRID,xp4=True)).all())
            print(f'IMPORT {sources[L.NAMES.index(name)]} -> 33^3 sRGB -> {name}.cube',flush=True)
        root=L.HOME.parent/'camera-lut'
        reader=root/'build'/'test_named.exe'
        if not reader.is_file():
            self.skipTest('需要已编译的六槽 C 读取器')
        subprocess.run([str(reader),'LUTS'],cwd=self.card,check=True)
        if os.getenv('GFX_ARM_PYTHON'):
            kit=Path(os.environ.get('GFX_IMPORT_KIT',root/'build'/'six')).resolve()
            arm=slots.arm_suite(kit)
            subprocess.run([os.environ['GFX_ARM_PYTHON'],'-B','-X','utf8',
                            str(arm),'--luts',str(self.folder),'--build',str(kit)],
                           cwd=self.card,check=True)


if __name__=='__main__':
    unittest.main()

