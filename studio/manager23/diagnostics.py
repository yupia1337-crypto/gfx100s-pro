"""Read BB/GP timelines and record manual field observations separately."""
from __future__ import annotations
from pathlib import Path
import importlib.util
from functools import lru_cache
import re
from PySide6.QtCore import QAbstractTableModel,QModelIndex
from PySide6.QtWidgets import QTableView,QPlainTextEdit

import lab,observe,store
from ui import *
from media import export_report


@lru_cache(maxsize=1)
def ledger_module():
    spec=importlib.util.spec_from_file_location("studio_field_ledger",lab.PRO/"field18/ledger.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def ledger(owner):
    if owner.testing:return ledger_module().Ledger(owner.lib.root/"TestEvidence")
    return ledger_module().Ledger()


class EventList(QAbstractTableModel):
    def __init__(self,parent):
        super().__init__(parent)
        self.headers=[]
        self.rows=[]
    def fill(self,headers,items):
        self.beginResetModel()
        self.headers=headers
        self.rows=items
        self.endResetModel()
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.headers)
    def data(self,ix,role):
        if not ix.isValid():return None
        if role in (Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.ToolTipRole):
            val=self.rows[ix.row()][ix.column()]
            return "—" if val is None or val=="" else str(val)
        if role==Qt.ItemDataRole.ForegroundRole and ix.column()==1:
            value=self.rows[ix.row()][ix.column()]
            if str(value) in ("FAIL","BLOCKED","PARTIAL"):return QColor("#ff9b70")
            if str(value)=="PASS":return QColor("#7be2bd")
        return None
    def headerData(self,section,orient,role):
        if orient==H and role==Qt.ItemDataRole.DisplayRole:return self.headers[section]
        return None


def readable(x):
    """Present human notes without serialised technical evidence."""
    return re.sub(r"(?i)\b[a-f0-9]{32,}\b","",str(x or ""))


