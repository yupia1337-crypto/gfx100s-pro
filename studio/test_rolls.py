"""Roll library, preparation and handoff. Only temporary project roots receive writes."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

import import_looks as imports
import looks as L
import preflight
import rolls as R
from rolls import names,store
import build as builder

EXAMPLE=store.PRO/'import/One Day 1.04.00.gfxroll'


class Names(unittest.TestCase):
    def test_default_limits_and_personal_ram(self):
        default=names.validate(names.defaults())
        self.assertEqual([s['short'] for s in default['slots']],['POR','GOLD','CINE','V3','FUJI','MY'])
        self.assertEqual([s['long'] for s in default['slots']],list(names.LONG))
        self.assertEqual(names.ram_labels(default),[(s,s) for s in names.RAM])
        for i,item in enumerate(default['slots']):
            self.assertLessEqual(names.width(item['short']),120)
            self.assertLessEqual(names.width(item['long']),340)
            item['long']='SUN '+str(i)
            item['short']='S'+str(i)
        for i,(code,full) in enumerate(names.ram_labels(names.validate(default))):
            self.assertEqual((code,full),(f'RAM {i+1}',f'RAM S{i}'))
            self.assertLessEqual(names.width(code),120)

    def test_reject_ambiguous_or_oversize(self):
        for field,text in [('short','PORTRA'),('long','W'*10),('short','GOLD'),('long','G O L D'),
                ('long','CINE'),('long','RAM 2'),('short','OFF'),('long','LOADING'),
                ('long','NO FILE'),('short','BUSY'),('long','IO ERROR'),('long','中文'),
                ('long','Lower'),('long','X  Y'),('long','A\nB'),('long','"\\X'),('file','../A.cube')]:
            data=names.defaults()
            data['slots'][0][field]=text
            with self.subTest(field=field,text=text):
                self.assertRaises(ValueError,names.validate,data)
        self.assertRaises(ValueError,names.parse,'{"slots":1,"slots":2}')
        self.assertRaises(ValueError,names.validate,dict(names.defaults(),extra=True))
        bad=names.defaults()
        bad['slots'].reverse()
        self.assertRaises(ValueError,names.validate,bad)
        self.assertEqual(names.defaults(),builder.parse_slots(builder.slots_line(names.defaults())[6:]))


class RollTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example=R.load(EXAMPLE)

    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.pro=self.root/'gfx-pro'
        self.pro.mkdir()
        self.enterContext(patch.multiple(store,PRO=self.pro,OUTPUT=self.pro/'import/LUTS',
                  HISTORY=self.pro/'import/history',LEGACY=self.pro/'card/LUTS',
                  CURRENT=self.pro/'packages'/store.VERSION/'card/LUTS',
                  PREVIOUS=self.pro/'packages/0.03.00/card/LUTS'))
        self.enterContext(patch.object(builder,'HERE',self.pro))
        self.roll=copy.deepcopy(self.example)

    def test_example_and_export(self):
        for i,t in enumerate(self.roll.tables):
            self.assertGreater(preflight.delta(t,L.preset(L.NAMES[i])).peak,2)
            if i<5:
                self.assertIn('CC BY',self.roll.credits[i])
        self.assertFalse(R.library().exists())
        self.assertEqual(R.index(),[])
        self.assertFalse(R.library().exists())
        dest=self.root/'中文.gfxroll'
        R.export(dest,self.roll)
        viewed=R.load(dest)
        self.assertEqual(self.roll.metadata(),viewed.metadata())
        np.testing.assert_array_equal(self.roll.tables,viewed.tables)
        self.assertRaises(ValueError,R.export,dest,self.roll)
        self.assertRaises(ValueError,R.export,self.root/'unsafe.zip',self.roll)

    def test_edited_multiple_and_restore(self):
        key,v=R.save(self.roll)
        self.assertEqual(R.index(),[(key,1,self.roll.title)])
        self.assertRaises(ValueError,R.save,self.roll)
        self.roll.title='第二套'
        key2,_=R.save(self.roll)
        self.assertNotEqual(key,key2)
        self.roll.title='第一套新名字'
        self.roll.menu['slots'][0].update(short='R1',long='RIVER ONE')
        self.roll.put(0,L.GRID,'Identity')
        self.assertEqual(R.save(self.roll,key,v),(key,2))
        self.assertRaisesRegex(ValueError,'更新',R.save,self.roll,key,1)
        self.assertEqual(R.restore(key,2,1),(key,3))
        self.assertEqual(R.versions(key),[3,2,1])
        restored=R.load(R.revision(key,3))
        self.assertEqual(restored.metadata(),self.example.metadata())
        np.testing.assert_array_equal(restored.tables,self.example.tables)
        np.testing.assert_array_equal(R.load(R.revision(key,2)).tables[0],L.GRID)
        self.assertEqual(R.load(R.revision(key2,1)).title,'第二套')
        R.revision(key,3).write_bytes(b'broken')
        self.assertIn((key,3,None),R.index())
        self.assertEqual(R.restore(key,3,2),(key,4))
        self.assertEqual(R.revision(key,3).read_bytes(),b'broken')

    def test_corrupt_archive_and_aliases(self):
        raw=self.roll.pack()
        for data in (b'',raw[:-20],raw.replace(b'0.000000',b'1.000001',1),
                     raw.replace(b'"title":',b'"title":1,"title":',1),
                     raw.replace(b'MyStyle.cube',b'../evil.cube'),
                     raw.replace(b'HAZE',b'RAM 3',1),raw.replace(b'"HAZE"',b'"RAM 3"'),
                     raw.replace(b'MORNING HAZE',b'NO CARD'),raw+b'{}',b'['*4000,b' '* (R.MAX_SIZE+1)):
            self.assertNotEqual(data,raw)
            self.assertRaises(ValueError,R.Roll.unpack,data)
        for bad in ('','\u200eabc','A\0','\n','a'*33,self.roll.aliases[1],'ＤＡＹ'):
            self.roll.aliases[0]=bad
            self.assertRaises(ValueError,self.roll.metadata)
        self.assertFalse((self.root/'evil.cube').exists())
        self.assertFalse(R.library().exists())

    def test_interrupted_library_write(self):
        key,v=R.save(self.roll)
        self.roll.title='不会提交'
        with patch.object(Path,'rename',side_effect=OSError('stop')) if os.name=='nt' else patch('os.link',side_effect=OSError('stop')):
            self.assertRaises(OSError,R.save,self.roll,key,v)
        self.assertEqual(R.versions(key),[1])
        self.assertEqual(R.load(R.revision(key,v)).title,self.example.title)
        self.assertEqual(list(R.folder(key).glob('*.part')),[])
        with R.card_write(R.library()):
            self.assertRaises(RuntimeError,R.save,self.roll,key,v)

    def test_import_table_and_export_only(self):
        source=self.root/'my colors.cube'
        source.write_text('LUT_3D_SIZE 2\n'+''.join(f'{g} {b} {r}\n' for b in range(2)
                            for g in range(2) for r in range(2)),encoding='ascii')
        incoming=imports.load(source)
        self.roll.put(5,L.adjust(incoming.table,mix=65),incoming.credit)
        output=R.tables_only(self.roll)
        self.assertEqual(set(names.FILES),{p.name for p in output.iterdir()})
        for file,table in zip(names.FILES,self.roll.tables):
            np.testing.assert_allclose(L.read_cube(output/file),table,atol=.000001)
        self.assertFalse(store.CURRENT.exists())
        self.assertFalse(store.OUTPUT.exists())
        self.assertTrue(source.is_file())
        self.roll.tables[0][0,0]=np.nan
        self.assertRaises(ValueError,R.prepare,self.roll)
        self.assertFalse((self.pro/'requests').exists())

    def test_request_lock_and_snapshot(self):
        original=R.write_bank
        def check(folder,files):
            with self.assertRaises(RuntimeError):
                with builder.locked_request(folder.parent.name):
                    self.fail('writer lock bypass')
            original(folder,files)
        with patch.object(R,'write_bank',side_effect=check):
            run=R.prepare(self.roll)
        with builder.locked_request(run) as req:
            job=builder.Candidate(builder.work_root()/'run-fixture',request=req)
            bank=job.snapshot_luts()
            self.assertEqual(builder.frozen_slots(job.path),self.roll.menu)
            for file,table in zip(names.FILES,self.roll.tables):
                np.testing.assert_array_equal(L.read_cube(bank/file),table)
            self.assertRaises(ValueError,store.save,'MyStyle',L.GRID,'bad',req)
            (req/'LUTS'/names.FILES[0]).write_bytes(b'bad')
            self.assertRaises((ValueError,RuntimeError),builder.require_request,job.path,req)
        self.assertFalse(store.CURRENT.exists())

    def test_interrupted_request(self):
        def partial(folder,files):
            folder.mkdir()
            (folder/names.FILES[0]).write_bytes(b'cut')
            raise OSError('stop')
        with patch.object(R,'write_bank',side_effect=partial):
            self.assertRaises(OSError,R.prepare,self.roll)
        path,=(self.pro/'requests'/store.VERSION).iterdir()
        self.assertFalse((path/'slots.json').exists())
        self.assertRaises(ValueError,builder.request_slots,path)

    def test_protected_destinations(self):
        for part in ('personal/0.04.00/run-1/card','requests/0.04.00/run-1','import/rolls',
                     'packages/0.08.00/card','work/0.04.00/inputs','history/previous'):
            d=self.pro/part
            (d/'LUTS').mkdir(parents=True)
            self.assertRaises(ValueError,store.save,'MyStyle',L.GRID,'bad',d)
            self.assertRaises(ValueError,R.export,d/'test.gfxroll',self.roll)
        self.assertRaises(ValueError,R.folder,'../history')
        temp=self.root/'outside'
        temp.mkdir()
        (self.pro/'import/rolls/LUTS').rmdir()
        (self.pro/'import/rolls').rmdir()
        link=self.pro/'import/rolls'
        if os.name=='nt':
            subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(link),str(temp)],check=True,capture_output=True)
        else:
            link.symlink_to(temp,target_is_directory=True)
        self.assertRaises(ValueError,R.save,self.roll)
        self.assertEqual(list(temp.iterdir()),[])

    def test_build_command_and_postconditions(self):
        def simulate(command,**options):
            self.assertEqual(command[4:7],[str(self.pro/'build.py'),'personal','--request'])
            self.assertEqual(options['cwd'],self.pro)
            run=command[-1]
            with builder.locked_request(run) as req:
                dest=self.pro/'personal'/store.VERSION/run
                folder=dest/'card'
                shutil.copytree(req/'LUTS',folder/'LUTS')
                shutil.copyfile(req/'slots.json',dest/'slots.json')
                for name in builder.PAIR:(folder/name).write_bytes(b'test')
                (dest/'verification.txt').write_text('\n'.join((
                    'GFX PRO '+store.VERSION,run,'REQUEST '+run,builder.slots_line(self.roll.menu),
                    'FFINIT.BIN 4 bytes','FFBOOT.BIN 4 bytes',
                    'PASS personal file pair','PASS personal menu tree and card inputs',
                    'PASS personal card dispatch A/B','PASS personal export '+str(folder))),encoding='utf8')
            return subprocess.CompletedProcess(command,0)
        with patch.object(R.subprocess,'run',side_effect=simulate):
            card=R.build(self.roll)
        name=card.parent.name
        self.assertEqual(card,R.verify_personal(name,self.roll))
        (card/'FFBOOT.BIN').write_bytes(b'cut')
        self.assertRaisesRegex(ValueError,'长度',R.verify_personal,name,self.roll)
        (card/'FFBOOT.BIN').write_bytes(b'test')
        proof=card.parent/'verification.txt'
        proof.write_text(proof.read_text('utf8').replace('PASS personal file pair','incomplete'),'utf8')
        self.assertRaises(ValueError,R.verify_personal,name,self.roll)
        self.assertFalse(store.CURRENT.exists())
        with patch.object(R.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
            self.assertRaises(RuntimeError,R.build,self.roll)

    def test_release_switch(self):
        def make(bank,version):
            bank.mkdir(parents=True)
            for file in names.FILES:(bank/file).write_bytes(b'table')
            for file in builder.PAIR:(bank.parent/file).write_bytes(b'fixture')
            rows=['GFX PRO '+version,'run-20261227-000000-000001',
                  'FFINIT.BIN 7 bytes','FFBOOT.BIN 7 bytes','PASS published file pair',
                  'PASS published menu tree and card inputs','PASS published card dispatch A/B',
                  f'PASS local publish {bank.parent}']
            if version==store.VERSION:rows.append(builder.slots_line(self.roll.menu))
            report=bank.parent.parent/'verification.txt'
            report.write_text('\n'.join(rows)+'\n','utf8')
            return report
        make(store.PREVIOUS,'0.03.00')
        self.assertEqual(store.default_folder(),store.PREVIOUS)
        self.assertRaisesRegex(RuntimeError,'旧版',store.save,'MyStyle',L.GRID,'no',store.PREVIOUS,automatic=True)
        report=make(store.CURRENT,store.VERSION)
        self.assertEqual(store.default_folder(),store.CURRENT)
        self.assertIn('BLUE HOUR',store.menu_names(store.CURRENT)[2])
        with R.card_write(store.CURRENT.parent.parent):
            self.assertRaisesRegex(RuntimeError,'正在生成',store.save,'MyStyle',L.GRID,'no',store.CURRENT)
        proof=report.read_text('utf8')
        for bad in (proof+'REQUEST x\n',proof+builder.slots_line(self.roll.menu),
                    proof.replace('SLOTS ','MISSING '),proof.replace('HAZE','OFF')):
            report.write_text(bad,'utf8')
            self.assertIsNone(store.default_folder())
            self.assertRaises(ValueError,store.save,'MyStyle',L.GRID,'no',store.CURRENT)
        report.write_text(proof,'utf8')
        marker=report.parent/'.stage-pending.json'
        marker.touch()
        self.assertIsNone(store.default_folder())
        self.assertRaises(ValueError,store.save,'MyStyle',L.GRID,'no',store.PREVIOUS)
        marker.unlink()
        store.save('MyStyle',L.GRID,'ok',store.CURRENT,automatic=True,local=False)
        self.assertEqual(store.default_folder(),store.CURRENT)


if __name__=='__main__':
    unittest.main()

