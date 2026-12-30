"""Local roll editor. Changes stay in the dialog until an explicit action."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDialog, QComboBox, QLineEdit, QGridLayout, QVBoxLayout,
    QRadioButton, QButtonGroup, QSlider, QFileDialog, QInputDialog, QMessageBox, QPushButton)
import looks as L
import import_looks as imports
import preflight
import rolls as R
from studio import label,button,row,Compare,confirm,Task,qimage,report_box,window_body


class SlotField(QLineEdit):
    focused=Signal()

    def focusInEvent(self,event):
        super().focusInEvent(event)
        self.focused.emit()


class RollDialog(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('六槽胶卷库   /   Studio '+R.store.STUDIO_VERSION)
        self.setStyleSheet('QLineEdit{background:#20252b;border:1px solid #42484f;padding:7px;border-radius:5px}'
                           'QLineEdit:focus{border-color:#f8b484} QRadioButton{spacing:5px}'
                           'QRadioButton:checked{color:#f8b484;font-weight:bold}'
                           'QRadioButton::indicator{width:12px;height:12px;border-radius:7px;border:1px solid #8493a2}'
                           'QRadioButton::indicator:checked{background:#f8b484;border-color:#f8b484}'
                           'QComboBox{font:14px "Microsoft YaHei UI"}')
        self.worker=None
        self.dirty=False
        self.key=self.version=None
        self.other=None
        self.selected=getattr(parent,'roll_slot',0)
        outer=QVBoxLayout(window_body(self,(1110,650),(960,650)))
        outer.setContentsMargins(20,16,20,16)
        outer.setSpacing(12)
        top=row(outer)
        top.addWidget(label('六槽胶卷库','logo'))
        self.shelf=QComboBox()
        self.shelf.setMinimumWidth(190)
        self.shelf.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.shelf.activated.connect(self.switch)
        top.addWidget(self.shelf,1)
        for text,fn in (('新建',self.new),('复制',self.duplicate),('历史恢复…',self.history),
                        ('导入整套…',self.open_roll),('导出整套…',self.share)):
            top.addWidget(button(text,fn))
        body=row(outer)
        body.setSpacing(18)
        left=QVBoxLayout()
        left.setSpacing(10)
        body.addLayout(left,6)
        title=row(left)
        title.addWidget(label('套装名'))
        self.name=QLineEdit()
        self.name.textEdited.connect(self.edited)
        title.addWidget(self.name,1)
        self.state=label('','dim')
        title.addWidget(self.state)
        title.addWidget(button('保存胶卷',self.commit,True))
        grid=QGridLayout()
        grid.setSpacing(8)
        left.addLayout(grid,1)
        for j,s in enumerate(('槽位','电脑别名','机身长名','当前短码')):
            grid.addWidget(label(s,'dim'),0,j)
        self.fields=[]
        self.choice=QButtonGroup(self)
        for i in range(6):
            radio=QRadioButton(f'0{i+1}')
            radio.setToolTip(R.names.FILES[i]+'   /   菜单值 '+str(i+4))
            self.choice.addButton(radio,i)
            grid.addWidget(radio,i+1,0)
            fields=[]
            for j,w in enumerate((110,130,76),1):
                field=SlotField()
                field.setMinimumWidth(w)
                field.textEdited.connect(lambda _,k=i:self.edited(k))
                field.focused.connect(lambda k=i:self.select(k))
                grid.addWidget(field,i+1,j)
                fields.append(field)
            self.fields.append(fields)
        grid.setColumnStretch(1,4)
        grid.setColumnStretch(2,5)
        grid.setColumnStretch(3,2)
        for i in range(1,7):grid.setRowStretch(i,1)
        self.choice.idClicked.connect(self.select)
        left.addWidget(label('电脑别名可用中文。机身仅用大写 A–Z、数字和词间单个空格。','dim'))
        self.widths=label('','value')
        left.addWidget(self.widths)
        actions=row(left)
        actions.addWidget(button('用主窗口效果替换',self.from_editor))
        actions.addWidget(button('导入 CUBE / XMP…',self.import_one))
        actions.addWidget(button('送到主窗口微调',self.edit_one))
        right=QVBoxLayout()
        body.addLayout(right,5)
        reference=row(right)
        reference.addWidget(label('左侧对照'))
        self.ref=QComboBox()
        self.ref.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.ref.activated.connect(self.compare)
        reference.addWidget(self.ref,1)
        reference.addWidget(label('右侧 · 当前槽'))
        self.view=Compare()
        self.view.setMinimumWidth(315)
        right.addWidget(self.view,1)
        slider=QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0,100)
        slider.setValue(self.view.split)
        slider.valueChanged.connect(self.split)
        right.addWidget(slider)
        self.info=label('')
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(52)
        right.addWidget(self.info)
        right.addWidget(button('六槽对照与来源…',self.details))
        outer.addWidget(label('仅导出 LUTS 会保留机身旧名称和内嵌表。生成个人包会写入六个名称、前五张内嵌表和六张 SD 表。第 6 槽只读 SD。','dim'))
        footer=row(outer)
        self.note=label('','dim')
        self.note.setWordWrap(True)
        footer.addWidget(self.note,1)
        footer.addWidget(button('仅导出 LUTS',self.tables))
        footer.addWidget(button('生成个人包…',self.build,True))
        footer.addWidget(button('关闭',self.reject))
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        key=parent.roll_selection
        if key:
            try:
                self.read(key,R.versions(key)[0])
                return
            except Exception as e:
                self.error(e)
        self.install(R.Roll.factory())
        self.note.setText('选择槽位后可替换颜色。导入整套可打开随附的「一日光影」示例。')

    def error(self,e):
        warning=QMessageBox(self)
        warning.setWindowTitle('未完成')
        warning.setTextFormat(Qt.TextFormat.PlainText)
        warning.setText(str(e)[:700])
        warning.exec()

    def can_leave(self):
        return not self.dirty or confirm(self,'未保存的胶卷','放弃本次草稿？保存在胶卷库中的历史版本仍保留。')

    def reject(self):
        if not self.worker and self.can_leave():
            super().reject()

    def closeEvent(self,event):
        if self.worker:
            event.ignore()
        else:
            super().closeEvent(event)

    def edited(self,i=None):
        self.dirty=True
        self.state.setText('未保存')
        if isinstance(i,int):
            self.select(i)

    def catalog(self):
        rows=R.index()
        self.shelf.clear()
        self.shelf.addItem('新胶卷  /  草稿',None)
        self.ref.clear()
        self.ref.addItem('原图',None)
        self.ref.addItem('主窗口效果','main')
        for key,v,name in rows:
            text=(name or '损坏 · 可查历史')+f'   v{v}'
            self.shelf.addItem(text,(key,v))
            if key==self.key:
                self.shelf.setCurrentIndex(self.shelf.count()-1)
            if name:
                self.ref.addItem(text,(key,v))
        self.other=None

    def install(self,roll,key=None,v=None,draft=False):
        self.roll,self.key,self.version=roll,key,v
        self.parent().roll_selection=key
        self.name.setText(roll.title)
        self.catalog()
        for fields,alias,item in zip(self.fields,roll.aliases,roll.menu['slots']):
            for f,val in zip(fields,(alias,item['long'],item['short'])):
                f.setText(val)
                f.setCursorPosition(0)
        self.dirty=draft
        self.state.setText('未保存' if draft else f'v{v}' if v else '草稿')
        self.note.setText('选择左侧对照，可与其他胶卷的同一槽位比较。')
        self.view.a=None
        self.select(self.selected)

    def sync(self):
        self.roll.title=self.name.text()
        for i,(alias,long,short) in enumerate(self.fields):
            self.roll.aliases[i]=alias.text()
            self.roll.menu['slots'][i].update(long=long.text(),short=short.text())
        self.roll.metadata()
        return self.roll

    def read(self,key,v):
        self.install(R.load(R.revision(key,v)),key,v)

    def switch(self,index):
        target=self.shelf.itemData(index)
        if target==(self.key,self.version):
            return
        try:
            if self.can_leave():
                if target:self.read(*target)
                else:self.install(R.Roll.factory())
        except Exception as e:self.error(e)
        finally:
            old=self.shelf.findData((self.key,self.version)) if self.key else 0
            if old<0:
                old=next((i for i in range(self.shelf.count()) if self.shelf.itemData(i)==(self.key,self.version)),0)
            self.shelf.setCurrentIndex(old)

    def new(self):
        if self.can_leave():
            try:self.install(R.Roll.factory())
            except Exception as e:self.error(e)

    def duplicate(self):
        try:
            roll=self.sync()
            name,ok=QInputDialog.getText(self,'复制到胶卷库','副本名称',text=roll.title+' 副本')
            if ok:
                from dataclasses import replace
                clone=replace(roll,title=name)
                self.read(*R.save(clone))
        except Exception as e:self.error(e)

    def commit(self):
        try:
            if self.key and not self.dirty:
                self.note.setText('当前版本已保存。')
                return
            self.read(*R.save(self.sync(),self.key,self.version))
            self.note.setText('已存入本地胶卷库。旧版本可从「历史恢复」找回。')
        except Exception as e:self.error(e)

    def history(self):
        if not self.can_leave():return
        try:
            options=[]
            for key,head,title in R.index():
                for v in R.versions(key)[1:]:
                    options.append((f'{title or key}   /   v{v}   ·   {key[5:20]}',key,head,v))
            if not options:raise ValueError('尚无较早版本。保存修改后会保留上一版。')
            selected,ok=QInputDialog.getItem(self,'恢复历史版本','恢复为新版本，保留当前版本及历史记录',
                                              [x[0] for x in options],0,False)
            if ok:
                _,key,head,v=next(r for r in options if r[0]==selected)
                self.read(*R.restore(key,head,v))
                self.note.setText(f'已恢复 v{v} 的名称和六张表，当前为 v{self.version}。')
        except Exception as e:self.error(e)

    def open_roll(self):
        path=QFileDialog.getOpenFileName(self,'导入整套到草稿',str(R.store.PRO/'import'),'六槽胶卷 (*.gfxroll)')[0]
        if not path:return
        try:
            roll=R.load(path)
            if self.can_leave():
                self.install(roll,draft=True)
                self.note.setText('导入完成。确认别名、机身名称和效果后，点「保存胶卷」加入本地库。')
        except Exception as e:self.error(e)

    def share(self):
        try:
            roll=self.sync()
            path=QFileDialog.getSaveFileName(self,'导出完整胶卷到新文件',
                 str(R.store.PRO/'import'/('GFX-'+R.stamp('roll')+'.gfxroll')),'六槽胶卷 (*.gfxroll)')[0]
            if path:
                saved=R.export(path,roll)
                self.note.setText('已导出整套 · '+saved.name)
                report_box(self,'整套备份 · 含名称与六表',str(saved))
        except Exception as e:self.error(e)

    def select(self,i):
        changed=self.selected!=i or self.view.a is None
        self.selected=i
        self.parent().roll_slot=i
        self.choice.button(i).setChecked(True)
        _,long,short=self.fields[i]
        def meter(f,limit):
            text=f.text()
            try: n=R.names.width(text)
            except KeyError:return '字符错误'
            return f'{n}/{limit}'+(' 超宽' if n>limit else '')
        self.widths.setText(f'0{i+1}   {R.names.FILES[i]}    长 {meter(long,340)}    短 {meter(short,120)}')
        if changed or not self.dirty:self.preview()

    def split(self,v):
        self.view.split=v
        self.view.update()

    def compare(self,index):
        try:
            choice=self.ref.itemData(index)
            self.other=None if choice in (None,'main') else R.load(R.revision(*choice))
            self.preview()
        except Exception as e:
            self.ref.setCurrentIndex(0)
            self.other=None
            self.preview()
            self.error(e)

    def reference(self,i):
        if self.other:return self.other.tables[i]
        return self.parent().current() if self.ref.currentData()=='main' else L.GRID

    def preview(self):
        i=self.selected
        photo=self.parent().image
        # A small reference is enough for the split image. Numeric comparisons
        # below always use all 4096 projected nodes.
        photo=photo[::max(1,round(max(photo.shape[:2])/520)),::max(1,round(max(photo.shape[:2])/520))]
        before=self.reference(i)
        after=self.roll.tables[i]
        self.view.a=qimage(L.apply(before,photo,xp4=True))
        self.view.b=qimage(L.apply(after,photo,xp4=True))
        self.view.update()
        d=preflight.delta(preflight.projected(before),preflight.projected(after))
        self.info.setText(f'0{i+1}   ·   '+preflight.inspect(after).status+
                          f'\n16³ 对照差异   峰值 {d.peak:.2f}  ·  平均 {d.mean:.2f} 级')

    def details(self):
        try:
            roll=self.sync()
            text=['对照 '+self.ref.currentText()+'    /    按 16³ 网格、0～255 级估算。']
            ram=R.names.ram_labels(roll.menu)
            for i,(table,item) in enumerate(zip(roll.tables,roll.menu['slots'])):
                d=preflight.delta(preflight.projected(self.reference(i)),preflight.projected(table))
                text+=['',f'0{i+1}   {roll.aliases[i]}    {item["long"]}   /   {item["short"]}',
                       item['file']+'   ·   '+(ram[i][0] if i<5 else '仅 SD'),
                       d.describe('与左侧比较'),roll.credits[i]]
            report_box(self,'六槽对照与来源','\n'.join(text))
        except Exception as e:self.error(e)

    def destination(self,i):
        alias,long,short=self.fields[i]
        return (f'套装    {self.name.text()}\n槽位    0{i+1}    ·    {R.names.FILES[i]}\n'
                f'别名    {alias.text()}\n机身    {long.text()}    /    {short.text()}')

    def replace_table(self,i,table,credit):
        self.roll.put(i,table,credit)
        self.edited()
        self.select(i)
        self.preview()
        self.note.setText(f'已替换草稿第 {i+1} 槽。请按颜色更新别名、长名和短码。')

    def from_editor(self):
        try:
            i=self.selected
            parent=self.parent()
            table,source=parent.current(),parent.export_credit()
            info=(self.destination(i)+'\n\n来源    '+parent.combo.currentText()+'\n'+
                  preflight.inspect(table).status+'\n\n确认替换这张草稿色表？已保存版本和原文件保持不变。')
            if confirm(self,'确认替换目标',info):
                self.replace_table(i,table,source)
        except Exception as e:self.error(e)

    def import_one(self):
        i=self.selected
        file=QFileDialog.getOpenFileName(self,'替换当前槽颜色','','调色文件 (*.cube *.CUBE *.xmp *.XMP)')[0]
        if not file:return
        try:
            path=R.plain(file)
            space='sRGB'
            if path.suffix.lower()=='.cube':
                space,ok=QInputDialog.getItem(self,'确认色彩空间','输入、输出须为相同空间。Log、HDR 和广色域请先转为 sRGB。',
                                               imports.SPACES,0,False)
                if not ok:return
            result=imports.load(path,space)
            status='仅能部分近似' if result.partial else '导入预检'
            if confirm(self,status,self.destination(i)+'\n\n'+result.report+'\n'+
                       preflight.inspect(result.table).status+'\n替换该草稿槽的颜色？'):
                self.replace_table(i,result.table,result.credit)
        except Exception as e:self.error(e)

    def edit_one(self):
        if self.dirty or not self.key:
            self.error('请先保存胶卷，再送到主窗口。')
            return
        i=self.selected
        if not confirm(self,'送到主窗口','替换主窗口当前效果并重置调色参数？原始文件保持不变。'):return
        self.parent().set_external(self.roll.tables[i],self.roll.aliases[i],self.roll.credits[i],
                                   report=f'{self.roll.title} · 第 {i+1} 槽 · 调好后回胶卷库使用主窗口效果。')
        self.parent().roll_slot=i
        self.parent().slot_name=L.NAMES[i]
        self.parent().sync_enabled=False
        self.accept()

    def tables(self):
        try:
            path=R.tables_only(self.sync())
            report_box(self,'仅导出六张 LUT','生成于独立目录，未修改已有卡包。\n'+str(path)+
                       '\n\n单换文件时菜单名称和内嵌表沿用旧版。需要同时更新请生成个人包。')
        except Exception as e:self.error(e)

    def build(self):
        try:
            if self.dirty or not self.key:
                raise ValueError('请先保存胶卷，便于重建和恢复。')
            roll=self.sync()
            if self.version!=R.versions(self.key)[0]:
                raise ValueError('该胶卷已有更新，请重新选择或保存副本。')
            items='\n'.join(f'{i+1}    {s["long"]}  /  {s["short"]}' for i,s in enumerate(roll.menu['slots']))
            if not confirm(self,'生成独立个人包  ·  GFX PRO '+R.store.VERSION,
                        roll.title+'\n\n'+items+'\n\n仅在电脑生成，正式包保持原样。'
                        '离线构建与验证耗时较长，请等待结果。\n保存到 gfx-pro/personal/'+R.store.VERSION+'/ 独立目录。'):return
            self.note.setText('正在生成个人包并验证 A/B，完成前请保留此窗口…')
            self.setEnabled(False)
            self.worker=Task(lambda:R.build(roll),self)
            self.worker.done.connect(self.built)
            self.worker.failed.connect(self.failed)
            self.worker.finished.connect(self.finished)
            self.worker.start()
        except Exception as e:self.error(e)

    def built(self,path):
        self.note.setText('已生成独立个人包，等待真机验证。')
        report_box(self,'个人包已生成  ·  本地离线验证',
                   '个人包根目录  ·  整套保留，含 slots.json 和 verification.txt\n'+str(path.parent)+
                   '\n\n机身卡目录  ·  使用其中的 FFINIT.BIN、FFBOOT.BIN 和整个 LUTS\n'+str(path)+
                   '\n\n请勿混用不同卡包。机身 I.Q. → CUSTOM 中按长名选择并按 OK。前五槽可先显示 RAM 提示，'
                   '第六槽等待 SD。读入成功后请核对短码和实际取景、JPEG。',folder=path.parent)

    def failed(self,message):
        self.note.setText('未确认生成，请检查提示。')
        self.error(message)

    def finished(self):
        self.setEnabled(True)
        self.worker.deleteLater()
        self.worker=None

