# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [
    ('app/templates', 'app/templates'),
    ('app/static', 'app/static'),
]
datas += collect_data_files('tzdata')

hiddenimports = collect_submodules('uvicorn')
hiddenimports += [
    'app',
    'app.main',
    'app.config',
    'app.database',
    'app.routes.auth',
    'app.routes.builds',
    'app.routes.dashboard',
    'app.routes.files',
    'app.routes.notifications',
    'app.routes.resources',
    'app.routes.search',
    'app.routes.setup',
    'app.routes.team',
    'app.routes.workflow',
    'app.routes.settings',
    'jinja2.ext',
    'multipart',
    'python_multipart',
]

a = Analysis(
    ['run_renflow.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['pytest', 'ruff', 'tkinter'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='RenFlow',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon='app/static/img/renflow.ico',
    version='renflow_version_info.txt',
)
