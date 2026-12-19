"""Download every "נכס בודד" report of a year (all systems, all companies) and ZIP them."""
import argparse
import collections
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile

API = "https://cmainfo.cma.gov.il/api/PublicReporting/"
TIMEOUT = 120


def fetch(url, body=None):
    """One request, then a one second pause. Proxies come from the environment; TLS is verified."""
    req = urllib.request.Request(url, data=body)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return res.read()
    except urllib.error.HTTPError as e:
        if e.code == 403:
            sys.exit(f"403 מהשרת ({url}) - עוצר, בלי לנסות לעקוף.")
        raise
    finally:
        time.sleep(1)


def list_reports(year):
    reports = {}
    for quarter in range(1, 5):
        body = {"corporation": None, "fromYear": year, "fromQuarter": quarter,
                "toYear": year, "toQuarter": quarter, "reportFromDate": None,
                "reportToDate": None, "investmentName": None, "reportType": "",
                "systemField": "", "statusReport": 1}
        raw = fetch(API + "GetPublicReports", json.dumps(body).encode())
        try:
            rows = json.loads(raw)
        except ValueError:
            sys.exit("התשובה מ-GetPublicReports אינה JSON - עוצר.")
        if any(r.get("IsMaxRowsExceeded") for r in rows):
            sys.exit(f"רבעון {quarter}: התוצאות נחתכו (IsMaxRowsExceeded) - עוצר.")
        found = [r for r in rows if "נכס בודד" in (r.get("DocumentName") or "")]
        print(f"רבעון {quarter}: {len(rows)} דוחות, מהם {len(found)} של נכס בודד", flush=True)
        reports.update({r["DocumentId"]: r for r in found})
    return list(reports.values())


def safe(text):
    return re.sub(r'[\\/:*?"<>|\s]+', " ", str(text or "לא ידוע")).strip()[:60].strip(" .")


def target(root, r):
    name = f"{safe(r.get('ParentCorpName'))}_{r['DocumentId']}.{r['fileExt']}"
    return root / safe(r.get("SystemName")) / safe(r.get("ReportPeriodDesc")) / name


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--year", type=int, default=2026)
    ap.add_argument("--out", default="output")
    ap.add_argument("--list-only", action="store_true")
    args = ap.parse_args()

    reports = list_reports(args.year)
    if not reports:
        sys.exit("לא נמצאו דוחות.")
    for key, n in sorted(collections.Counter(
            (str(r.get("SystemName")), str(r.get("ReportPeriodDesc")), str(r.get("fileExt")))
            for r in reports).items()):
        print(" | ".join(key), n)
    print(f"סה\"כ {len(reports)} קבצים, {len({r.get('ParentCorpName') for r in reports})} חברות")
    if args.list_only:
        return

    out = pathlib.Path(args.out)
    root = out / f"neches_boded_{args.year}"
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.json").write_text(json.dumps(reports, ensure_ascii=False, indent=1), "utf-8")

    files, failed = [], []
    for i, r in enumerate(reports, 1):
        path = target(root, r)
        if not path.exists():
            url = f"{API}downloadFiles?IdDoc={r['DocumentId']}&extention={r['fileExt']}"
            try:
                data = fetch(url)
            except (urllib.error.URLError, OSError) as e:
                failed.append((r["DocumentId"], str(e)))
                continue
            if not data.startswith(b"PK"):
                failed.append((r["DocumentId"], "התוכן אינו מתחיל ב-PK"))
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        files.append(path)
        print(f"[{i}/{len(reports)}] {path.stat().st_size / 1e6:.1f}MB {path.name}", flush=True)

    zip_path = out / f"neches_boded_{args.year}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files + [root / "manifest.json"]:
            z.write(path, path.relative_to(root))
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        count = len(z.namelist()) - 1
    print(f"ZIP: {zip_path.resolve()} | {count} קבצים | {zip_path.stat().st_size / 1e6:.1f}MB | "
          f"{'תקין' if bad is None else 'פגום: ' + bad}")
    for doc_id, why in failed:
        print(f"נכשל: {doc_id} - {why}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