class Diagnosis(Page):
    def __init__(self,main):
        super().__init__(main,"拍摄日志","BB / GP")
        self.actions.addWidget(btn("打开日志目录",self.browse,"folder"))
        self.actions.addWidget(btn("记录实测",self.write_note,"plus"))
        self.generate=btn("导出报告",self.report,"export","primary")
        self.generate.setEnabled(False)
        self.actions.addWidget(self.generate)
        self.root=None
        self.data=None
        self.is_history=False
        self.counts=[]
        self.events=[]
        self.series=[]
        self.active=[]
        self.history=[]
        wrap=QWidget()
        self.content.addWidget(wrap)
        l=layout(wrap,gap=12)
        bar=QHBoxLayout()
        bar.setSpacing(11)
        for title in ("启动会话","黑匣子事件","GP 记录","肩屏事件","渲染事件"):
            card,g=box((13,8,13,9),1)
            g.addWidget(label(title,"muted"))
            num=label("—","number")
            self.counts.append(num)
            g.addWidget(num)
            bar.addWidget(card,1)
        l.addLayout(bar)
        self.tabs=Segments(["时间线","肩屏","渲染","录像","实验记录"])
        self.tabs.setMaximumWidth(490)
        self.tabs.changed.connect(self.changed)
        self.session=Combo(["全部会话"])
        self.session.setMaximumWidth(188)
        self.session.currentIndexChanged.connect(self.refill)
        self.find=QLineEdit()
        self.find.setPlaceholderText("筛选事件、页码或参数")
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.refill)
        self.find.textChanged.connect(lambda *_:self.delay.start(160))
        l.addLayout(row((self.tabs,6),(self.session,2),(self.find,3),btn("",self.reload,"reset","plain","刷新")))
        self.view=QTableView()
        self.model=EventList(self)
        self.view.setModel(self.model)
        self.view.setWordWrap(False)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setShowGrid(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(34)
        self.view.horizontalHeader().setDefaultAlignment(LEFT)
        self.view.horizontalHeader().setHighlightSections(False)
        self.view.selectionModel().currentRowChanged.connect(self.detail)
        self.deck=QStackedWidget()
        self.deck.addWidget(self.view)
        empty,g=box(18,12,"well")
        g.addStretch(1)
        ico=label("",align=MID)
        ico.setPixmap(icon("logs",ACCENT,36).pixmap(36,36))
        g.addWidget(ico)
        self.empty=label("从 GFXLOG 读取上一次拍摄记录","h",True,MID)
        g.addWidget(self.empty)
        self.hint=label("可选择存储卡根目录、备份目录或 GFXLOG 文件夹。","muted",True,MID)
        g.addWidget(self.hint)
        self.openlog=btn("选择文件夹",self.browse,"folder")
        self.last=btn("最近的本机归档",self.latest,"clock")
        g.addLayout(row(None,self.openlog,self.last,None))
        g.addStretch(1)
        self.deck.addWidget(empty)
        self.deck.setCurrentIndex(1)
        l.addWidget(self.deck,1)
        self.path=Elide("未读取日志。电脑分析与机主观察分开记录。","sub")
        self.hits=label("","muted")
        l.addLayout(row((self.path,1),self.hits))
        detail,d=box(14,5)
        self.headline=Elide("拍摄处理回执","strong")
        self.description=label("FX STATUS 的 LAST 是上次进入处理的序号，照片文件名请另行核对。","muted",True)
        self.warnings=Elide("渲染事件与直出 JPEG 对照后，再记录实机结果。","hint")
        self.warning_button=btn("详情",self.explain,"info","plain")
        self.warning_button.hide()
        d.addWidget(self.headline)
        d.addWidget(self.description)
        d.addLayout(row((self.warnings,1),self.warning_button))
        l.addWidget(detail)
        self.messages=[]

    def reload(self):
        if self.tabs.index()==4:self.changed()
        elif self.root:self.load(self.root)
        else:self.browse()

    def latest(self):
        candidates=[]
        for p in (lab.PRO/"history").glob("*"):
            if not p.is_dir() or p.is_junction() or p.is_symlink():continue
            for name in ("GFXLOG","previous/GFXLOG","OLD/GFXLOG"):
                folder=p/name
                if folder.is_dir() and any(folder.glob("BB*.CSV")):
                    candidates.append(folder)
        if candidates:
            self.load(max(candidates,key=lambda x:x.stat().st_mtime))
        else:self.say("未找到本机归档，请选择卡或 GFXLOG。")

    def browse(self):
        p=open_folder(self,"选择存储卡或日志目录")
        if p:self.load(p)
    def load(self,p):
        folder=Path(p).absolute()
        def parse():
            info=observe.card_info(folder)
            logs=observe.read_logs(folder)
            return info,logs
        def ready(payload):
            self.root=folder
            info,logs=payload
            self.data={"root":str(folder),"logs":logs,"card":info,"media":[],"warnings":logs["warnings"]}
            self.events=logs["timeline"]
            self.series=logs["sessions"]
            self.generate.setEnabled(True)
            self.session.blockSignals(True)
            self.session.clear()
            self.session.addItem("全部会话",None)
            for s in reversed(self.series):
                self.session.addItem(f"会话 {s['session']}    ·    {s['rows']} 条",(s["origin"],s["session"]))
            if self.series:self.session.setCurrentIndex(1)
            self.session.blockSignals(False)
            self.find.clear()
            self.tabs.set(0)
            self.changed()
            self.say("已读取 "+str(len(self.events))+" 条事件。"+("默认展示最近一次启动。" if self.series else ""))
        self.run("读取黑匣子和 GP 记录",parse,ready,key="log")
    def changed(self,*_):
        self.is_history=self.tabs.index()==4
        self.session.setEnabled(not self.is_history)
        self.generate.setEnabled(bool(self.data and not self.is_history))
        if self.is_history:
            rows=ledger(self.main).list(limit=500)
            self.history=[tuple(readable(q[k]) for k in ("recorded","outcome","version","scenario","film","note")) for q in rows]
            self.path.setText("项目实验库   /   最近 500 项   /   追加记录，保留更正前内容")
        else:
            self.path.setText(str(self.root or "未读取日志。"))
        self.refill()

    def refill(self,*_):
        if not hasattr(self,"deck"):return
        q=self.find.text().lower().strip()
        match=lambda line:not q or q in " ".join(map(str,line)).lower()
        k=self.tabs.index()
        live=self.session.currentData()
        self.messages=[]
        if k==4:
            headings=("日期","结果","版本","场景","功能","记录")
            widths=(160,120,88,180,124,0)
            values=[r for r in self.history if match(r)]
            self.active=values
            numbers=[len(self.series),len([e for e in self.events if e["source"]=="BB"]),
                     len([e for e in self.events if e["source"]=="GP"]),
                     len([e for e in self.events if e["kind"]==18]),
                     len([e for e in self.events if e["kind"]==10])]
        else:
            headings=("相对时间","来源","会话","事件","读数","文件页")
            widths=(127,65,71,203,0,130)
            seq=[e for e in self.events if not live or (e["origin"],e["session"])==live]
            numbers=[1 if live else len(self.series),sum(e["source"]=="BB" for e in seq),
                     sum(e["source"]=="GP" for e in seq),sum(self.in_topic(e,1) for e in seq),
                     sum(self.in_topic(e,2) for e in seq)]
            self.active=[]
            values=[]
            for e in seq:
                if k and not self.in_topic(e,k):continue
                line=tuple(e[key] for key in ("time","source","session","label","detail","page"))
                if match(line):
                    values.append(line)
                    self.active.append(e)
            if self.data:
                self.messages=list(self.data["logs"]["warnings"])
                for s in self.series:
                    if not live or live==(s["origin"],s["session"]):
                        self.messages.extend(f"会话 {s['session']}  ·  {a}" for a in s["warnings"])
                        if s.get("lost"):self.messages.append(f"会话 {s['session']} 报告丢失 {s['lost']} 条。")
        self.messages=list(dict.fromkeys(self.messages))
        for n,v in zip(self.counts,numbers):n.setText(str(v) if self.data else "—")
        self.model.fill(headings,values)
        for i,width in enumerate(widths):
            header=self.view.horizontalHeader()
            if width:
                header.setSectionResizeMode(i,QHeaderView.ResizeMode.Interactive)
                self.view.setColumnWidth(i,width)
            else:header.setSectionResizeMode(i,QHeaderView.ResizeMode.Stretch)
        self.hits.setText(f"{len(values)} 条")
        self.warnings.setText((str(len(self.messages))+" 条提示   ·   "+self.messages[0]) if self.messages
            else "实验库区分机主观察、模拟和构建结果。" if self.is_history else "读取到的事件描述处理流程，实际画面请对照直出照片。")
        self.warning_button.setVisible(bool(self.messages))
        self.deck.setCurrentIndex(0 if values else 1)
        if values:
            i=0 if k==4 else len(values)-1
            self.view.selectRow(i)
            self.view.scrollTo(self.model.index(i,0))
        else:
            self.empty.setText("没有符合条件的事件" if self.data or self.is_history else "选择卡或本机日志目录")
            self.hint.setText("试试其他会话或清空搜索条件。" if k or q else "请选择 GFXLOG 文件夹或包含它的上层目录。")
            self.headline.setText("未选中事件")
            self.description.setText("没有日志只能说明缺少记录。")
    @staticmethod
    def in_topic(e,k):
        if e["source"]=="GP":return False
        a=e["kind"]
        code=(e.get("b") or 0)>>8 if a==5 else 0
        if k==1:return a==18 or 0x830<=code<=0x832 or code==0x80f
        if k==2:return a==10 or 0x833<=code<=0x835
        if k==3:return a==11 or "录像" in e["label"] or "视频" in e["label"]
        return True

    def detail(self,index,*_):
        if not index.isValid() or index.row()>=len(self.active):return
        e=self.active[index.row()]
        if self.is_history:
            self.headline.setText("   ·   ".join(e[:5]))
            self.description.setText(e[-1][:173])
            self.description.setToolTip(e[-1])
        else:
            self.headline.setText(f"{e['label']}    {e['detail']}   /   {e['page']}")
            raw=(f"事件 {e['kind']}   A {e['a']}   B {e['b']}" if e["source"]=="BB" else "拍摄事件")
            self.description.setText(f"{e['time']}    序号 {e['seq']}     {raw}")
    def explain(self):
        dlg=QDialog(self)
        dlg.setWindowTitle("读取提示")
        dlg.resize(590,368)
        l=layout(dlg,m=18)
        body=QPlainTextEdit()
        body.setReadOnly(True)
        body.setPlainText("\n\n".join(self.messages))
        l.addWidget(body)
        l.addWidget(btn("关闭",dlg.accept))
        dlg.exec()
    def report(self):
        if self.data:export_report(self,dict(self.data),"GFX-黑匣子")
    def write_note(self):
        dlg=QDialog(self)
        dlg.resize(496,412)
        dlg.setWindowTitle("记录现场观察")
        l=layout(dlg,m=18)
        version=QLineEdit(lab.VERSION)
        session=QLineEdit()
        session.setPlaceholderText("可选的 BB 关联会话")
        if self.session.currentData():session.setText(str(self.session.currentData()[1]))
        l.addWidget(label("实测版本与启动会话","strong"))
        l.addLayout(row(version,session))
        scenario=QLineEdit()
        scenario.setPlaceholderText("实测场景，例如夜景灯芯和反光边缘")
        film=QLineEdit()
        film.setPlaceholderText("滤镜、功能或参数")
        l.addWidget(scenario)
        l.addWidget(film)
        outcome=Combo(["已观察","成功","失败","部分完成","无法判定","受阻"])
        l.addLayout(row(label("机主观察"),(outcome,1)))
        note=QPlainTextEdit()
        note.setPlaceholderText("输入照片编号、看到的效果或失败现象…")
        l.addWidget(note,1)
        l.addWidget(label("写入本机实验库。后续更正会独立新增一条。","muted"))
        controls=QDialogButtonBox()
        controls.addButton("保存记录",QDialogButtonBox.ButtonRole.AcceptRole)
        controls.addButton("取消",QDialogButtonBox.ButtonRole.RejectRole)
        controls.accepted.connect(dlg.accept)
        controls.rejected.connect(dlg.reject)
        l.addWidget(controls)
        while dlg.exec()==QDialog.DialogCode.Accepted:
            if not re.fullmatch(r"\d+\.\d\d\.\d\d",version.text().strip()) or not scenario.text().strip() or not note.toPlainText().strip():
                self.fail("请填写版本、场景和观察内容。")
                continue
            ledger(self.main).add(version=version.text().strip(),session=session.text().strip(),
                kind="owner",outcome=("OBSERVED","PASS","FAIL","PARTIAL","INCONCLUSIVE","BLOCKED")[outcome.currentIndex()],
                scenario=scenario.text().strip(),film=film.text().strip(),note=note.toPlainText().strip(),
                evidence=str(self.root or "") if session.text().strip() else "")
            self.tabs.set(4)
            self.find.clear()
            self.changed()
            break
