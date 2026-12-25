"""Package only public website files and the verified, published installer."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
INSTALLER = f"ChemELLM-Codex-{VERSION}-windows-x64.zip"
CHEM2 = "ChemELLM2-0.3.0-windows-x64.zip"
CHEM2_SHA256 = "f3c1b78ed38ca03105acd04086f497d78ba56f046c4b38bc0eead646107c3724"
PUBLIC_FILES = ("index.html", "styles.css", "app.js", "theme.js", "favicon.svg", "robots.txt", "sitemap.xml",
                "showcase.css", "showcase.js", "model-viewer.js", "pfd-viewer.js",
                "showcase/fr2023/index.html", "showcase/fr2023/pfd.html", "showcase/tianzheng/index.html",
                "showcase/assets.json")
DEPLOY_FILES = ("nginx.conf", "publish.sh", "chemellm-site-renew.service", "chemellm-site-renew.timer")


def public_files() -> dict[str, bytes]:
    """An explicit asset manifest prevents accidental publication of project folders."""
    site = ROOT / 'site'
    public = {name: (site / name).read_bytes() for name in PUBLIC_FILES}
    manifest = json.loads(public['showcase/assets.json'])
    if manifest.get('schema_version') != 1:
        raise ValueError('Unsupported showcase manifest')
    for asset in manifest['assets']:
        name = asset['path']
        path = site / name
        if (not name.startswith('showcase/') or '\\' in name or '..' in Path(name).parts
                or path.is_symlink() or not path.resolve().is_relative_to(site.resolve())):
            raise ValueError('Invalid public asset path: ' + name)
        if name in public:
            raise ValueError('Duplicate public asset: ' + name)
        data = path.read_bytes()
        if len(data) != asset['bytes'] or hashlib.sha256(data).hexdigest() != asset['sha256']:
            raise ValueError('Public asset changed; review and prepare again: ' + name)
        public[name] = data
    return public


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installer", type=Path, default=ROOT / "dist" / INSTALLER)
    parser.add_argument("--checksums", type=Path, help="Release SHA256SUMS.txt; defaults to the installer's directory")
    parser.add_argument("--output", type=Path, default=ROOT / "output" / "deployment" / "website.tar.gz")
    parser.add_argument("--chem2", type=Path, default=ROOT / "dist" / CHEM2,
                        help="Verified ChemELLM2 ZIP from its independent GitHub release")
    args = parser.parse_args()
    if args.installer.name != INSTALLER:
        raise SystemExit(f"Expected installer for this website version: {INSTALLER}")
    checksum_path = args.checksums or args.installer.parent / "SHA256SUMS.txt"
    matches = [line.split() for line in checksum_path.read_text(encoding="utf-8").splitlines()
               if len(line.split()) == 2 and line.split()[1] == INSTALLER]
    if len(matches) != 1 or len(matches[0][0]) != 64:
        raise SystemExit("Release checksums must identify exactly one matching installer")
    installer_sha256 = matches[0][0].lower()
    installer = args.installer.read_bytes()
    if hashlib.sha256(installer).hexdigest() != installer_sha256:
        raise SystemExit("Installer does not match Release SHA256SUMS.txt")
    public = public_files()
    if INSTALLER.encode() not in public["index.html"] or f"v{VERSION}".encode() not in public["index.html"]:
        raise SystemExit("Website version and installer links must match the package")
    public[f"downloads/{INSTALLER}"] = installer
    public["downloads/SHA256SUMS.txt"] = f"{installer_sha256}  {INSTALLER}\n".encode()
    chem2 = args.chem2.read_bytes()
    if args.chem2.name != CHEM2 or hashlib.sha256(chem2).hexdigest() != CHEM2_SHA256:
        raise SystemExit("ChemELLM2 installer differs from the published release")
    if f"/downloads/{CHEM2}".encode() not in public["index.html"]:
        raise SystemExit("Missing ChemELLM2 download link")
    public[f"downloads/{CHEM2}"] = chem2
    public["downloads/ChemELLM2-SHA256SUMS.txt"] = f"{CHEM2_SHA256}  {CHEM2}\n".encode()
    hashes = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(public.items()))
    files = {f"public/{name}": data for name, data in public.items()}
    files["SHA256SUMS"] = hashes.encode()
    for name in DEPLOY_FILES:
        files[name] = (ROOT / "deploy" / "website" / name).read_bytes().replace(b"\r\n", b"\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    built_at = int(time.time())
    with tarfile.open(args.output, "w:gz") as archive:
        for name, data in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o644
            # Nginx uses mtime and size for validators; each build needs fresh mtimes.
            info.mtime = built_at
            archive.addfile(info, io.BytesIO(data))
    print(f"Built {args.output} ({args.output.stat().st_size} bytes)")
    print(f"Installer SHA256: {installer_sha256}")
    print(f"Archive SHA256: {hashlib.sha256(args.output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
