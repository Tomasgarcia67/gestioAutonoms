# -*- mode: python ; coding: utf-8 -*-
import os
from PyInstaller.utils.hooks import collect_submodules

block_cipher = None
base = os.path.abspath('.')

hidden = collect_submodules('googleapiclient') + collect_submodules('google') + [
    'msal', 'waitress', 'bs4', 'apscheduler.schedulers.background',
    'apscheduler.triggers.cron', 'email.mime.application',
]

a = Analysis(
    ['launcher.py'],
    pathex=[base],
    binaries=[],
    datas=[
        ('assets', 'assets'),
        ('src', 'src'),
        ('LICENSE.txt', '.'),
        ('requirements.txt', '.'),
    ],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SmartInvoice',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    icon='assets/smartinvoice.ico' if os.path.exists('assets/smartinvoice.ico') else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    name='SmartInvoice',
)
