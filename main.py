import ctypes
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QLockFile, QSettings
from PySide6.QtGui import QIcon, QPixmap, QColor, QPainter, QPen, QFont, QShortcut
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QFrame, QMenu,
    QVBoxLayout, QHBoxLayout, QScrollArea, QMessageBox, QInputDialog, QDialog,
    QLineEdit, QCheckBox, QSizePolicy)
import accounts as db

TITLE = "Codex Account Manager"
ACCENT = "#83b4ff"
RED = "#ff898e"
GRAY = "#98a5b9"
PALETTE = [("#243959",ACCENT),("#363252","#bdb0ff"),("#423327","#ffc28d"),
           ("#243852","#93c5ff"),("#462d43","#ffaad1"),("#3a3455","#ccc4ff")]
STYLE = """
QWidget {color:#eef2fa; font: 14px "Segoe UI"; background: transparent}
QWidget#main,QDialog,QMessageBox,QInputDialog {background:#0e1118}
QFrame#row {background:#191e28;border:1px solid #282f3e;border-radius:14px}
QFrame#active {background:#17243c;border:1px solid #497ec8;border-radius:14px}
QPushButton, QLineEdit {background:#232a38;border:1px solid #353f51;border-radius:8px;
 padding:8px 14px;font-weight:600}
QPushButton:hover {background:#313b50;border-color:#53627b}
QPushButton:pressed {background:#11151e}
QPushButton#accent {background:#83b4ff;color:#0a1a39;border-color:#83b4ff}
QPushButton#accent:hover {background:#adcfff}
QPushButton#more {padding:6px;border:0;background:transparent;color:#a8b6ca}
QPushButton#more:hover {background:#30394a;color:white}
QPushButton:disabled {background:#242934;color:#8491a4;border-color:#323847}
QPushButton:focus {border:1px solid #83caff}
QMenu {background:#202734;border:1px solid #364154;padding:4px}
QMenu::item {padding:8px 20px}
QMenu::item:selected {background:#364154}
QScrollArea {border:0}
QScrollBar:vertical {width:8px;background:transparent}
QScrollBar::handle:vertical {background:#404a5a;min-height:28px;border-radius:4px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QToolTip {color:white;background:#202734;border:1px solid #364154;padding:4px}
QPushButton#filter {border:1px solid transparent;background:transparent;color:#a8b6ca}
QPushButton#filter:hover {background:#232a38}
QPushButton#filter:checked {background:#213759;color:#a6cbff;border-color:#395f99}
QPushButton#sort:checked {color:#a6cbff;border-color:#395f99}
QFrame#filters {background:#171d27;border:1px solid #293242;border-radius:11px}
QPushButton#filter {padding:6px 12px}
QLineEdit#search {font-weight:400;background:#161c26;border-color:#303948}
QLineEdit#search:focus {border-color:#83b4ff}
QLabel#activeTag {background:#243f6a;color:#a6cbff}
QLabel#limitTag {background:#40252f;color:#ff9ea6}
QLabel#activeTag,QLabel#limitTag {font-size:12px;font-weight:600;padding:2px 8px;border-radius:7px}
"""
LIGHT = """
QWidget {color:#15283a}
QWidget#main,QDialog,QMessageBox,QInputDialog {background:#f1f5f9}
QFrame#row {background:#ffffff;border-color:#d6dfe8}
QFrame#active {background:#edf4ff;border-color:#719ff2}
QPushButton,QLineEdit {background:#fff;border-color:#cdd8e3}
QPushButton:hover,QPushButton#more:hover,QPushButton#filter:hover {background:#e5edf5;color:#182b41}
QPushButton:pressed {background:#d6e5f1}
QPushButton#accent {background:#245edb;color:#fff;border-color:#245edb}
QPushButton#accent:hover {background:#194bb8}
QPushButton:disabled {background:#e3eaf0;color:#697889;border-color:#d1dce5}
QPushButton#filter,QPushButton#more {color:#425773}
QPushButton#filter:checked,QPushButton#sort:checked {background:#dceaff;color:#16479e;border-color:#9bbdf0}
QMenu,QToolTip {background:#fff;color:#15283a;border-color:#cdd8e3}
QMenu::item:selected {background:#dceaff;color:#16479e}
QScrollBar::handle:vertical {background:#b4c3d1}
QFrame#filters {background:#e5ecf3;border-color:#d6dfe8}
QLineEdit#search {background:white;border-color:#cdd8e3}
QLineEdit#search:focus {border-color:#245edb}
QLabel#activeTag {background:#d4e5ff;color:#1e4f9e}
QLabel#limitTag {background:#fce1e5;color:#aa1d38}
"""
LIGHT_INK={GRAY:"#53657b", ACCENT:"#215dca", RED:"#b62640",
           "#f8c46b":"#945509", "#343e4c":"#dce5ee", "#eef2fa":"#15283a"}

