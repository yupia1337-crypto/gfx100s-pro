"""Local first. Card mutations are always explicit, reversible operations."""
from pathlib import Path
from ui import *
import lab,store,walls,maintenance as mt


class Maintenance(Page):
    def __init__(self,app):
        super().__init__(app,"版本与备份","SD 版",[
            btn("使用说明",app.guide,"info","plain"),
            btn("选择测试卡",self.pick,"boot","primary")])
        self.info={}
        self.source=None
        self.preflight=None
        self.receipt=None
        self.copies=[]
        left=QVBoxLayout()
        left.setSpacing(13)
        self.content.addLayout(left,5)
        block,body=box(17,11)
        left.addWidget(block)
        self.location=Elide("尚未选择测试卡","h")
        self.refresh_btn=btn("",self.rescan,"reset","plain","重新读取")
        self.card_state=label("未连接","pill")
        body.addLayout(row((self.location,1),self.card_state,self.refresh_btn))
        body.addWidget(rule())
        items=[]
        self.values=[]
        for t in ("SD 启动版","壁纸","色表文件","CSV 日志"):
            value=label("—","number")
            self.values.append(value)
            group=QVBoxLayout()
            group.setSpacing(4)
            group.addWidget(value)
            group.addWidget(label(t,"sub"))
            items.append((group,1))
        body.addLayout(row(*items))
        self.detail=label("只读扫描版本、容量和文件数量，可选择读卡器根目录或本机卡包。","muted",True)
        body.addWidget(self.detail)
        self.panel,self.work=box(16,11)
        left.addWidget(self.panel,1)
        self.work.addLayout(row(label("资源快照","h"),None,btn("打开资料库",self.library,"folder","plain")))
        self.history=table(["备份时间","内容","文件"],[116,0,62])
        self.work.addWidget(self.history,1)
        self.history.itemSelectionChanged.connect(self.selected)
        self.restore_btn=btn("恢复到草稿",self.restore,"reset")
        self.card_copy=btn("备份卡上资源",self.backup,"save")
        self.work.addLayout(row(self.restore_btn,None,self.card_copy))
        self.snap=label("保存壁纸、胶片和仪表配置。升级时另存旧版及完整日志。","sub",True)
        self.work.addWidget(self.snap)
        aside=QWidget()
        panel=layout(aside,V,m=(0,0,5,0),gap=13)
        side=scroll(aside,344)
        side.setMaximumWidth(515)
        self.content.addWidget(side,4)
        box1,b=box(16,10)
        panel.addWidget(box1)
        b.addLayout(row(label("本机版本","h"),None,label("GFX PRO    "+lab.VERSION,"token")))
        b.addWidget(label("带高光红晕、辉光、胶片日期戳和六槽肩屏。开机默认保留原厂显示，光效和日期默认关闭。","muted",True))
        self.verify_btn=btn("检查本机包",lambda:self.release("check"),"check")
        self.inspect_btn=btn("只读预检",lambda:self.release("preflight"),"boot")
        b.addLayout(row((self.verify_btn,1),(self.inspect_btn,1)))
        self.upgrade_btn=btn("备份并升级至 "+lab.VERSION,lambda:self.release("deploy"),"save","primary")
        b.addWidget(self.upgrade_btn)
        self.rollback_btn=btn("回退 0.22.01",lambda:self.release("rollback"),"reset","plain")
        self.stash=Combo()
        b.addLayout(row((self.stash,1),self.rollback_btn))
        self.status=label("选择 GFX-DEMO 根目录读取版本。0.23.06 使用 F 盘回退记录，旧版使用 E 盘记录。","muted",True)
        b.addWidget(self.status)
        entry,ed=box(16,10)
        panel.addWidget(entry)
        ed.addLayout(row(label("资源同步","h"),None,label("相机关闭后操作","sub")))
        self.selection=Combo(["全部本机草稿","肩屏与配置草稿","胶片草稿","全部资源（含发行默认值）"])
        self.selection.currentIndexChanged.connect(self.set_keys)
        ed.addWidget(self.selection)
        self.quantity=label("","accent",True)
        ed.addWidget(self.quantity)
        self.output=btn("导出到电脑",self.export,"export")
        self.write=btn("同步到卡",self.sync,"save")
        ed.addLayout(row((self.output,1),(self.write,1)))
        self.default=btn("恢复卡上的发行资源",lambda:self.sync(True),"reset","plain")
        ed.addWidget(self.default)
        ed.addWidget(label("同步前自动备份有变化的资源。回退肩屏补丁时，资源须与安装时一致，请保留同步前的备份。","sub",True))
        self.results=btn("打开上次记录",self.open_record,"folder","plain")
        panel.addWidget(self.results)
        panel.addStretch()

    def library(self):
        self.main.show_location(self.lib.root)

    def open_record(self):
        if self.receipt:self.main.show_location(self.receipt)

    def pick(self):
        path=open_folder(self,"选择测试卡根目录或本机卡包")
        if path:self.load(Path(path))

    def rescan(self):
        if self.source:self.load(self.source)

    def load(self,source):
        if self.main.busy("card"):return
        self.source=source
        self.preflight=None
        self.info={}
        self.location.setText(str(source))
        self.status.setText("正在读取卡上目录。")
        self.detail.setText("读取启动版本与资源清单…")
        self.stash.clear()
        for val in self.values:val.setText("—")
        self.toggle()
        def ready(info):
            self.info=info
            self.source=info["root"]
            self.location.setText(str(self.source))
            s=info["current"]
            self.card_state.setText("已识别" if s else "只读")
            self.detail.setText("可用空间  "+size_str(info["free"])+"    ·    "+
                 ("启动双文件齐全" if info["has_boot"] else "未发现完整的启动双文件"))
            for a,v in zip(self.values,[s or "未知",info["walls"],info["films"],info["logs"]]):
                a.setText(str(v))
            patch=s in mt.PATCH_CODES
            target=mt.rollback_target(s)
            drive=info["rollback_drive"]
            self.rollback_btn.setText("回退 "+target)
            for x in info["choices"]:self.stash.addItem(x.removeprefix(f"sd-{drive}-{s or lab.VERSION}-"),x)
            self.status.setText(f"已识别 {s}。请在 {drive} 盘根目录核对补丁回退记录。" if patch and not info["rollback_root"] else
                    f"已识别 {s}。未匹配到回退至 {target} 的原始记录。" if patch and not info["choices"] else
                    f"已识别 {s}。回退到 {target} 会保留原有壁纸和日志。" if patch else
                    "当前版本已安装。若需回退，选择原始升级记录。" if s==lab.VERSION else
                    "已识别旧版。只读预检将核对版本、回退条件和原日志。" if info["e"] and s==lab.PRIOR.name else
                    "选择与原始部署记录相符的 GFX-DEMO 根目录。其他目录可用于查看资料。")
            if info["choices"] and not s:self.status.setText("发现中断的升级记录。请保留卡上文件，按原记录恢复。")
            self.say("已读取测试卡。照片、日志及版本均保持原样。")
            self.toggle()
        self.task("正在读取版本与资源",lambda:mt.inventory(source),ready)

    def restore(self):
        sel=chosen(self.history)
        if not sel:return
        folder,t,_,keys=self.copies[sel[0]]
        page=self.main.pages.get("wall")
        if page and not page.ensure_saved():return
        if not confirm(self,"恢复草稿",t+" 的备份会覆盖以下本机草稿。当前内容会先留存。\n\n"+mt.describe(keys)+"\n此操作只改变本机资料库。","恢复到本机"):return
        def success(value):
            previous,changed=value
            if page:
                page.reload_tiles()
                page.load_slot(page.slot)
            if any(k in store.LUTS for k in keys):
                labpage=self.main.get("lab")
                labpage.refresh_luts()
                labpage.schedule()
            if previous:self.receipt=previous
            self.activate()
            self.say(f"已恢复 {len(changed)} 个草稿文件。")
        self.task("恢复本机草稿",lambda:self.lib.restore_to_drafts(folder),success)

    def export(self):
        directory=open_folder(self,"选择电脑上的导出目录")
        if not directory:return
        keys=self.assets
        def done(folder):
            self.receipt=folder
            self.say(f"已导出 {len(keys)} 个文件至 {folder}")
        self.task("导出资源副本",lambda:self.lib.export(directory,keys),done)

    def backup(self):
        src=self.source
        def done(folder):
            self.receipt=folder
            self.activate()
            self.say(f"已将 {len(store.ASSETS)} 个资源文件备份到本机。")
        self.task("读取并备份卡上资源",lambda:store.backup(self.lib,src),done)

    def sync(self,original=False):
        if self.main.testing or self.main.busy("card"):return
        src=self.source
        current=self.info.get("current")
        if not self.real() or current not in store.RESOURCE_VERSIONS:return
        keys=store.ASSETS if original else self.assets
        if not keys:return
        title="恢复发行资源" if original else "将资源写入测试卡"
        source="发行包默认资源" if original else "本机资源"
        names="\n".join(keys) if len(keys)<=8 else str(len(keys))+" 个文件（包含兼容文件名）"
        if not confirm(self,title,
             f"目标  {src}    GFX-DEMO   ·   {current}\n来源  {source}\n\n{mt.describe(keys)}\n{names}\n\n"
             "将先备份有变化的旧文件，再进行替换。保留照片、拍摄日志和启动程序。\n请在操作完成后再取卡。",
             title):return
        def ready(value):
            copy,changes=value
            if copy:self.receipt=copy
            self.activate()
            self.status.setText(f"已备份并更新 {len(changes)} 个文件。请重新加载 SD 版。" if changes else "卡上资源已一致。")
            self.say(self.status.text())
        self.task("资源备份、同步及读回",lambda:store.sync(self.lib,src,keys,original=original,expected_version=current),ready)

    def release(self,action):
        if self.main.busy("card") or (self.main.testing and action!="check"):return
        src=self.source
        choice=self.stash.currentData()
        if action=="deploy":
            if not src or self.preflight!=src:return
            if not confirm(self,"备份并升级 SD 版",
                 f"GFX-DEMO    E 盘   ·   0.22.01   →   {lab.VERSION}\n\n"
                 "备份原启动包、壁纸和所有日志，安装新版和 6 张壁纸。此操作使用发行包默认资源，本机草稿稍后可单独同步。\n\n"
                 "请关闭其他读写测试卡的软件，并在确认完成后再取卡。","备份并安装"):return
        if action=="rollback":
            if not choice:return
            patch=mt.PATCH_ISSUE.fullmatch(choice)
            drive=patch["drive"] if patch else "E"
            detail=(f"从 {patch['version']} 回退到 {mt.rollback_target(patch['version'])}。壁纸、滤镜、照片和日志均会保留。若资源已改变，回退会暂停。"
                    if patch else
                    "恢复 0.22.01 启动包和原壁纸，保留后续新增日志及照片。若有资源冲突，先备份自定义资源并恢复发行资源。")
            if not confirm(self,"回退 SD 版",
                 f"GFX-DEMO    {drive} 盘\n"+choice+"\n\n"+detail,"恢复旧版"):return
        caption={"check":"复核本机发布包","preflight":"只读核对测试卡","deploy":"备份并升级，请保持读卡器连接",
                 "rollback":"恢复旧版，请保持读卡器连接"}[action]
        self.status.setText(caption+"…")
        def ready(value):
            text,self.receipt=value
            self.status.setText(text)
            if action=="preflight":self.preflight=src
            if action in ("deploy","rollback"):
                self.preflight=None
                self.load(src)
                if not self.main.testing:QMessageBox.information(self,"操作完成",text+"\n"+str(self.receipt))
            self.say(text)
        self.task(caption,lambda:mt.run_pipeline(self.lib,action,src,choice),ready)

    def activate(self):
        self.copies=mt.list_copies(self.lib)
        fill(self.history,[[d,t,len(k)] for _,d,t,k in self.copies])
        if self.copies:
            for i,c in enumerate(self.copies):
                self.history.item(i,1).setToolTip(mt.describe(c[3])+"\n"+"\n".join(c[3]))
            self.history.selectRow(0)
        self.status_copy()
        self.set_keys()

    def status_copy(self):
        if not self.copies:
            self.snap.setText("首次备份或替换资源后会在此保留快照。升级记录单独存放。")
        else:self.selected()

    def selected(self):
        choice=chosen(self.history)
        self.restore_btn.setEnabled(bool(choice))
        if choice:
            self.snap.setText(mt.describe(self.copies[choice[0]][3])+"   ·   恢复仅更新电脑上的草稿。")

    def set_keys(self,*_):
        self.assets=mt.group(self.lib,self.selection.currentIndex())
        self.quantity.setText(mt.describe(self.assets))
        self.quantity.setToolTip("\n".join(self.assets))
        self.toggle()

    def toggle(self):
        busy=self.main.busy("card")
        info=self.info
        current=info.get("current")
        active=current in store.RESOURCE_VERSIONS
        valid=bool(info.get("e")) and current==lab.PRIOR.name
        items=bool(getattr(self,"assets",()))
        if not info:self.card_state.setText("未读取" if self.source else "未连接")
        for btn_,on in (
            (self.inspect_btn,valid),(self.upgrade_btn,valid and self.preflight==self.source),
            (self.stash,self.stash.count()),(self.rollback_btn,self.stash.count()),
            (self.refresh_btn,self.source),(self.verify_btn,True),(self.restore_btn,chosen(self.history)),
            (self.card_copy,active),(self.output,items),(self.write,items and active and self.real()),
            (self.default,active and self.real()),(self.selection,True),
            (self.results,self.receipt)):
            btn_.setEnabled(bool(on) and not busy)
        self.results.setVisible(self.receipt is not None)

    def real(self):
        return bool(self.source and self.source.drive and str(self.source)==self.source.anchor
                    and len(self.source.drive)==2)

    def task(self,caption,method,done):
        def fail(err):
            self.preflight=None
            self.status.setText("未完成，请查看提示后重新读取。")
            self.toggle()
            self.fail(err)
        def finish(result):
            self.toggle()
            done(result)
            self.toggle()
        if self.run(caption,method,finish,fail=fail,long=True,key="card"):
            self.toggle()
