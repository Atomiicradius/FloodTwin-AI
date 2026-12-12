"""Wait for data.opencity.in, then re-download the 12 OpenCity files into a NEW folder and
compare SHA-256 with data/MANIFEST.lock.yaml. Never touches data/raw. Read-only for the repo.

usage: python -I opencity_recheck.py <repo_root> <out_dir> [max_hours] [interval_min]
"""
import datetime as dt, hashlib, json, sys, time
from pathlib import Path

import requests
import yaml

ROOT, OUT = Path(sys.argv[1]), Path(sys.argv[2])
MAX_H = float(sys.argv[3]) if len(sys.argv) > 3 else 48
EVERY = float(sys.argv[4]) if len(sys.argv) > 4 else 10
UA = {"User-Agent": "floodtwin-provenance-audit/0.1"}
now = lambda: dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
log = OUT / "watch.log"
OUT.mkdir(parents=True, exist_ok=True)


def say(msg):
    line = f"{now()} {msg}"
    with open(log, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def site_up():
    try:
        r = requests.get("https://data.opencity.in/api/3/action/status_show", timeout=45, headers=UA)
        return r.status_code == 200 and r.json().get("success") is True
    except Exception:
        return False


m = yaml.safe_load((ROOT / "data/MANIFEST.yaml").read_text(encoding="utf-8"))
lock = yaml.safe_load((ROOT / "data/MANIFEST.lock.yaml").read_text(encoding="utf-8"))
srcs = [s for s in m["sources"] if "data.opencity.in" in s["url"]]
deadline = time.time() + MAX_H * 3600
say(f"watching data.opencity.in for {len(srcs)} files; max {MAX_H} h, every {EVERY} min")
while not site_up():
    if time.time() > deadline:
        say("GAVE_UP: site still down at deadline")
        sys.exit(2)
    time.sleep(EVERY * 60)
say("SITE_UP: starting re-download")

results = []
dl = OUT / "downloads"
dl.mkdir(exist_ok=True)
for s in srcs:
    rec = {"id": s["id"], "url": s["url"], "checked_utc": now(), "locked_sha256": lock[s["id"]]["sha256"]}
    # catalogue metadata (publisher side), saved verbatim
    try:
        pid = s["dataset_page"].rstrip("/").split("/")[-1]
        pk = requests.get("https://data.opencity.in/api/3/action/package_show", params={"id": pid},
                          timeout=90, headers=UA).json()["result"]
        res = next((r for r in pk["resources"] if r["url"] == s["url"]), None)
        rec["catalogue"] = {k: res.get(k) for k in ("name", "size", "hash", "last_modified", "created", "format")} if res else None
        rec["catalogue_license"] = pk.get("license_id")
    except Exception as e:
        rec["catalogue_error"] = repr(e)[:150]
    for attempt in range(4):
        try:
            h = hashlib.sha256()
            dest = dl / s["filename"]
            with requests.get(s["url"], stream=True, timeout=600, headers=UA) as r:
                rec["http_status"] = r.status_code
                rec["headers"] = {k: r.headers.get(k) for k in ("Content-Length", "ETag", "Last-Modified", "Content-Type")}
                r.raise_for_status()
                with open(dest, "wb") as f:
                    for b in r.iter_content(1 << 20):
                        f.write(b); h.update(b)
            rec["redownload_bytes"] = dest.stat().st_size
            rec["redownload_sha256"] = h.hexdigest()
            rec["sha256_match"] = rec["redownload_sha256"] == rec["locked_sha256"]
            break
        except Exception as e:
            rec["download_error"] = repr(e)[:150]
            time.sleep(30 * (attempt + 1))
    results.append(rec)
    say(f"{s['id']}: status={rec.get('http_status')} match={rec.get('sha256_match')}")
(OUT / "recheck_results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
n_ok = sum(1 for r in results if r.get("sha256_match"))
say(f"DONE: {n_ok}/{len(results)} files byte-identical to the locked copies")