def ink(color):
    return LIGHT_INK.get(color,color) if QApplication.instance().property("light") else color

def logo():
    pix = QPixmap(256,256)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(8,8,240,240,60,60)
    p.setPen(QPen(QColor("#102347"),20,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
    for x,y,u,v in [(64,88,103,127),(103,127,64,166),(132,167,194,167),(143,89,194,89)]:
        p.drawLine(x,y,u,v)
    p.end()
    return pix

def layout(parent, vertical=False, gap=10, margins=(0,0,0,0)):
    box = (QVBoxLayout if vertical else QHBoxLayout)(parent)
    box.setContentsMargins(*margins)
    box.setSpacing(gap)
    return box

def label(text, size=14, color="#eef2fa", weight=400):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setText(str(text))
    w.setProperty("ink",color)
    w.setStyleSheet(f"font-size:{size}px;font-weight:{weight}")
    return w

def button(text, fn, style=""):
    w = QPushButton(text)
    w.setObjectName(style)
    w.setCursor(Qt.PointingHandCursor)
    if fn is not None:
        w.clicked.connect(fn)
    return w

def remaining(a):
    return min((100-w["used"] for w in a.get("windows", [])),default=-1)

def active_id():
    try:
        live = db.json.loads(db.CODEX_AUTH.read_bytes())
        key = db.login_key(live)
        if key:
            for a in db.load_accounts():
                try:
                    other = db.login_key(db.json.loads(Path(a["auth_file"]).read_bytes()))
                    if other and other[1:] == key[1:]:
                        return a["name"]
                except (KeyError,ValueError,OSError):
                    continue
    except (ValueError,OSError):
        pass
    return None

class AccountName(QLabel):
    def __init__(self,name,email):
        super().__init__()
        self.full=name
        self.setTextFormat(Qt.PlainText)
        self.setStyleSheet("font-size:15px;font-weight:600")
        self.setToolTip(email or name)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)

    def resizeEvent(self,event):
        self.setText(self.fontMetrics().elidedText(self.full,Qt.ElideMiddle,self.width()))
        super().resizeEvent(event)


def reset_label(timestamp,seconds,now):
    reset=datetime.fromtimestamp(timestamp)
    if seconds==18000:
        days=(reset.date()-datetime.fromtimestamp(now).date()).days
        if days in (0,1):
            day="today" if days==0 else "tomorrow"
            return f"Resets {day} · {reset:%H:%M}"
    return reset.strftime("Resets %a, %b %d · %H:%M")


class Meter(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setMinimumSize(166,48)
        if window and window["reset_at"]:
            self.setToolTip(time.strftime("Resets %a, %b %d at %H:%M:%S",time.localtime(window["reset_at"])))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(ink(GRAY)))
        if not self.window:
            p.drawText(0,27,"—")
            return
        w = self.window
        left = max(0,min(100,100-w["used"]))
        color = ink(ACCENT if left>25 else "#f8c46b" if left>10 else RED)
        p.setPen(QColor(color))
        p.setFont(QFont("Segoe UI",11,QFont.DemiBold))
        value=f"{left:g}% left"
        p.drawText(0,17,value)
        value_width=p.fontMetrics().horizontalAdvance(value)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ink("#343e4c")))
        p.drawRoundedRect(QRectF(0,25,self.width(),6),3,3)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(0,25,self.width()*left/100,6),3,3)
        if w["reset_at"]:
            now=time.time()
            delta=w["reset_at"]-now
            p.setPen(QColor(ink(GRAY)))
            p.setFont(QFont("Segoe UI",9))
            if delta>0:
                p.drawText(0,49,reset_label(w["reset_at"],w["seconds"],now))
                countdown=db.fmt_delta(delta)
                x=self.width()-p.fontMetrics().horizontalAdvance(countdown)
                if x>value_width+5:
                    p.drawText(x,17,countdown)
            else:
                p.drawText(0,49,"Reset pending")

