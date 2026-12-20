from pathlib import Path
import importlib.metadata as metadata
import json,shutil,zipfile,hashlib

root=Path(__file__).resolve().parents[1]
release=root/"release"
folder=release/"BandTogetherStudio"
version=json.loads((root/"package.json").read_text(encoding="utf8"))["version"]
if (folder/"BandTogetherStudio-AI").exists():
    raise RuntimeError("AI runtime must not be included in a release archive")
notices=folder/"licenses"
notices.mkdir(exist_ok=True)
shutil.copy2(root/"docs/使用说明.md",folder/"使用说明.md")
shutil.copy2(root/"docs/GPL-3.0.txt",notices/"GPL-3.0.txt")
with (notices/"components.txt").open('w',encoding='utf8') as f:
    f.write(f"Band Together Studio {version} | Windows x64\nFFmpeg 9.0.2 essentials build from www.gyan.dev via imageio-ffmpeg 0.8.2. GPL v3 or later.\nhttps://ffmpeg.org/download.html\nhttps://www.gyan.dev/ffmpeg/builds/\n\n")
    for package in metadata.distributions():
        name=package.metadata['Name']
        if name.lower() in {'playwright','greenlet','pyee','pip'}:continue
        f.write(f"\n{name} {package.version}\n")
        for file in package.files or []:
            if ".dist-info" in str(file) and file.name.lower().startswith(("license","copying","notice")):
                f.write(Path(file.locate()).read_text(encoding="utf8",errors="replace")+"\n")
    for name,pkg in json.loads((root/"package-lock.json").read_text(encoding="utf8"))["packages"].items():
        if not name or pkg.get("dev"):continue
        f.write(f"\n{name} {pkg.get('version')} {pkg.get('license','')}\n")
        for file in (root/name).glob("LICENSE*"):
            if file.is_file():f.write(file.read_text(encoding='utf8',errors='replace')+"\n")
    base=Path(__import__('sys').base_prefix)
    if (base/"LICENSE.txt").exists():f.write((base/"LICENSE.txt").read_text(encoding="utf8",errors="replace"))
archive=release/f"BandTogetherStudio-{version}-win64.zip"
with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=5) as z:
    for p in folder.rglob("*"):
        if p.is_file():z.write(p,p.relative_to(release))
with zipfile.ZipFile(archive) as z:
    assert not z.testzip()
    assert "BandTogetherStudio/BandTogetherStudio.exe" in z.namelist()
    assert "BandTogetherStudio/_internal/dist/index.html" in z.namelist()
    for dll in ("python312.dll","VCRUNTIME140.dll","VCRUNTIME140_1.dll"):
        assert z.getinfo("BandTogetherStudio/_internal/"+dll).file_size>0
    for suffix in ("ico","png"):
        name=f"BandTogetherStudio.{suffix}"
        assert z.read("BandTogetherStudio/_internal/dist/"+name)==(root/"public"/name).read_bytes()
    assert any(p.endswith(".exe") and "ffmpeg-" in p for p in z.namelist())
    print(len(z.namelist()),"files",archive.stat().st_size,"bytes")
digest=hashlib.file_digest(archive.open("rb"),"sha256").hexdigest()
archive.with_suffix(".sha256").write_text(digest+"  "+archive.name+"\n",encoding="ascii")
print(digest)
