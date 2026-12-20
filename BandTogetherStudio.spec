# -*- mode: python ; coding: utf-8 -*-
import json
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32 import versioninfo as vi

portable = '--portable' in sys.argv[1:]
version = json.loads((Path(SPECPATH) / 'package.json').read_text(encoding='utf8'))['version']
app_name = f'BandTogetherStudio-{version}-win64-Portable' if portable else 'BandTogetherStudio'
version_tuple = tuple(map(int, version.split('.'))) + (0,)
metadata = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=version_tuple, prodvers=version_tuple),
    kids=[
        vi.StringFileInfo([vi.StringTable('040904B0', [
            vi.StringStruct('ProductName', 'Band Together Studio'),
            vi.StringStruct('ProductVersion', version),
            vi.StringStruct('FileDescription', 'Band Together Studio'),
            vi.StringStruct('FileVersion', version),
            vi.StringStruct('OriginalFilename', app_name + '.exe'),
        ])]),
        vi.VarFileInfo([vi.VarStruct('Translation', [1033, 1200])]),
    ],
)
datas = [('dist', 'dist'), ('package.json', '.')]
for asset in Path('ai').rglob('*'):
    if asset.is_file() and (asset.suffix in {'.py','.yaml','.json'} or asset.name=='LICENSE'):
        datas.append((str(asset),str(asset.parent)))
if portable:
    datas += [('release/BandTogetherStudio/licenses', 'licenses'), ('docs/使用说明.md', '.')]
binaries = []
hiddenimports = []
tmp_ret = collect_all('imageio_ffmpeg')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['studio.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries if portable else [],
    a.datas if portable else [],
    exclude_binaries=not portable,
    name=app_name,
    version=metadata,
    icon='public/BandTogetherStudio.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
if not portable:
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=True,
        upx_exclude=[],
        name='BandTogetherStudio',
    )
