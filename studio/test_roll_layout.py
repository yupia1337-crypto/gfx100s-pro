"""Read-only virtual layouts and pure controller doubles. No input synthesis."""
import os
os.environ['QT_QPA_PLATFORM']='offscreen'
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication,QPushButton,QLineEdit
from PySide6.QtGui import QFontDatabase

import looks as L
import studio
import roll_ui as ui


class Layout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        if cls.app.platformName()!='offscreen':
            raise RuntimeError('Offscreen layout check only')
        for name in ('msyh.ttc','msyhbd.ttc','consola.ttf','consolab.ttf'):
            QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name))
        cls.app.setStyle('Fusion')
        cls.app.setStyleSheet(studio.STYLE)

    def test_visible_or_scroll_reachable(self):
        for width,height in ((1024,576),(1920,1080)):
            with patch.dict(os.environ,GFX_LAYOUT_SCREEN=f'{width}x{height}'):
                main=studio.Studio()
                dialog=ui.RollDialog(main)
                for win in (main,dialog):
                    win.show()
                    self.app.processEvents()
                    pane=win.viewport_area
                    body=pane.widget()
                    dx=pane.horizontalScrollBar().maximum()
                    dy=pane.verticalScrollBar().maximum()
                    print(type(win).__name__,width,height,'window',win.size().toTuple(),
                          'body',body.size().toTuple(),'scrollable',dx,dy)
                    self.assertLessEqual(win.width(),width-16)
                    self.assertLessEqual(win.height(),height-48)
                    self.assertEqual(dx,0)
                    if height==576:self.assertGreater(dy,0)
                    else:self.assertEqual(dy,0)
                    for w in body.findChildren(QPushButton)+body.findChildren(QLineEdit):
                        xy=w.mapTo(body,QPoint())
                        self.assertGreaterEqual(min(xy.x(),xy.y()),0)
                        self.assertLessEqual(xy.x()+w.width(),pane.viewport().width()+dx)
                        self.assertLessEqual(xy.y()+w.height(),pane.viewport().height()+dy)
                    self.assertTrue(any(b.text()==('单表输出' if win is main else '生成个人包…')
                                        for b in body.findChildren(QPushButton)))
                dialog.deleteLater()
                main.deleteLater()

    def test_target_frozen_before_confirmation(self):
        field=lambda text:SimpleNamespace(text=lambda:text)
        parent=SimpleNamespace(current=lambda:L.GRID,export_credit=lambda:'test',
                               combo=SimpleNamespace(currentText=lambda:'test'))
        control=SimpleNamespace(selected=2,name=field('一日光影'),
                fields=[None,None,[field('蓝调'),field('BLUE HOUR'),field('BLUE')]],
                parent=lambda:parent,replace_table=Mock(),error=Mock())
        control.destination=lambda i:ui.RollDialog.destination(control,i)
        with patch.object(ui,'confirm',return_value=False) as prompt:
            ui.RollDialog.from_editor(control)
            control.replace_table.assert_not_called()
            for text in ('一日光影','03','蓝调','BLUE HOUR','Cinestill800T.cube'):
                self.assertIn(text,prompt.call_args.args[2])
        def confirm(*args):
            control.selected=5
            return True
        with patch.object(ui,'confirm',side_effect=confirm):
            ui.RollDialog.from_editor(control)
            control.replace_table.assert_called_once_with(2,L.GRID,'test')
        control.error.assert_not_called()

    def test_success_folder(self):
        control=SimpleNamespace(note=Mock())
        path=Path('personal')/'example'/'card'
        with patch.object(ui,'report_box') as report:
            ui.RollDialog.built(control,path)
            self.assertEqual(report.call_args.kwargs['folder'],path.parent)
            for text in ('slots.json','verification.txt','整套保留',str(path.parent),str(path),'整个 LUTS'):
                self.assertIn(text,report.call_args.args[2])

    def test_edit_one_resets_stale_sync(self):
        parent=SimpleNamespace(set_external=Mock(),slot_name='MyStyle',sync_enabled=True)
        roll=SimpleNamespace(title='Test',tables=[L.GRID]*6,aliases=list(L.LABELS),credits=['test']*6)
        control=SimpleNamespace(selected=2,parent=lambda:parent,dirty=False,key='saved',roll=roll,accept=Mock())
        with patch.object(ui,'confirm',return_value=False):
            ui.RollDialog.edit_one(control)
        self.assertTrue(parent.sync_enabled)
        parent.set_external.assert_not_called()
        with patch.object(ui,'confirm',return_value=True):
            ui.RollDialog.edit_one(control)
        self.assertEqual(parent.slot_name,'Cinestill800T')
        self.assertEqual(parent.roll_slot,2)
        self.assertFalse(parent.sync_enabled)
        control.accept.assert_called_once()


if __name__=='__main__':
    unittest.main()

