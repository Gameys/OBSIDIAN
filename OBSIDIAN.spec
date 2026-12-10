# PyInstaller spec — build with:  pyinstaller --noconfirm --clean OBSIDIAN.spec
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [("obsidian/assets", "obsidian/assets")]
datas += collect_data_files("certifi")
datas += collect_data_files("tzdata")
datas += collect_data_files("caldav")

hiddenimports = (
    collect_submodules("keyring.backends")
    + collect_submodules("winrt")  # Windows media controls (Music widget)
    + ["win32ctypes.core", "win32ctypes.pywin32.win32cred", "PySide6.QtSvg", "PySide6.QtNetwork",
       "sqlcipher3", "sqlcipher3.dbapi2", "cryptography.hazmat.primitives.asymmetric.ed25519"]
)

excludes = [
    "tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtBluetooth", "PySide6.QtPositioning", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtDesigner", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "pytest", "PIL",
]

a = Analysis(
    ["run_obsidian.pyw"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="OBSIDIAN",
    icon="obsidian/assets/obsidian.ico",
    version="version_info.txt",
    console=False,          # no terminal window
    disable_windowed_traceback=False,
    upx=False,
    runtime_tmpdir=None,
    debug=False,
    strip=False,
)
