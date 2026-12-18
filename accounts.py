import base64
import csv
import hashlib
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

USAGE_URL = os.environ.get("CGPT_USAGE_URL", "https://chatgpt.com/backend-api/wham/usage")
TOKEN_URL = os.environ.get("CGPT_TOKEN_URL", "https://auth.openai.com/oauth/token")
AUTH_URL = os.environ.get("CGPT_AUTH_URL", "https://auth.openai.com/oauth/authorize")
SCOPE = "openid profile email offline_access"
CALLBACK_PORTS = (1455, 1457)
CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"  # public Codex CLI OAuth client id
CONFIG_DIR = Path(os.environ.get("CGPT_LIMITS_HOME", Path.home() / ".chatgpt-limits"))
CONFIG_FILE = CONFIG_DIR / "accounts.json"
UA = "codex_cli_rs/0.1.0 (chatgpt-limits)"

def load_accounts():
    if not CONFIG_FILE.exists():
        return []
    try:
        return json.loads(CONFIG_FILE.read_text("utf-8"))
    except Exception as e:
        raise ValueError(f"Could not read {CONFIG_FILE}: {e}") from e


def save_accounts(accts):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    atomic_write(CONFIG_FILE, json.dumps(accts, indent=2))


def atomic_write(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, "utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


# ---------- tokens ----------
def jwt_claims(token):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except Exception:
        return {}


def account_id_from(tokens, access):
    aid = tokens.get("account_id")
    if aid:
        return aid
    claims = jwt_claims(access or "")
    return (claims.get("https://api.openai.com/auth") or {}).get("chatgpt_account_id")


class AuthError(Exception):
    pass


_file_locks = {}
_locks_guard = threading.Lock()


def _lock_for(path):
    with _locks_guard:
        return _file_locks.setdefault(str(path), threading.RLock())


def refresh_tokens(auth_path):
    """Refresh using the refresh_token in auth.json and write the result back."""
    with _lock_for(auth_path):
        data = json.loads(Path(auth_path).read_text("utf-8"))
        tokens = data.get("tokens") or {}
        rt = tokens.get("refresh_token")
        if not rt:
            raise AuthError("no refresh_token in auth file - run login again")
        body = urllib.parse.urlencode({
            "grant_type": "refresh_token",
            "refresh_token": rt,
            "client_id": CLIENT_ID,
        }).encode()
        req = urllib.request.Request(TOKEN_URL, data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": UA,
        })
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                resp = json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            raise AuthError(f"token refresh failed (HTTP {e.code}): {detail}")
        for k in ("access_token", "id_token", "refresh_token"):
            if resp.get(k):
                tokens[k] = resp[k]
        data["tokens"] = tokens
        data["last_refresh"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        atomic_write(auth_path, json.dumps(data, indent=2))
        return tokens


def resolve_creds(acc, force_refresh=False):
    """Return (access_token, account_id). Re-reads the file each poll so tokens
    refreshed by Codex itself are picked up."""
    if acc.get("token"):
        return acc["token"], acc.get("account_id")
    path = acc.get("auth_file")
    if not path or not Path(path).exists():
        raise AuthError(f"auth file missing: {path}")
    with _lock_for(path):
        data = json.loads(Path(path).read_text("utf-8"))
        if os.name == "nt" and CODEX_AUTH.exists() and USAGE_URL == "https://chatgpt.com/backend-api/wham/usage":
            try:
                live = json.loads(CODEX_AUTH.read_bytes())
            except (OSError, ValueError):
                live = {}
            if same_login(data, live):
                # Only Codex may rotate a refresh token while it owns the login.
                if force_refresh:
                    raise AuthError("Open Codex to refresh this login, or sign in again.")
                tokens = live["tokens"]
                return tokens["access_token"], tokens["account_id"]
        return saved_credentials(path, data, force_refresh)


def saved_credentials(path, data, force_refresh):
    tokens = data.get("tokens") or {}
    access = tokens.get("access_token")
    if not access:
        raise AuthError("auth file has no access_token (API-key login?) - sign in with ChatGPT")
    exp = jwt_claims(access).get("exp", 0)
    if force_refresh or (exp and exp - time.time() < 300):
        tokens = refresh_tokens(path)
        access = tokens["access_token"]
    return access, account_id_from(tokens, access)


# ---------- fetching ----------
def http_usage(token, account_id):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "originator": "codex_cli_rs",
        "User-Agent": UA,
    }
    if account_id:
        headers["chatgpt-account-id"] = account_id
    req = urllib.request.Request(USAGE_URL, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raw = e.read()
        if e.code == 401:
            raise AuthError("401 unauthorized (token expired/revoked)")
        if e.code == 403 and b"<html" in raw[:500].lower():
            raise RuntimeError("blocked by Cloudflare challenge (403) - try again later")
        if e.code == 429:
            raise RuntimeError("rate limited (429) - slow down the interval")
        raise RuntimeError(f"HTTP {e.code}")
    if "json" not in ctype and raw.lstrip()[:1] != b"{":
        raise RuntimeError("non-JSON response (Cloudflare/maintenance page?)")
    return json.loads(raw)


def label_for(seconds):
    if not seconds:
        return "Window"
    if seconds == 18000:
        return "5h"
    if seconds == 604800:
        return "Weekly"
    if seconds % 86400 == 0:
        return f"{seconds // 86400}d"
    if seconds % 3600 == 0:
        return f"{seconds // 3600}h"
    return f"{seconds // 60}m"


def parse_windows(rl, now, prefix=""):
    out = []
    if not isinstance(rl, dict):
        return out
    for key in ("primary_window", "secondary_window"):
        w = rl.get(key)
        if not isinstance(w, dict) or w.get("used_percent") is None:
            continue
        secs = w.get("limit_window_seconds")
        reset_at = w.get("reset_at")
        if not reset_at and w.get("reset_after_seconds") is not None:
            reset_at = now + w["reset_after_seconds"]
        out.append({
            "label": prefix + label_for(secs),
            "seconds": secs or 0,
            "used": float(w["used_percent"]),
            "reset_at": reset_at,
        })
    return out


def parse_usage(payload, now):
    windows = parse_windows(payload.get("rate_limit"), now)
    windows.sort(key=lambda w: w["seconds"] or 10 ** 9)
    extra = []
    for item in payload.get("additional_rate_limits") or []:
        name = item.get("limit_name") or item.get("metered_feature") or "extra"
        extra += parse_windows(item.get("rate_limit"), now, prefix=f"{name} ")
    rl = payload.get("rate_limit") or {}
    credits = payload.get("credits") or {}
    return {
        "plan": payload.get("plan_type") or "?",
        "windows": windows,
        "extra": extra,
        "limit_reached": bool(rl.get("limit_reached")),
        "allowed": rl.get("allowed", True),
        "credits": credits.get("balance"),
        "reset_credits": (payload.get("rate_limit_reset_credits") or {}).get("available_count"),
    }


def check(acc):
    res = {"name": acc["name"], "ok": False, "error": None, "fetched_at": time.time()}
    try:
        try:
            token, aid = resolve_creds(acc)
            payload = http_usage(token, aid)
        except AuthError:
            if acc.get("token"):
                raise
            token, aid = resolve_creds(acc, force_refresh=True)
            payload = http_usage(token, aid)
        res.update(parse_usage(payload, time.time()))
        res["ok"] = True
    except AuthError as e:
        res["error"] = f"auth: {e}"
    except Exception as e:
        res["error"] = str(e) or e.__class__.__name__
    return res


# ---------- rendering ----------
def fmt_delta(sec):
    sec = max(0, int(sec))
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    if d:
        return f"{d}d {h}h {m:02d}m"
    if h:
        return f"{h}h {m:02d}m {s:02d}s"
    return f"{m}m {s:02d}s"


def poll_all(accounts):
    # Bound concurrent requests while allowing the window to close during a poll.
    results = {}
    pending = iter(accounts)
    lock = threading.Lock()
    def poll():
        while not STOP.is_set():
            with lock:
                account = next(pending, None)
            if account is None:
                return
            results[account["name"]] = check(account)
    workers = [threading.Thread(target=poll, daemon=True) for _ in range(min(8,len(accounts)))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    return results


# ---------- commands ----------
def pkce_pair():
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def open_in_browser(url, private=False):
    """Open the sign-in page. With private=True try an incognito window so an
    already-signed-in OpenAI/Google session doesn't hijack the login."""
    if private:
        try:
            if sys.platform == "darwin":
                for app, flag in (("Google Chrome", "--incognito"), ("Microsoft Edge", "--inprivate"),
                                  ("Brave Browser", "--incognito"), ("Firefox", "--private-window")):
                    if subprocess.call(["open", "-Ra", app], stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL) == 0:
                        subprocess.Popen(["open", "-na", app, "--args", flag, url])
                        return True
            elif sys.platform.startswith("win"):
                for exe, flag in (("chrome", "--incognito"), ("msedge", "--inprivate"),
                                  ("firefox", "--private-window")):
                    if subprocess.call(f'start "" {exe} {flag} "{url}"', shell=True,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) == 0:
                        return True
            else:
                for exe, flag in (("google-chrome", "--incognito"), ("chromium", "--incognito"),
                                  ("chromium-browser", "--incognito"), ("brave-browser", "--incognito"),
                                  ("microsoft-edge", "--inprivate"), ("firefox", "--private-window")):
                    if shutil.which(exe):
                        subprocess.Popen([exe, flag, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                        return True
        except Exception:
            pass
    try:
        return webbrowser.open(url)
    except Exception:
        return False


class _CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path != "/auth/callback":
            self.send_response(404)
            self.end_headers()
            return
        self.server.result = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        ok = "code" in self.server.result
        body = ("<html><body style='font-family:sans-serif;text-align:center;margin-top:15vh'>"
                f"<h2>{'Signed in - you can close this tab.' if ok else 'Login failed.'}</h2>"
                "<p>Return to Codex Account Manager.</p></body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass




def email_from(tokens):
    for key in ("id_token", "access_token"):
        cl = jwt_claims((tokens or {}).get(key) or "")
        e = cl.get("email") or (cl.get("https://api.openai.com/profile") or {}).get("email")
        if e:
            return e
    return None


def email_for_account(acc):
    if acc.get("email"):
        return acc["email"]
    try:
        data = json.loads(Path(acc["auth_file"]).read_text("utf-8"))
        return email_from(data.get("tokens"))
    except Exception:
        return None


def account_info(acc):
    return {"id": acc["name"], "email": email_for_account(acc), "nickname": acc.get("nickname") or ""}


class PollState:
    def __init__(self):
        self.lock = threading.Lock()
        self.results = {}
        self.next_poll = 0.0
        self.polling = False
        self.wake = threading.Event()
        self.interval = 60


STATE = PollState()


STOP = threading.Event()


def poller_loop():
    while not STOP.is_set():
        try:
            STATE.polling = True
            accts = load_accounts()
            fresh = poll_all(accts)
            with STATE.lock:
                for aid, r in fresh.items():
                    old = STATE.results.get(aid)
                    good = old if (old and old["ok"]) else (old or {}).get("last_good")
                    if not r["ok"]:
                        r["last_good"] = good
                    STATE.results[aid] = r
                for aid in list(STATE.results):
                    if aid not in fresh:
                        del STATE.results[aid]
        except Exception:
            pass
        finally:
            STATE.polling = False
            STATE.next_poll = time.time() + STATE.interval
        STATE.wake.wait(timeout=STATE.interval)
        STATE.wake.clear()


def limits_payload():
    out = []
    with STATE.lock:
        for acc in load_accounts():
            item = account_info(acc)
            r = STATE.results.get(acc["name"])
            if not r:
                item["loading"] = True
            else:
                src = r if r["ok"] else (r.get("last_good") or {})
                item.update(
                    ok=r["ok"], error=r["error"], plan=src.get("plan"),
                    windows=src.get("windows", []), extra=src.get("extra", []),
                    limit_reached=bool(src.get("limit_reached")), credits=src.get("credits"),
                    reset_credits=src.get("reset_credits"), fetched_at=r["fetched_at"],
                    stale=(not r["ok"]) and bool(r.get("last_good")),
                )
            out.append(item)
    return {"server_time": time.time(), "next_poll": STATE.next_poll, "polling": STATE.polling,
            "interval": STATE.interval, "accounts": out}


class LoginManager:
    """Runs the browser OAuth login in a background thread."""

    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"state": "idle"}
        self.cancel = False
        self.thread = None

    def get(self):
        with self.lock:
            return dict(self.state)

    def _set(self, **kw):
        with self.lock:
            self.state = kw

    def start(self, nickname, private):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise ValueError("A login is already in progress.")
        self.cancel = False
        self._set(state="waiting", message="Starting...")
        self.thread = threading.Thread(target=self._guarded_login, args=(nickname.strip()[:40], private), daemon=True)
        self.thread.start()

    def _guarded_login(self, nickname, private):
        try:
            self._run(nickname, private)
        except Exception:
            self._set(state="error", message="Sign-in failed. Check your connection and try again.")

    def abort(self):
        self.cancel = True

    def _run(self, nickname, private):
        server = None
        port = None
        for p in CALLBACK_PORTS:
            try:
                server = http.server.HTTPServer(("127.0.0.1", p), _CallbackHandler)
                port = p
                break
            except OSError:
                continue
        if server is None:
            self._set(state="error", message=f"Ports {CALLBACK_PORTS[0]}/{CALLBACK_PORTS[1]} are busy "
                      "(is `codex login` or another login window open?). Close it and try again.")
            return
        server.result = None
        server.timeout = 0.5
        redirect = f"http://localhost:{port}/auth/callback"
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(32)
        params = {
            "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": redirect,
            "scope": SCOPE, "code_challenge": challenge, "code_challenge_method": "S256",
            "id_token_add_organizations": "true", "codex_cli_simplified_flow": "true",
            "state": state, "originator": "codex_cli_rs",
        }
        url = AUTH_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)
        self._set(state="waiting", url=url, message="Waiting for you to sign in in the browser window...")
        open_in_browser(url, private)
        deadline = time.time() + 300
        try:
            while server.result is None and time.time() < deadline and not self.cancel:
                server.handle_request()
        finally:
            server.server_close()
        if self.cancel:
            self._set(state="idle")
            return
        res = server.result
        if not res:
            self._set(state="error", message="Timed out waiting for the sign-in (5 minutes).")
            return
        if res.get("state") != state:
            self._set(state="error", message="Security check failed (state mismatch). Try again.")
            return
        if "code" not in res:
            self._set(state="error", message="Login failed: " + str(res.get("error_description") or res.get("error")))
            return
        body = urllib.parse.urlencode({
            "grant_type": "authorization_code", "code": res["code"], "redirect_uri": redirect,
            "client_id": CLIENT_ID, "code_verifier": verifier,
        }).encode()
        req = urllib.request.Request(TOKEN_URL, data=body, headers={
            "Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                tok = json.loads(r.read())
        except urllib.error.HTTPError as e:
            self._set(state="error", message=f"Token exchange failed (HTTP {e.code}): "
                      f"{e.read().decode('utf-8', 'replace')[:200]}")
            return
        except Exception as e:
            self._set(state="error", message=f"Token exchange failed: {e}")
            return
        if not tok.get("access_token"):
            self._set(state="error", message="OpenAI returned no access token.")
            return
        tokens = {k: tok[k] for k in ("id_token", "access_token", "refresh_token") if tok.get(k)}
        tokens["account_id"] = account_id_from({}, tok["access_token"]) or account_id_from({}, tok.get("id_token", ""))
        self._save_login(tokens,nickname)

    def _save_login(self,tokens,nickname):
        email = email_from(tokens)
        accts = load_accounts()
        existing = next((a for a in accts if email and email_for_account(a) == email), None)
        aid = existing["name"] if existing else "acct-" + secrets.token_hex(4)
        home = CONFIG_DIR / "accounts" / aid
        home.mkdir(parents=True, exist_ok=True)
        path = home / "auth.json"
        atomic_write(path, json.dumps({
            "OPENAI_API_KEY": None, "tokens": tokens,
            "last_refresh": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }, indent=2))
        if existing:
            entry = existing
            entry.pop("token", None)
        else:
            entry = {"name": aid}
            accts.append(entry)
        entry["auth_file"] = str(path.resolve())
        if email:
            entry["email"] = email
        if nickname:
            entry["nickname"] = nickname
        save_accounts(accts)
        STATE.wake.set()
        if not email and not entry.get("nickname"):
            self._set(state="needs_name", account=aid,
                      message="Signed in, but the email couldn't be read. Give this account a name:")
        else:
            self._set(state="done", account=aid, email=email or "",
                      message=("Signed in as " + email) if email else f"Signed in as '{entry['nickname']}'")


LOGIN = LoginManager()

CODEX_AUTH = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "auth.json"
SWITCH_LOCK = threading.Lock()


def login_key(data):
    if not isinstance(data, dict):
        return None
    tokens = data.get("tokens") or {}
    access = jwt_claims(tokens.get("access_token") or "")
    sid = access.get("session_id") or jwt_claims(tokens.get("id_token") or "").get("sid")
    email = email_from(tokens)
    workspace = tokens.get("account_id")
    if sid and email and workspace:
        return sid, email.casefold(), workspace


def same_login(a, b):
    key = login_key(a)
    return bool(key and key == login_key(b))


def close_desktop():
    # Match the installed package, never terminate by executable name alone.
    script = r"""
$ErrorActionPreference = 'Stop'
$package = Get-AppxPackage -Name OpenAI.Codex
if ($package.PackageFamilyName -ne 'OpenAI.Codex_2p2nqsd0c76g0') { exit 2 }
$app = Join-Path $package.InstallLocation 'app'
$paths = @("$app\ChatGPT.exe", "$app\Codex.exe")
$desktop = @(Get-Process -Name ChatGPT,Codex -ErrorAction SilentlyContinue |
    Where-Object { $_.SessionId -eq (Get-Process -Id $PID).SessionId -and $_.Path -in $paths })
if (!$desktop.Count) { exit 0 }
$children = Get-CimInstance Win32_Process -Filter "Name='codex.exe'" |
    Where-Object { $_.ParentProcessId -in $desktop.Id } |
    ForEach-Object { Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue } |
    Where-Object { $_.Path -eq "$app\resources\codex.exe" }
$targets = $desktop + @($children)
foreach ($p in $desktop) {
    if (!$p.HasExited -and $p.MainWindowHandle) { [void]$p.CloseMainWindow() }
}
$deadline = [DateTime]::UtcNow.AddSeconds(5)
foreach ($p in $targets) {
    if (!$p -or $p.HasExited) { continue }
    $remaining = [Math]::Max(0, [int]($deadline - [DateTime]::UtcNow).TotalMilliseconds)
    if (!$p.WaitForExit($remaining) -and !$p.HasExited) { $p.Kill() }
}
foreach ($p in $targets) {
    if ($p -and !$p.WaitForExit(2000)) { exit 3 }
}
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                       creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, timeout=25, check=True)
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Windows could not close Codex Desktop. Login unchanged.")


def desktop_running():
    result = subprocess.run(
        [str(Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"), "/fo", "csv", "/nh"],
        capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    rows = list(csv.reader(result.stdout.decode("mbcs", "replace").splitlines()))
    if not any(len(row) >= 5 for row in rows):
        raise ValueError("Windows could not check running apps.")
    return any(row and row[0].lower() in ("chatgpt.exe", "codex.exe") for row in rows)


def replace_desktop_login(raw, previous):
    import ctypes
    import msvcrt
    with (CODEX_AUTH.parent / "auth.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        if (CODEX_AUTH.read_bytes() if CODEX_AUTH.exists() else None) != previous:
            raise ValueError("Codex changed its login. Try again.")
        if CODEX_AUTH.is_symlink() or (previous and CODEX_AUTH.stat().st_nlink != 1):
            raise ValueError("Cannot replace a linked Codex login.")
        with tempfile.NamedTemporaryFile(dir=CODEX_AUTH.parent, delete=False) as tmp:
            tmp.write(raw)
        try:
            if previous is None:
                os.rename(tmp.name, CODEX_AUTH)
            else:
                # Preserve the destination ACL and retain the original login on first switch.
                backup = CODEX_AUTH.with_name("auth.before-limits.json")
                if not ctypes.windll.kernel32.ReplaceFileW(
                        str(CODEX_AUTH), tmp.name, None if backup.exists() else str(backup), 0, None, None):
                    raise ctypes.WinError()
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def switch_desktop(aid, close_first=False):
    if os.name != "nt":
        raise ValueError("This button requires Codex Desktop on Windows.")
    if not SWITCH_LOCK.acquire(False):
        raise ValueError("Another switch is in progress.")
    try:
        if LOGIN.thread and LOGIN.thread.is_alive():
            raise ValueError("Finish adding the account first.")
        accounts = load_accounts()
        acc = next((a for a in accounts if a["name"] == aid), None)
        if not acc or not acc.get("auth_file") or acc.get("token"):
            raise ValueError("Sign in to this account again in Accounts & Login.")
        if USAGE_URL != "https://chatgpt.com/backend-api/wham/usage" or TOKEN_URL != "https://auth.openai.com/oauth/token":
            raise ValueError("Switching requires the default OpenAI endpoints.")
        settings = {}
        config = CODEX_AUTH.parent / "config.toml"
        if config.exists():
            if sys.version_info < (3, 11):
                raise ValueError("Reading Codex settings requires Python 3.11 or newer.")
            import tomllib
            try:
                settings = tomllib.loads(config.read_text("utf-8-sig"))
            except ValueError:
                raise ValueError("Cannot read Codex settings. Check config.toml.")
            if settings.get("cli_auth_credentials_store", "file") != "file":
                raise ValueError("Only file-based Codex logins are supported.")
            if settings.get("forced_login_method") == "api":
                raise ValueError("Codex requires an API key.")
        previous = CODEX_AUTH.read_bytes() if CODEX_AUTH.exists() else None
        live = json.loads(previous) if previous is not None else {}
        if previous is not None and (live.get("auth_mode") not in (None, "chatgpt")
                or live.get("OPENAI_API_KEY") or not login_key(live)
                or live.keys() - {"auth_mode", "OPENAI_API_KEY", "tokens", "last_refresh"}):
            raise ValueError("Unrecognized Codex login. Left it unchanged.")
        path = Path(acc["auth_file"])
        if path.resolve() != CONFIG_DIR.resolve() / "accounts" / aid / "auth.json":
            raise ValueError("Use a login added through Accounts & Login.")
        with _lock_for(path):
            target = json.loads(path.read_bytes())
            key = login_key(target)
            if not key or key[1] != (acc.get("email") or "").casefold():
                raise ValueError("Cannot verify this account. Sign in again in Accounts & Login.")
            if settings.get("forced_chatgpt_workspace_id", key[2]) != key[2]:
                raise ValueError("This workspace does not match your Codex settings.")
            tokens = target["tokens"]
            if not all(tokens.get(k) for k in ("access_token", "id_token", "refresh_token")):
                raise ValueError("Incomplete login. Sign in again in Accounts & Login.")
            if not same_login(target, live):
                access, workspace = saved_credentials(path, target, False)
                try:
                    http_usage(access, workspace)
                except AuthError:
                    raise ValueError("Login expired. Sign in again in Accounts & Login.")
                except (OSError, RuntimeError, ValueError):
                    raise ValueError("Could not verify the login with OpenAI. Try again later.")
                target = json.loads(path.read_bytes())
                if login_key(target) != key:
                    raise ValueError("Login changed during refresh. Try again.")
            if close_first and desktop_running():
                close_desktop()
            if desktop_running():
                return {"waiting": True}
            if not same_login(target, live):
                if (CODEX_AUTH.read_bytes() if CODEX_AUTH.exists() else None) != previous:
                    raise ValueError("Codex refreshed its login while closing. Please retry.")
                # Save rotated credentials only to the exact outgoing OAuth session.
                for other in accounts:
                    old = other.get("auth_file")
                    if not old or other == acc or not Path(old).is_file():
                        continue
                    if Path(old).resolve() != CONFIG_DIR.resolve() / "accounts" / other["name"] / "auth.json":
                        continue
                    with _lock_for(old):
                        if same_login(json.loads(Path(old).read_bytes()), live):
                            atomic_write(old, previous.decode("utf-8"))
                if desktop_running():
                    return {"waiting": True}
                raw = json.dumps(dict(auth_mode="chatgpt", OPENAI_API_KEY=None,
                                      tokens=target["tokens"], last_refresh=target["last_refresh"])).encode()
                replace_desktop_login(raw, previous)
        STATE.wake.set()
        try:
            os.startfile(r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App")
        except OSError:
            raise ValueError("Login selected. Open Codex manually from Start.")
        return {"ok": True}
    except (OSError, subprocess.SubprocessError, AuthError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
        raise ValueError("Could not switch. Check the saved login and fully quit Codex before retrying.")
    finally:
        SWITCH_LOCK.release()


def api_remove(aid):
    accts = load_accounts()
    acc = next((a for a in accts if a["name"] == aid), None)
    if not acc:
        raise ValueError("No such account.")
    save_accounts([a for a in accts if a["name"] != aid])
    # delete the saved login only if this app created it
    home = (CONFIG_DIR / "accounts" / aid)
    try:
        if acc.get("auth_file") and Path(acc["auth_file"]).resolve().parent == home.resolve():
            shutil.rmtree(home, ignore_errors=True)
    except Exception:
        pass
    STATE.wake.set()


def api_rename(aid, name):
    accts = load_accounts()
    acc = next((a for a in accts if a["name"] == aid), None)
    if not acc:
        raise ValueError("No such account.")
    acc["nickname"] = name.strip()[:40]
    save_accounts(accts)
    st = LOGIN.get()
    if st.get("state") == "needs_name" and st.get("account") == aid:
        LOGIN._set(state="done", account=aid, message=f"Saved as '{acc['nickname']}'")


