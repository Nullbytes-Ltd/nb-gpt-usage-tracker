# -*- mode: python ; coding: utf-8 -*-
import sys

a = Analysis(['companion.py'], excludes=['PySide6.QtQml','PySide6.QtQuick','tkinter'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='nb-gpt', console=False, upx=False)
bundle = COLLECT(exe, a.binaries, a.datas, name='nb-gpt', upx=False)
if sys.platform == 'darwin':
    app = BUNDLE(bundle, name='nb-gpt.app', bundle_identifier='ltd.nullbytes.nb-gpt',
                 info_plist={'LSUIElement': True, 'CFBundleShortVersionString': '0.1.1'})
