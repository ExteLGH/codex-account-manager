$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (!(Test-Path $python)) { throw 'Create the virtual environment first. See README.md.' }
    & $python -m PyInstaller --noconfirm manager.spec
    if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }
    Write-Output 'Built dist\Codex Account Manager.exe'
} finally {
    Pop-Location
}
