"""Check the existing ZIP and a standalone copy on Windows without the dev PATH."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from PyInstaller.archive.readers import CArchiveReader

root = Path(__file__).resolve().parents[1]
version = json.loads((root / 'package.json').read_text(encoding='utf8'))['version']
name = f'BandTogetherStudio-{version}-win64'
release = root / 'release'
single = release / (name + '-Portable.exe')


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run_test(exe, cwd, option='--self-test'):
    env = dict(os.environ)
    windows = os.environ['SystemRoot']
    env['PATH'] = os.pathsep.join([os.path.join(windows, 'System32'), windows])
    for k in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV', 'IMAGEIO_FFMPEG_EXE'):
        env.pop(k, None)
    subprocess.run([str(exe), option], cwd=cwd, env=env, check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, timeout=100)
    print(exe.name, option, 'OK', flush=True)


def main():
    archive = release / (name + '.zip')
    assert checksum(archive) == archive.with_suffix('.sha256').read_text().split()[0]
    pkg = CArchiveReader(str(single))
    index = {key.replace('\\', '/'): key for key in pkg.toc}
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for filename in ('python312.dll', 'VCRUNTIME140.dll', 'VCRUNTIME140_1.dll',
                         'package.json', 'ai/files.json', 'ai/sizes.json', 'ai/worker.py',
                         'ai/models/LICENSE', 'ai/models/sw.yaml', 'ai/models/drums.yaml',
                         'dist/index.html', 'dist/BandTogetherStudio.ico', 'dist/duet.png',
                         'dist/harbour-lights-violin.ogg', 'dist/harbour-lights-sax.ogg'):
            assert pkg.extract(index[filename]) == z.read('BandTogetherStudio/_internal/' + filename)
        assert json.loads(pkg.extract(index['package.json']))['version'] == version
        assert not any(p.endswith('.ckpt') or 'BandTogetherStudio-AI/' in p
                       for p in [*index, *z.namelist()])
        assert pkg.extract(index['使用说明.md']) == z.read('BandTogetherStudio/使用说明.md')
        assert any(f.startswith('imageio_ffmpeg/binaries/ffmpeg-') and f.endswith('.exe') for f in index)
        assert 'licenses/components.txt' in index and 'licenses/GPL-3.0.txt' in index
        with tempfile.TemporaryDirectory(prefix='Studio ZIP ') as temp:
            folder = Path(temp) / 'BandTogetherStudio'
            z.extractall(temp)
            run_test(folder / 'BandTogetherStudio.exe', folder)
    with tempfile.TemporaryDirectory(prefix='Studio 单文件 ') as temp:
        folder = Path(temp)
        exe = Path(shutil.copy2(single, folder))
        assert list(folder.iterdir()) == [exe]
        run_test(exe, folder)
        if (root.parent / 'LocalMods/BandTogether/Music/night-watch-btbass.ogg').is_file():
            run_test(exe, root.parent)
        if (root.parent / 'LocalMods/BandTogether_MyGO/BandPack.xml').is_file():
            run_test(exe, root.parent, '--self-test-mygo')
    single.with_suffix('.sha256').write_text(checksum(single)+'  '+single.name+'\n',encoding='ascii')
    print('Verified', single.name, single.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
