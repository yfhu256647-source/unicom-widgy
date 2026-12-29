#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Publish Huawei watch battery value to a Widgy-friendly JSON endpoint.

GitHub Actions cannot read the real battery from Huawei Health (no public API),
so the value is stored in watch.json and can be updated by:
  - workflow_dispatch input (WATCH_BATTERY env), or
  - editing watch.json's "battery" field directly in the repo.
Scheduled runs refresh updated_at and republish the current value to Gitee.
"""

import datetime
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "watch.json"

TZ = datetime.timezone(datetime.timedelta(hours=8))


def main():
    existing = {}
    if OUT.exists():
        try:
            existing = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    raw = os.environ.get("WATCH_BATTERY", "").strip()
    if raw:
        battery = int(raw)
        if not 0 <= battery <= 100:
            raise SystemExit("ERROR: WATCH_BATTERY must be 0-100")
    else:
        battery = existing.get("battery")

    charging = os.environ.get("WATCH_CHARGING", "").strip().lower()
    is_charging = (charging == "true") if charging else existing.get("isCharging")

    now = datetime.datetime.now(TZ)
    line1 = f"手表 {battery}%" if battery is not None else "手表 --"
    line2 = f"更新 {now.strftime('%m-%d %H:%M')}"

    data = {
        "line1": line1,
        "line2": line2,
        "line": line1,
        "battery": battery,
        "isCharging": is_charging,
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("[watch_battery]", line1, "|", line2, flush=True)


if __name__ == "__main__":
    main()
