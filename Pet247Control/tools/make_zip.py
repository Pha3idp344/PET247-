"""Builds the download: ../Pet247-complete.zip. Leaves out everything personal (database, backups, server key)."""
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
out = root.parent / "Pet247-complete.zip"


def private(r):
    return (r.parts[0] in (".venv", ".git") or "__pycache__" in r.parts or ".db" in r.name or r.parts[:2] == ("data", "backups")
            or (r.parts[0] == "data" and r.name.startswith(("server_", "cloud_"))))


n = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(root.rglob("*")):
        r = f.relative_to(root)
        if f.is_file() and not private(r):
            z.write(f, "Pet247/" + r.as_posix())
            n += 1
assert zipfile.ZipFile(out).testzip() is None
print(n, "files,", round(out.stat().st_size / 1e6, 1), "MB,", out)
