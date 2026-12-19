# Codex Account Manager

A Windows app for tracking ChatGPT usage and switching accounts in Codex Desktop. Unofficial and independent of OpenAI.

**[Download for Windows x64](https://github.com/ExteLGH/codex-account-manager/releases/latest/download/Codex-Account-Manager.exe)** · [Releases](https://github.com/ExteLGH/codex-account-manager/releases) · [License](LICENSE)

The standalone app includes Python and Qt. Download it from **ExteLGH/codex-account-manager**. The executable is unsigned.

| Dark mode | Light mode |
|---|---|
| [![Dark mode with sample accounts](screenshots/dark.png)](screenshots/dark.png) | [![Light mode with sample accounts](screenshots/light.png)](screenshots/light.png) |

*Both previews use fictional accounts. Click either image to enlarge it.*

Open the app and select **Add account** to sign in through your browser. Existing accounts on this Windows profile appear automatically.

- **5-hour and weekly limits** show remaining usage, countdowns and local reset times.
- **Ctrl+F** finds an email or nickname. Use **•••** to rename, sign in again or remove an account.
- **Open in Codex** restarts Desktop with the selected account. Requires the Windows Store version and file-based ChatGPT sign-in.

**Save your work before switching.** The app force-closes remaining Desktop processes after five seconds and changes the shared Codex CLI login. Local chats and settings stay on the PC.

## Privacy

Usage checks contact OpenAI. Login tokens are stored in plaintext under `%USERPROFILE%\.chatgpt-limits` and `%USERPROFILE%\.codex`. Keep both folders private, including `auth.before-limits.json`. Use separate Windows profiles on shared PCs.

## Verify the download

Run this in PowerShell from your download folder. Compare the result with [SHA256SUMS.txt](SHA256SUMS.txt) at the matching release tag. A match confirms you have the published file. It does not certify that the software is safe.

```powershell
Get-FileHash .\Codex-Account-Manager.exe -Algorithm SHA256
```

## Build from source

Run in PowerShell with Python 3.12. The executable goes into `dist`.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe -m tests.ui
.\build.ps1
```

[main.py](main.py) contains the interface. [accounts.py](accounts.py) handles sign-in, storage, usage and switching. [manager.spec](manager.spec) defines the executable build. The usage endpoint and Codex login format can change.

## Disclaimer

I’m not responsible for harm caused by anyone modifying this app to distribute malware. Download the [official release](https://github.com/ExteLGH/codex-account-manager/releases/latest) and verify its checksum.

[License](LICENSE) · [Third-party notices](THIRD_PARTY.md)
