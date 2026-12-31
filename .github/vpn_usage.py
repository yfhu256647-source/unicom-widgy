#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read VPN/proxy subscription quota from Subscription-Userinfo header and write vpn.json.

Works with standard Clash/Stash/Shadowrocket/x-ui/Marzban subscription links:
    Subscription-Userinfo: upload=...; download=...; total=...; expire=...

The subscription URL itself is a credential: pass it ONLY via VPN_SUB_URL secret,
never commit it to the repository.
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

SUB_URL = os.environ.get("VPN_SUB_URL", "").strip()
OUT_JSON = "vpn.json"
OUT_TXT = "vpn.txt"
GB = 1024 ** 3
BEIJING = datetime.timezone(datetime.timedelta(hours=8))


def parse_userinfo(header):
    kv = {}
    for part in header.split(";"):
        if "=" not in part:
            continue
        k, v = part.strip().split("=", 1)
        k = k.strip().lower()
        v = v.strip()
        if k in ("upload", "download", "total", "expire") and re.fullmatch(r"\d+(?:\.\d+)?", v):
            kv[k] = float(v)
    return kv


def fetch_userinfo(url):
    last_err = None
    for attempt, method in enumerate(("HEAD", "GET", "HEAD", "GET")):
        req = urllib.request.Request(
            url,
            method=method,
            headers={"User-Agent": "Clash/1.0", "Accept": "*/*"},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                header = resp.headers.get("Subscription-Userinfo") or resp.headers.get("subscription-userinfo")
                if header:
                    return header
                last_err = f"{method} returned no Subscription-Userinfo header (HTTP {resp.status})"
        except urllib.error.HTTPError as e:
            last_err = f"{method} HTTP {e.code}"
        except Exception as e:
            last_err = f"{method} {type(e).__name__}: {e}"
        if attempt < 3:
            time.sleep(2 * (attempt + 1))
    sys.exit(f"ERROR: cannot read subscription quota: {last_err}")


def main():
    if not SUB_URL:
        print("VPN_SUB_URL not set, skip VPN quota sync", flush=True)
        return
    if not SUB_URL.startswith("https://"):
        sys.exit("ERROR: VPN_SUB_URL must start with https://")

    header = fetch_userinfo(SUB_URL)
    info = parse_userinfo(header)
    if "total" not in info:
        sys.exit(f"ERROR: Subscription-Userinfo missing total: {header!r}")

    upload = info.get("upload", 0.0)
    download = info.get("download", 0.0)
    total = info["total"]
    used = upload + download
    remain = max(0.0, total - used) if total > 0 else 0.0

    expire = ""
    if info.get("expire"):
        ts = int(info["expire"])
        if ts > 0:
            expire = datetime.datetime.fromtimestamp(ts, BEIJING).strftime("%Y-%m-%d")

    remain_gb = remain / GB
    total_gb = total / GB
    line = f"VPN 剩余 {remain_gb:.2f} GB" if total > 0 else "VPN 不限量"
    now = datetime.datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M")

    data = {
        "updated_at": now,
        "used_gb": round(used / GB, 2),
        "total_gb": round(total_gb, 2),
        "remain_gb": round(remain_gb, 2),
        "percent": round(used / total * 100, 1) if total > 0 else 0.0,
        "expire": expire,
        "line": line,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(line + "\n")
    print(f"vpn.json: {json.dumps(data, ensure_ascii=False)}", flush=True)


if __name__ == "__main__":
    main()
