"""Merge report ZIPs into one, verify it, and print file counts. Usage: merge_zips.py OUT IN [IN ...]"""
import collections
import json
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8")
out, *inputs = sys.argv[1:]
included, failed, seen = [], [], set()
with zipfile.ZipFile(out, "x", zipfile.ZIP_STORED) as dst:
    for path in inputs:
        with zipfile.ZipFile(path) as src:
            for name in src.namelist():
                if name.startswith("manifest"):
                    manifest = json.loads(src.read(name))
                    included += manifest.get("included", [])
                    failed += manifest.get("failed", [])
                elif name not in seen:
                    data = src.read(name)  # also checks the CRC
                    if not data.startswith(b"PK"):
                        sys.exit(f"לא קובץ תקין: {name}")
                    dst.writestr(name, data)
                    seen.add(name)
    got = {r["DocumentId"] for r in included}
    failed = [f for f in failed if f["id"] not in got]  # downloaded on a later run
    dst.writestr("manifest.json", json.dumps({"included": included, "failed": failed}, ensure_ascii=False, indent=1))
with zipfile.ZipFile(out) as z:
    print("testzip:", z.testzip(), "| files:", len(seen), "| failed:", len(failed))
for key, n in sorted(collections.Counter(tuple(n.split("/")[:2]) for n in seen).items()):
    print(" / ".join(key), n)
