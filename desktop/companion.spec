# -*- mode: python ; coding: utf-8 -*-
import sys
from PyInstaller.utils.hooks import collect_data_files
from pathlib import Path
art = Path(SPECPATH) / ('cat.icns' if sys.platform == 'darwin' else 'cat.ico')

root = Path(SPECPATH).parent
import subprocess
helper = 'token-cat-update' + ('.exe' if sys.platform == 'win32' else '')
tool_dir = Path(workpath) / "helper"
tool_dir.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
                "--windowed" if sys.platform == "win32" else "--console",
                "--name", "token-cat-update", "--distpath", str(tool_dir),
                "--specpath", str(tool_dir), "--workpath", str(tool_dir/"build"),
                str(root/"desktop/update_worker.py")], check=True)
binaries = [(str(tool_dir/helper),".")]
if sys.platform == 'darwin':
    import subprocess
    library = Path(workpath) / "login_item.dylib"
    library.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["xcrun", "clang", "-dynamiclib", "-fobjc-arc", "-mmacosx-version-min=14.0",
                    "-framework", "Foundation", "-framework", "ServiceManagement",
                    str(root / "desktop/login_item.m"), "-o", str(library)], check=True)
    binaries.append((str(library), "."))
web = root / 'frontend/dist'
if not (web / 'index.html').is_file():
    raise SystemExit('Run npm ci and npm run build in frontend first')
a = Analysis(['companion.py'], pathex=[str(root)],
             binaries=binaries,
             datas=collect_data_files("tzdata")+[(str(web), 'frontend/dist'), (str(root / 'tracker/prices.json'), 'tracker')],
             hiddenimports=['uvicorn.loops.asyncio', 'uvicorn.protocols.http.h11_impl',
                            'uvicorn.lifespan.on', 'sqlalchemy.dialects.sqlite'],
             excludes=['PySide6.QtQml','PySide6.QtQuick','tkinter','psycopg'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Token Cat', console=False, upx=False,icon=str(art))
bundle = COLLECT(exe, a.binaries, a.datas, name='token-cat', upx=False)
if sys.platform == 'darwin':
    app = BUNDLE(bundle, name='Token Cat.app', bundle_identifier='ltd.nullbytes.nb-gpt',icon=str(art),
                 info_plist={'LSUIElement': True, 'NSHighResolutionCapable': True,
                             'LSMinimumSystemVersion':'14.0', 'CFBundleDisplayName':'Token Cat',
                             'CFBundleShortVersionString': '0.7.0', 'CFBundleVersion':'0.7.0'})
