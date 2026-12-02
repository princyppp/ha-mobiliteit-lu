#!/usr/bin/env python3
"""Manual API tester (standard library only, no Home Assistant needed).

The access key is read from the environment, so it never ends up in your
shell history or in a file:

    export MOBILITEIT_KEY="your-key"          # Linux / macOS
    set MOBILITEIT_KEY=your-key               # Windows cmd

    python scripts/test_api.py search "Gare Centrale"   # filters the full stop list locally
    python scripts/test_api.py nearby 49.6116 6.1319
    python scripts/test_api.py board 200405060
    python scripts/test_api.py board 300031019 --duration 120 --max 20

Raw JSON answers are saved in scripts/out/ (the key is never written there).
Share those files (they contain no key) to help debug.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://cdt.hafas.de/opendata/apiserver"
OUT = Path(__file__).parent / "out"


def call(endpoint: str, params: dict) -> dict:
    key = os.environ.get("MOBILITEIT_KEY")
    if not key:
        sys.exit("Set the MOBILITEIT_KEY environment variable first.")
    query = urllib.parse.urlencode({"accessId": key, "format": "json", "lang": "fr", **params})
    try:
        with urllib.request.urlopen(f"{BASE}/{endpoint}?{query}", timeout=20) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit(f"HTTP {err.code} on {endpoint}")
    except urllib.error.URLError as err:
        sys.exit(f"Network error: {err.reason}")
    OUT.mkdir(exist_ok=True)
    name = "_".join([endpoint, *[str(v) for k, v in params.items() if k in ("input", "id")]])
    (OUT / f"{name.replace(' ', '_')}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return data


def show_stops(data: dict) -> None:
    if data.get("errorCode"):
        print("API error:", data.get("errorCode"), data.get("errorText"))
        return
    for item in data.get("stopLocationOrCoordLocation", []):
        s = item.get("StopLocation", {})
        cats = sorted({p.get("catOut") for p in s.get("productAtStop", []) if p.get("catOut")})
        print(f"{s.get('extId'):>10}  mast={s.get('mainMastExtId')}  {s.get('name')}  {cats}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("search"); p.add_argument("text")
    p = sub.add_parser("nearby"); p.add_argument("lat"); p.add_argument("lon"); p.add_argument("--r", default=1000)
    p = sub.add_parser("board"); p.add_argument("stop_id")
    p.add_argument("--duration", default=120); p.add_argument("--max", default=20)
    a = ap.parse_args()

    if a.cmd == "search":
        show_stops(call("location.name", {"input": a.text, "type": "SE", "maxNo": 20}))
    elif a.cmd == "nearby":
        show_stops(call("location.nearbystops", {"originCoordLat": a.lat, "originCoordLong": a.lon, "r": a.r, "maxNo": 20, "type": "SE"}))
    else:
        data = call("departureBoard", {"id": a.stop_id, "duration": a.duration, "maxJourneys": a.max})
        if data.get("errorCode"):
            print("API error:", data.get("errorCode"), data.get("errorText"))
            return
        deps = data.get("Departure", [])
        print(f"{len(deps)} departures")
        for d in deps:
            p = d.get("ProductAtStop", {})
            print(f"{d.get('date')} {d.get('time')} -> rt {d.get('rtTime')}  {p.get('catOut')} {p.get('line')}  "
                  f"{d.get('direction')}  [{d.get('stop')}]  cancelled={d.get('cancelled', False)}")


if __name__ == "__main__":
    main()
