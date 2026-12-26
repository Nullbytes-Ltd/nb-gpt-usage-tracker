# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path
art = Path(SPECPATH) / ('cat.icns' if sys.platform == 'darwin' else 'cat.ico')

root = Path(SPECPATH).parent
web = root / 'frontend/dist'
if not (web / 'index.html').is_file():
    raise SystemExit('Run npm ci and npm run build in frontend first')
a = Analysis(['companion.py'], pathex=[str(root)],
             datas=[(str(web), 'frontend/dist'), (str(root / 'tracker/prices.json'), 'tracker')],
             hiddenimports=['uvicorn.loops.asyncio', 'uvicorn.protocols.http.h11_impl',
                            'uvicorn.lifespan.on', 'sqlalchemy.dialects.sqlite'],
             excludes=['PySide6.QtQml','PySide6.QtQuick','tkinter','psycopg'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='nb-gpt', console=False, upx=False,icon=str(art))
bundle = COLLECT(exe, a.binaries, a.datas, name='nb-gpt', upx=False)
if sys.platform == 'darwin':
    app = BUNDLE(bundle, name='nb-gpt.app', bundle_identifier='ltd.nullbytes.nb-gpt',icon=str(art),
                 info_plist={'LSUIElement': True, 'NSHighResolutionCapable': True,
                             'LSMinimumSystemVersion':'14.0', 'CFBundleDisplayName':'Token Cat',
                             'CFBundleShortVersionString': '0.2.1', 'CFBundleVersion':'0.2.1'})
