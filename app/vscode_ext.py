"""Job Finder's own VS Code extension (`app/vscode/`) packed as a .vsix, in Python - no npm, no vsce.

    uv run app/vscode_ext.py [--version X.Y.Z]   # prints the built path

Built into `.data/vscode/<publisher>.<name>-<version>.vsix`, installed from there (never from
`app/`: an update replaces `app/` whole, Windows locks open files). The vsix also carries the
program under `extension/program/` (`git archive HEAD`: the main.zip file set). CI passes `--version`:
each publish gets its own version, because the Marketplace refuses the same version twice.
"""
import hashlib
import io
import json
import mimetypes
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath
from xml.sax.saxutils import escape

import cfg

SOURCE = cfg.APP / "vscode"
OUT = cfg.DATA / "vscode"
PROGRAM_DIR = "extension/program"
DIGEST_FILE = "extension/program-digest.json"
PROGRAM_MANIFEST = "app/vscode/package.json"
VERSION_LINE = re.compile(r'("version"\s*:\s*")[^"]*(")')
# Literata + its licence (OFL asks the licence travel w/ the fonts): the Today + welcome pages' typeface
SHIPPED = ("package.json", "extension.js", "start.js", "today.js", "jobs.js", "setup.js", "install.js", "say.json", "setup-form.json",
           "media/fonts/literata.woff2", "media/fonts/literata-italic.woff2", "media/fonts/OFL-literata.txt",
           "README.md", "LICENSE.txt", "media/icon.png")

KNOWN_TYPES = {".json": "application/json", ".js": "application/javascript", ".vsixmanifest": "text/xml",
               ".woff2": "font/woff2", ".txt": "text/plain", ".png": "image/png", ".md": "text/markdown"}
QUOTE = {'"': "&quot;"}


def content_types(names: list[str]) -> str:
    """One Default per file extension, one Override per file without an extension."""
    defaults, overrides = {}, {}
    for name in names:
        ext = PurePosixPath(name).suffix
        kind = KNOWN_TYPES.get(ext) or mimetypes.guess_type(name)[0] or "application/octet-stream"
        if ext:
            defaults.setdefault(ext, kind)
        else:
            overrides["/" + name] = "text/plain"
    rows = [f'<Default Extension="{escape(e, QUOTE)}" ContentType="{t}"/>' for e, t in sorted(defaults.items())]
    rows += [f'<Override PartName="{escape(n, QUOTE)}" ContentType="{t}"/>' for n, t in sorted(overrides.items())]
    return ('<?xml version="1.0" encoding="utf-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            + "".join(rows) + "</Types>\n")


def program_files() -> dict[str, bytes]:
    """The program as the main.zip download holds it: `git archive HEAD`, `export-ignore` honoured."""
    if not (cfg.ROOT / ".git").exists():
        raise RuntimeError("the vsix is built from a git checkout (it packs `git archive HEAD`); this folder has no .git")
    out = subprocess.run(["git", "archive", "--format=tar", "HEAD"], cwd=cfg.ROOT, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(out)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def program_digest(files: dict[str, str]) -> str:
    """One short string for a program file set (path -> sha256), as `update.shipped` lists it."""
    return hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def manifest() -> dict:
    return json.loads((SOURCE / "package.json").read_text(encoding="utf-8"))


def extension_id() -> str:
    pkg = manifest()
    return f"{pkg['publisher']}.{pkg['name']}"


def vsix_manifest(pkg: dict) -> str:
    return f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
 <Metadata>
  <Identity Language="en-US" Id="{escape(pkg['name'])}" Version="{escape(pkg['version'])}" Publisher="{escape(pkg['publisher'])}"/>
  <DisplayName>{escape(pkg['displayName'])}</DisplayName>
  <Description xml:space="preserve">{escape(pkg['description'])}</Description>
  <Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{escape(pkg['engines']['vscode'])}"/></Properties>
 </Metadata>
 <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
 <Dependencies/>
 <Assets>
  <Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>
  <Asset Type="Microsoft.VisualStudio.Services.Content.Details" Path="extension/README.md" Addressable="true"/>
  <Asset Type="Microsoft.VisualStudio.Services.Content.License" Path="extension/LICENSE.txt" Addressable="true"/>
  <Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/media/icon.png" Addressable="true"/>
 </Assets>
</PackageManifest>
"""


def stamp_program_manifest(data: bytes, version: str) -> bytes:
    """The program's own app/vscode/package.json with `version`: the folder's copy must equal the extension's."""
    text, count = VERSION_LINE.subn(lambda m: m.group(1) + version + m.group(2), data.decode("utf-8"), count=1)
    if count != 1:
        raise RuntimeError("app/vscode/package.json holds no version line to stamp")
    return text.encode("utf-8")


def build(out_dir: Path | None = None, package: dict | None = None, version: str | None = None) -> Path:
    """Write the vsix; `package` overrides package.json (scratch probe builds only).

    `version` stamps the extension manifest, the program's copy of it and the digest of the program.
    """
    pkg = dict(package or manifest())
    if version:
        pkg["version"] = version
    out_dir = out_dir or OUT
    parts = {"extension.vsixmanifest": vsix_manifest(pkg).encode(),
             "extension/package.json": (json.dumps(pkg, indent=2) + "\n").encode()}
    for name in SHIPPED:
        if name != "package.json":
            parts[f"extension/{name}"] = (SOURCE / name).read_bytes()
    program = program_files()
    if version:
        program[PROGRAM_MANIFEST] = stamp_program_manifest(program[PROGRAM_MANIFEST], version)
    parts.update({f"{PROGRAM_DIR}/{name}": data for name, data in program.items()})
    digest = program_digest({name: hashlib.sha256(data).hexdigest() for name, data in program.items()})
    parts[DIGEST_FILE] = json.dumps({"digest": digest}).encode()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{pkg['publisher']}.{pkg['name']}-{pkg['version']}.vsix"
    tmp = path.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types(list(parts)))
        for name, data in parts.items():
            z.writestr(name, data)
    tmp.replace(path)
    return path


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--version"] and len(args) == 2:
        sys.exit(print(build(version=args[1])))
    if args:
        sys.exit("usage: vscode_ext.py [--version X.Y.Z]")
    sys.exit(print(build()))
