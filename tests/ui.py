from main import *
from unittest.mock import patch
from PySide6.QtTest import QTest
import tempfile
with tempfile.TemporaryDirectory() as h:
    db.CONFIG_DIR=Path(h)
    db.CONFIG_FILE=Path(h)/"accounts.json"
    db.CODEX_AUTH=Path(h)/"auth.json"
    db.save_accounts([{"name":"fake","email":"a@example.invalid"}])
    app=QApplication([])
    app.setStyleSheet(STYLE)
    w=Manager()
    w.show()
    app.processEvents()
    assert len(w.switches)==1
    assert not app.property("light")
    w.theme.click()
    assert app.property("light")
    assert QSettings(str(db.CONFIG_DIR/"appearance.ini"),QSettings.IniFormat).value("light",False,type=bool)
    with patch.object(QMessageBox,"question",return_value=QMessageBox.No),patch.object(db,"switch_desktop") as fn:
        w.switches[0].click()
        fn.assert_not_called()
    with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes),patch.object(db,"switch_desktop",return_value={"ok":True}) as fn:
        w.switches[0].click()
        for i in range(50):
            app.processEvents()
            if not w.busy:break
            time.sleep(.02)
        assert not w.busy
        fn.assert_called_once_with("fake",True)
    QTimer.singleShot(100,lambda:app.activeModalWidget().reject())
    w.add.click()
    db.save_accounts(db.load_accounts()+[{"name":"second","email":"b@example.invalid"}])
    w.tick()
    def select_action(text):
        opened=[]
        def click():
            menu=app.activePopupWidget()
            if menu:
                opened.append([a.text() for a in menu.actions() if not a.isSeparator()])
                action=next(a for a in menu.actions() if a.text()==text)
                QTest.mouseClick(menu,Qt.LeftButton,pos=menu.actionGeometry(action).center())
        app.processEvents()
        QTimer.singleShot(60,click)
        QTest.mouseClick(w.menus[-1],Qt.LeftButton)
        assert opened==[["Rename","Sign in again","Remove account"]]
    with patch.object(QInputDialog,"getText",return_value=("New",True)):
        select_action("Rename")
    assert [a.get("nickname") for a in db.load_accounts()]==[None,"New"]
    with patch.object(w,"new_login") as login:
        select_action("Sign in again")
        login.assert_called_once()
    with patch.object(QMessageBox,"question",return_value=QMessageBox.No):
        select_action("Remove account")
        assert len(w.menus)==2
    with patch.object(QMessageBox,"question",return_value=QMessageBox.Yes):
        select_action("Remove account")
        assert db.load_accounts()[0]["name"]=="fake"
        select_action("Remove account")
    now=datetime(2026,12,23,17,10).timestamp()
    reset=datetime(2026,12,23,17,45).timestamp()
    assert reset_label(reset,604800,now)=="Resets Wed, Dec 23 · 17:45"
    assert reset_label(reset,18000,now)=="Resets today · 17:45"
    assert reset_label(datetime(2026,12,24,0,5).timestamp(),18000,now)=="Resets tomorrow · 00:05"
    assert len(w.switches)==0
    w.theme.click()
    assert not app.property("light")
    db.save_accounts([{"name":str(i),"email":f"{i}@example.invalid"} for i in range(27)])
    w.tick()
    app.processEvents()
    assert len(w.switches)==27 and "27 saved accounts" in w.info.text()
    assert w.scroll.verticalScrollBar().maximum()>0
    w.scroll.ensureWidgetVisible(w.menus[-1])
    with patch.object(QInputDialog,"getText",return_value=("Last",True)):
        select_action("Rename")
    assert db.load_accounts()[-1]["nickname"]=="Last"
    w.search.setText("LAST")
    assert len(w.switches)==1
    w.search.setText("14@example")
    assert len(w.switches)==1
    w.search.clear()
    assert len(w.switches)==27
    w.close()
    assert db.STOP.is_set()
    print("Native UI controls passed")
