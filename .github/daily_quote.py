#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fetch one Chinese quote per day from Hitokoto (open source, no API key).

Writes quote.json / quote.txt for Widgy and KWGT:
    https://gitee.com/c253958728/unicom-widgy/raw/main/quote.json  -> field "line"

Runs once daily at 00:05 Beijing time so the quote stays fixed all day.
Short quotes are preferred to fit small/cover widgets.
"""
import datetime
import json
import sys
import time
import urllib.request

API = "https://v1.hitokoto.cn/?c=c&c=e&c=f&c=h&c=d&encode=json"
OUT_JSON = "quote.json"
OUT_TXT = "quote.txt"
BEIJING = datetime.timezone(datetime.timedelta(hours=8))
MAX_LEN = 26


def fetch_once():
    req = urllib.request.Request(API, headers={"User-Agent": "WorkBuddy-DailyQuote/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    best = None
    last_err = None
    for attempt in range(6):
        try:
            data = fetch_once()
            text = (data.get("hitokoto") or "").strip()
            if not text:
                continue
            if best is None or len(text) < len(best["hitokoto"]):
                best = data
            if len(text) <= MAX_LEN:
                break
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
        time.sleep(1)
    if best is None:
        sys.exit(f"ERROR: cannot fetch quote: {last_err}")

    line = best["hitokoto"].strip()
    out = {
        "line": line,
        "from": best.get("from") or "",
        "type": best.get("type") or "",
        "updated_at": datetime.datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M"),
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(line + "\n")
    print(f"quote.json: {json.dumps(out, ensure_ascii=False)}", flush=True)


if __name__ == "__main__":
    main()
