# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec：Windows onedir 打包。
# 用法：pyinstaller shipment_pipeline.spec
# 产物在 dist/出货数据一体化处理工具/，config.json 与 exe 同目录（首次启动自动生成）。

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=[],
    datas=[('db/schema.sql', 'db')],
    hiddenimports=[
        'openpyxl', 'xlsxwriter', 'pandas', 'numpy',
        'config.defaults', 'config.schema', 'config.migration',
        'gui.main_window', 'gui.workers', 'gui.style',
        'gui.pages.merge_page', 'gui.pages.stack_page', 'gui.pages.upload_page',
        'gui.pages.database_page', 'gui.pages.settings_page',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='出货数据一体化处理工具',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='出货数据一体化处理工具',
)
