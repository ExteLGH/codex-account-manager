# Third-party notices for v1.0

The [BSD 3-Clause license](licenses/BSD-3-Clause.txt) covers the original app code. The bundled components retain their own terms.

- **Python 3.12.10** and included libraries. See [Python licenses and acknowledgments](licenses/Python.txt) and [CPython source](https://github.com/python/cpython/tree/v3.12.10).
- **OpenSSL 3.0.16**, copyright The OpenSSL Project Authors. See the [Apache License 2.0](licenses/Apache-2.0.txt) and [source](https://github.com/openssl/openssl/tree/openssl-3.0.16).
- **PyInstaller 6.22.3** bootloader. See [license and distribution exception](licenses/PyInstaller.txt) and [source](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3).
- **Qt 6.12.1, PySide6 Essentials and Shiboken6 6.12.1**, copyright The Qt Company Ltd. and contributors. The unmodified shared libraries are distributed under [LGPL v3](licenses/LGPL-3.0-only.txt), which incorporates [GPL v3](licenses/GPL-3.0-only.txt). The source archives are [Qt Base](https://download.qt.io/official_releases/qt/6.12/6.12.1/submodules/qtbase-everywhere-src-6.12.1.tar.xz) and [Qt for Python](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz).
- **Microsoft Visual C++ runtime** components are subject to Microsoft's runtime redistribution terms. See [Microsoft runtime information](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

## Replacing Qt libraries

The executable unpacks Qt shared libraries at launch. You may modify or replace the LGPL libraries and reverse engineer the combined work to debug those modifications. To run with a compatible modified Qt build, follow the README setup instructions, install your replacement PySide6 and Shiboken wheels in the virtual environment, then run `.\.venv\Scripts\python.exe main.py` or rebuild with `.\build.ps1`. No signing keys are needed to run your own build.
