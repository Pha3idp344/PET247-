"""Builds the download: Pet247-complete.zip with the laptop app, website, guides and tools. Leaves out everything personal."""
import zipfile
from pathlib import Path

base = Path(__file__).resolve().parent.parent.parent
out = base / "Pet247-complete.zip"
SKIP = {".venv", ".git", "__pycache__", "node_modules", "dist", ".vercel", ".temp", "source_csv", "backups"}


def private(r):
    return (SKIP & set(r.parts) or ".db" in r.name or r.name.startswith((".env", "server_", "cloud_key")) or r.suffix in (".zip", ".pem", ".log"))


files = [f for part in ("Pet247Control", "Pet247Online", "docs") for f in (base / part).rglob("*")]
files += [*base.glob("*.bat"), base / "START HERE.txt", base / "README.md", base / "THIRD_PARTY_NOTICES.md"]
n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(files):
        r = f.relative_to(base)
        if f.is_file() and not private(r):
            z.write(f, "Pet247/" + r.as_posix())
            n += 1
assert zipfile.ZipFile(out).testzip() is None
print(n, "files,", round(out.stat().st_size / 1e6, 1), "MB,", out)
