import base64, json, os, runpy, tempfile, time, unittest, subprocess
from pathlib import Path
from unittest.mock import patch, Mock

class SwitchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.live = home / "auth.json"
        with patch.dict(os.environ, CODEX_HOME=str(home), CGPT_LIMITS_HOME=str(home / "manager")):
            self.g = runpy.run_path(str(Path(__file__).resolve().parents[1] / "accounts.py"))["switch_desktop"].__globals__
        self.switch = self.g["switch_desktop"]
        self.paths = {}
        accounts = []
        for name in ("one","two"):
            path = home / "manager" / "accounts" / name / "auth.json"
            path.parent.mkdir(parents=True)
            self.paths[name] = path
            path.write_bytes(self.auth(name))
            accounts.append(dict(name=name,email=name+"@example.invalid",auth_file=str(path)))
        self.accounts = accounts
        self.g["save_accounts"](accounts)
        self.g["desktop_running"] = lambda: False
        self.g["close_desktop"] = Mock()
        self.g["http_usage"] = lambda access, workspace: {}
        start = patch("os.startfile")
        self.launch = start.start()
        self.addCleanup(start.stop)

    def auth(self, name):
        claims = {"email":name+"@example.invalid","exp":int(time.time())+86400,"session_id":name,
                  "https://api.openai.com/auth":{"chatgpt_account_id":"workspace"+name,"chatgpt_user_id":"user"+name,"chatgpt_plan_type":"plus"}}
        token = "a."+base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().strip("=")+".c"
        return json.dumps(dict(tokens=dict(id_token=token,access_token=token,refresh_token="fake",account_id="workspace"+name),
                              last_refresh=self.g["datetime"].now(self.g["timezone"].utc).isoformat())).encode()

    def test_many_accounts(self):
        for i in range(25):
            self.g["LOGIN"]._save_login(json.loads(self.auth(str(i)))["tokens"], "")
        self.g["LOGIN"]._save_login(json.loads(self.auth("24"))["tokens"], "Last")
        saved = self.g["load_accounts"]()
        self.assertEqual(len(saved), 27)
        self.assertEqual(saved[-1]["nickname"], "Last")
        self.assertEqual(set(self.g["poll_all"](saved)), {a["name"] for a in saved})

    def test_automatic_close(self):
        self.g["desktop_running"] = Mock(side_effect=[True,False,False])
        self.g["close_desktop"].side_effect = lambda: self.assertFalse(self.live.exists())
        self.assertTrue(self.switch("one", True)["ok"])
        self.g["close_desktop"].assert_called_once()
        self.launch.assert_called_once()

    def test_still_running(self):
        self.g["desktop_running"] = lambda: True
        self.assertTrue(self.switch("one", True)["waiting"])
        self.g["close_desktop"].assert_called_once()
        self.assertFalse(self.live.exists())
        self.launch.assert_not_called()

    def test_round_trip(self):
        original = self.auth("original")
        self.live.write_bytes(original)
        self.switch("one")
        self.assertEqual(self.live.with_name("auth.before-limits.json").read_bytes(),original)
        rotated = json.loads(self.live.read_bytes())
        rotated["tokens"]["refresh_token"] = "rotated"
        self.live.write_text(json.dumps(rotated))
        with self.assertRaises(self.g["AuthError"]):
            self.g["resolve_creds"](self.accounts[0],True)
        self.switch("two")
        self.switch("one")
        self.assertEqual(json.loads(self.live.read_bytes()),rotated)
        self.assertEqual(self.live.with_name("auth.before-limits.json").read_bytes(),original)
        self.assertEqual(self.launch.call_count,3)

    def test_blocked(self):
        self.g["desktop_running"] = lambda: True
        self.assertEqual(self.switch("one"),{"waiting":True})
        self.assertFalse(self.live.exists())
        self.g["desktop_running"] = lambda: False
        for bad in (b'{}',b'invalid',b'{"OPENAI_API_KEY":"fake"}'):
            self.live.write_bytes(bad)
            with self.assertRaises(ValueError): self.switch("one")
            self.assertEqual(self.live.read_bytes(),bad)
        self.launch.assert_not_called()

    def test_mismatch_and_launch_failure(self):
        with self.assertRaises(ValueError): self.switch("../../")
        self.paths["one"].write_bytes(self.auth("two"))
        with self.assertRaises(ValueError): self.switch("one")
        self.assertFalse(self.live.exists())
        self.launch.side_effect = OSError()
        with self.assertRaisesRegex(ValueError,"manually"): self.switch("two")
        self.assertEqual(json.loads(self.live.read_bytes())["tokens"]["account_id"],"workspacetwo")

    def test_expired_login(self):
        original = self.auth("original")
        self.live.write_bytes(original)
        def expired(*args):
            raise self.g["AuthError"]("401")
        self.g["http_usage"] = expired
        self.g["desktop_running"] = lambda: True
        with self.assertRaisesRegex(ValueError, "expired"): self.switch("one", True)
        self.g["close_desktop"].assert_not_called()
        self.assertEqual(self.live.read_bytes(),original)
        self.launch.assert_not_called()

if __name__ == "__main__":
    unittest.main()


