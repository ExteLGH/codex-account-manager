from pathlib import Path

# HTTP and TLS use Python's urllib and ssl. The UI uses Qt Widgets and Fusion.
a = Analysis(['main.py'], excludes=['PySide6.QtNetwork', 'PySide6.QtSvg'], optimize=1)

def needed(entry):
    path = Path(entry[0])
    if path.name.lower() in {'opengl32sw.dll', 'qt6svg.dll', 'qt6network.dll'}:
        return False
    if 'plugins' in path.parts:
        return path.name.lower() in {'qwindows.dll', 'qico.dll'}
    return True

a.binaries = [entry for entry in a.binaries if needed(entry)]
# No QTranslator is installed by the app.
a.datas = [entry for entry in a.datas if 'translations' not in Path(entry[0]).parts]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name='Codex Account Manager', console=False, icon=['manager.ico'], upx=False)