class Manager(QWidget):
    switched = Signal(str,bool)

    def __init__(self):
        super().__init__()
        self.setObjectName("main")
        self.setWindowTitle(TITLE)
        self.resize(1120,790)
        self.setMinimumSize(935,490)
        self.busy=False
        self.cache=None
        self.filters=[]
        self.filter=0
        self.meters=[]
        self.switches=[]
        self.menus=[]
        self.requested=False
        self.settings=QSettings(str(db.CONFIG_DIR/"appearance.ini"),QSettings.IniFormat)
        outer=layout(self,True,15,(30,24,30,18))
        top=layout(None,False,12)
        icon=QLabel()
        icon.setPixmap(logo().scaled(40,40,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        top.addWidget(icon)
        top.addWidget(label(TITLE,24,weight=650))
        top.addStretch()
        self.theme=button("",self.toggle_theme)
        top.addWidget(self.theme)
        self.refresh=button("Refresh",self.reload)
        self.add=button("+  Add account",self.new_login,"accent")
        top.addWidget(self.refresh)
        top.addWidget(self.add)
        outer.addLayout(top)
        controls=layout(None,False,12)
        segment=QFrame()
        segment.setObjectName("filters")
        tabs=layout(segment,False,2,(3,3,3,3))
        for i in range(3):
            b=button("",lambda _,n=i:self.choose(n),"filter")
            b.setCheckable(True)
            tabs.addWidget(b)
            self.filters.append(b)
        controls.addWidget(segment)
        controls.addStretch()
        self.search=QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("Search accounts  (Ctrl+F)")
        self.search.setAccessibleName("Search accounts")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(lambda _:self.choose(self.filter))
        QShortcut("Ctrl+F",self,self.search.setFocus)
        controls.addWidget(self.search)
        self.sorted=button("Sort by remaining",self.sort,"sort")
        self.sorted.setCheckable(True)
        controls.addWidget(self.sorted)
        outer.addLayout(controls)
        self.status=label("",13,ACCENT,500)
        self.status.setWordWrap(True)
        self.status.hide()
        outer.addWidget(self.status)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll,1)
        bottom=layout(None)
        self.sync=label("",13,GRAY)
        bottom.addWidget(self.sync)
        bottom.addStretch()
        self.info=label("",13,GRAY)
        bottom.addWidget(self.info)
        outer.addLayout(bottom)
        self.apply_theme(self.settings.value("light",False,type=bool))
        self.switched.connect(self.finished)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        self.tick()

    def apply_theme(self,light):
        app=QApplication.instance()
        app.setProperty("light",light)
        labels="".join(f'QLabel[ink="{c}"] {{color:{ink(c)}}}' for c in LIGHT_INK)
        app.setStyleSheet(STYLE+(LIGHT if light else "")+labels)
        self.theme.setText("☾  Dark mode" if light else "☀  Light mode")

    def toggle_theme(self):
        light=not QApplication.instance().property("light")
        self.settings.setValue("light",light)
        self.settings.sync()
        self.apply_theme(light)
        self.cache=None
        self.tick()

    def choose(self,i):
        self.filter=i
        self.scroll.verticalScrollBar().setValue(0)
        self.cache=None
        self.tick()

    def sort(self):
        self.sorted.setText("Highest remaining first" if self.sorted.isChecked() else "Sort by remaining")
        self.choose(self.filter)

    def reload(self):
        self.requested=True
        self.refresh.setEnabled(False)
        db.STATE.wake.set()

    def note(self,text,error=False):
        self.status.setText(text)
        self.status.setProperty("ink",RED if error else ACCENT)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.status.setVisible(bool(text))

    def tick(self):
        try:
            data=db.limits_payload()
        except ValueError as exc:
            self.note(str(exc),True)
            return
        items=data["accounts"]
        active=active_id()
        if data["polling"] or self.requested:
            self.sync.setText("Refreshing usage…")
            self.requested=False
        else:
            seconds=max(0,int(data["next_poll"]-time.time()))
            self.sync.setText(f"Auto-refresh in {seconds}s")
        self.refresh.setEnabled(not data["polling"])
        self.info.setText(f'{len(items)} saved account{"s" if len(items)!=1 else ""}   ·   Local storage')
        if self.cache != (items,active) and not QApplication.activePopupWidget():
            self.cache=(items,active)
            self.render(items,active)
        for m in self.meters:
            m.update()

    def render(self,items,active):
        old=self.scroll.verticalScrollBar().value()
        ready=[a for a in items if a.get("ok") and remaining(a)>0 and not a.get("limit_reached")]
        limited=[a for a in items if a.get("limit_reached") or remaining(a)==0]
        for i,(name,group) in enumerate(zip(("All","Available","At limit"),(items,ready,limited))):
            b=self.filters[i]
            b.setText(f"{name}   {len(group)}")
            b.setChecked(self.filter==i)
        group=(items,ready,limited)[self.filter]
        query=self.search.text().strip().casefold()
        if query:
            group=[a for a in group if query in " ".join((a["email"] or "",a["nickname"] or "")).casefold()]
        if self.sorted.isChecked():
            group=sorted(group,key=remaining,reverse=True)
        page=QWidget()
        rows=layout(page,True,9,(0,0,7,0))
        self.meters=[]
        self.switches=[]
        self.menus=[]
        if group:
            line=layout(None,False,24,(19,3,19,1))
            for title,stretch in [("ACCOUNT",17),("5-HOUR LIMIT",10),("WEEKLY LIMIT",10)]:
                heading=label(title,12,GRAY,600)
                if stretch==10:
                    heading.setMinimumWidth(166)
                line.addWidget(heading,stretch)
            spacer=QWidget()
            spacer.setFixedWidth(183)
            line.addWidget(spacer)
            rows.addLayout(line)
        else:
            empty=label("Add your first account to see usage." if not items else "No accounts match this filter.",16,GRAY)
            empty.setAlignment(Qt.AlignCenter)
            rows.addSpacing(70)
            rows.addWidget(empty)
        positions={a["id"]:i for i,a in enumerate(items)}
        limited_ids={a["id"] for a in limited}
        for a in group:
            current=active==a["id"]
            card=QFrame()
            card.setObjectName("active" if current else "row")
            body=layout(card,True,6,(18,13,18,13))
            line=layout(None,False,24)
            body.addLayout(line)
            identity=QWidget()
            who=layout(identity,False,12)
            name=a["nickname"] or a["email"] or a["id"]
            bg,fg=PALETTE[positions[a["id"]]%len(PALETTE)]
            avatar=QLabel(name[0].upper())
            avatar.setAlignment(Qt.AlignCenter)
            avatar.setFixedSize(40,40)
            avatar.setStyleSheet(f"background:{bg};color:{fg};font-size:18px;font-weight:600;border-radius:20px")
            who.addWidget(avatar)
            meta=layout(None,True,3)
            who.addLayout(meta,1)
            meta.addWidget(AccountName(name,a["email"]))
            badges=layout(None,False,9)
            badges.addWidget(label((a.get("plan") or ("Loading…" if a.get("loading") else "Offline")).upper(),12,GRAY,600))
            for show,text,style in ((current,"●  Active","activeTag"),(a["id"] in limited_ids,"At limit","limitTag")):
                if show:
                    tag=QLabel(text)
                    tag.setObjectName(style)
                    badges.addWidget(tag)
            if a.get("stale"):badges.addWidget(label("Last known",12,"#f8c46b"))
            badges.addStretch()
            meta.addLayout(badges)
            line.addWidget(identity,17)
            windows=a.get("windows",[])
            for seconds in (18000,604800):
                meter=Meter(next((w for w in windows if w["seconds"]==seconds),None))
                meter.setFixedHeight(53)
                self.meters.append(meter)
                line.addWidget(meter,10)
            actions=QWidget()
            actions.setFixedWidth(183)
            buttons=layout(actions,False,6)
            launch=button("Open in Codex",lambda _,x=a:self.switch(x),"accent" if current else "")
            buttons.addWidget(launch,1)
            self.switches.append(launch)
            more=button("•••",None,"more")
            more.clicked.connect(lambda _,x=a,b=more:self.menu(x,b))
            more.setAccessibleName("Manage "+name)
            more.setToolTip("Rename, sign in again or remove")
            more.setFixedWidth(33)
            buttons.addWidget(more)
            self.menus.append(more)
            line.addWidget(actions)
            details=[]
            if a["nickname"] and a["email"]:details.append(a["email"])
            for w in [w for w in windows if w["seconds"] not in (18000,604800)]+a.get("extra",[]):
                details.append(f'{w["label"]}  {max(0,100-w["used"]):g}% left')
            if a.get("credits") and str(a["credits"])!="0":details.append("Credits "+str(a["credits"]))
            if a.get("reset_credits"):details.append("Reset cards "+str(a["reset_credits"]))
            if details:
                detail=label("   ·   ".join(details),12,GRAY)
                detail.setWordWrap(True)
                body.addWidget(detail)
            if a.get("error"):
                err=label(str(a["error"])[:160],12,RED)
                err.setWordWrap(True)
                body.addWidget(err)
            rows.addWidget(card)
        rows.addStretch()
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(old)
        self.enable_actions()

    def enable_actions(self):
        for w in self.switches+self.menus+[self.add]:
            w.setEnabled(not self.busy)

    def menu(self,a,b):
        menu=QMenu(self)
        rename=menu.addAction("Rename")
        signin=menu.addAction("Sign in again")
        menu.addSeparator()
        remove=menu.addAction("Remove account")
        choice=menu.exec(b.mapToGlobal(b.rect().bottomLeft()))
        menu.deleteLater()
        try:
            if choice==rename:
                text,ok=QInputDialog.getText(self,"Rename account","Nickname",text=a["nickname"])
                if ok:db.api_rename(a["id"],text)
            elif choice==signin:
                self.new_login()
            elif choice==remove:
                name=a["email"] or a["nickname"] or a["id"]
                if QMessageBox.question(self,"Remove account",f"Delete the saved manager login for {name}? This leaves Codex Desktop signed in.",QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
                    db.api_remove(a["id"])
            self.tick()
        except (ValueError,OSError) as exc:self.note(str(exc),True)

    def new_login(self):
        dlg=QDialog(self)
        dlg.setWindowTitle("Sign in with ChatGPT")
        dlg.setMinimumWidth(415)
        form=layout(dlg,True,16,(24,22,24,22))
        form.addWidget(label("Connect an account",20,weight=600))
        form.addWidget(label("Sign in through your browser. Existing emails update in place.",13,GRAY))
        nick=QLineEdit()
        nick.setPlaceholderText("Nickname (optional)")
        nick.setMaxLength(40)
        form.addWidget(nick)
        private=QCheckBox("Use a private browser window")
        private.setChecked(True)
        form.addWidget(private)
        start=button("Continue with ChatGPT",lambda:begin(),"accent")
        form.addWidget(start)
        copy=button("Copy sign-in link",lambda:QApplication.clipboard().setText(db.LOGIN.get().get("url","")))
        form.addWidget(copy)
        copy.hide()
        msg=label("",13,GRAY)
        msg.setWordWrap(True)
        form.addWidget(msg)
        cancel=button("Cancel",dlg.reject)
        form.addWidget(cancel)
        timer=QTimer(dlg)
        def begin():
            try:db.LOGIN.start(nick.text(),private.isChecked())
            except ValueError as exc:
                msg.setText(str(exc))
                return
            start.hide()
            nick.hide()
            private.hide()
            timer.start(300)
        def update():
            state=db.LOGIN.get()
            msg.setText(state.get("message",""))
            copy.setVisible(bool(state.get("url")))
            if state["state"]!="waiting":
                timer.stop()
                if state["state"]=="error":
                    cancel.setText("Close")
                else:
                    dlg.accept()
                    self.note(state.get("message","Account connected."))
        timer.timeout.connect(update)
        if not dlg.exec():db.LOGIN.abort()
        timer.stop()
        dlg.deleteLater()
        self.tick()

    def switch(self,a):
        name=a["email"] or a["nickname"] or a["id"]
        if QMessageBox.question(self,"Open in Codex",
            f"Close Codex Desktop and reopen as {name}?\n\nSave your work first. After five seconds, remaining Desktop processes will be forced to close. Running tasks and unsaved changes may be lost. This also changes the shared CLI login.",
            QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        self.busy=True
        self.enable_actions()
        self.note("Checking the login and restarting Codex Desktop…")
        def run():
            try:
                result=db.switch_desktop(a["id"],True)
                if result.get("waiting"):raise ValueError("A separate Codex or ChatGPT process is still open. Close it and retry.")
                self.switched.emit("Opening Codex for "+name,False)
            except Exception as exc:self.switched.emit(str(exc),True)
        threading.Thread(target=run,daemon=True).start()

    def finished(self,text,error):
        self.busy=False
        self.enable_actions()
        self.note(text,error)
        self.tick()

    def closeEvent(self,event):
        if self.busy:
            self.note("Finishing account switch before closing…")
            self.switched.connect(lambda *_: self.close(),Qt.QueuedConnection)
            event.ignore()
            return
        db.LOGIN.abort()
        db.STOP.set()
        db.STATE.wake.set()
        event.accept()

if __name__=="__main__":
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Local.CodexAccountManager")
    app=QApplication(sys.argv)
    app.setApplicationName(TITLE)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(logo()))
    db.CONFIG_DIR.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(db.CONFIG_DIR/"manager.lock"))
    if not lock.tryLock(0):
        hwnd=ctypes.windll.user32.FindWindowW(None,TITLE)
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd,9)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        sys.exit()
    try:
        window=Manager()
        window.show()
        threading.Thread(target=db.poller_loop,daemon=True).start()
        app.exec()
    finally:
        lock.unlock()
