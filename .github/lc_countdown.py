#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Recalculate LiveContainer 7-day signing countdown in Gitee lc.json.

The iOS Shortcut writes lc.json only when a signature succeeds, setting:
    line = "ID 签剩余 7 天", days = 7, updated_at = "<sign date/time>"
This job runs daily and updates ONLY line/days to:
    days = max(0, 7 - (today_beijing - sign_date))
    line = "ID 签剩余 <days> 天"
updated_at and expiry are never touched, so updated_at stays a reliable
record of the last successful signature.
"""
import base64
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://gitee.com/api/v5"
REPO_NAME = "unicom-widgy"
FILENAME = "lc.json"
PERIOD_DAYS = 7
TZ_CN = datetime.timezone(datetime.timedelta(hours=8))


def api(method, path, token, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": "token " + token,
            "Content-Type": "application/json",
            "User-Agent": "WorkBuddy-Gitee-Mirror",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw or "{}")
        except json.JSONDecodeError:
            return e.code, {"message": raw[:200]}


def parse_sign_date(updated_at):
    """Accept 'YYYY/MM/DD HH:MM:SS', 'YYYY-MM-DD HH:MM', or 'YYYY-MM-DD'."""
    m = re.match(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", str(updated_at or ""))
    if not m:
        raise ValueError(f"cannot parse updated_at: {updated_at!r}")
    return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def main():
    token = os.environ.get("GITEE_TOKEN", "").strip()
    if not token:
        sys.exit("ERROR: GITEE_TOKEN not set")

    status, user = api("GET", "/user", token)
    if status != 200:
        sys.exit(f"ERROR: Gitee GET /user failed ({status}): {user.get('message')}")
    owner = user["login"]
    path = f"/repos/{owner}/{REPO_NAME}/contents/{FILENAME}"

    status, cur = api("GET", path + "?ref=main", token)
    if status != 200 or not isinstance(cur, dict) or not cur.get("sha"):
        sys.exit(f"ERROR: GET {FILENAME} failed ({status}): {cur}")
    # iOS Shortcut text blocks may append a literal newline inside a JSON string;
    # strict=False tolerates that so the daily job can repair lc.json instead of crashing.
    data = json.loads(base64.b64decode(cur["content"]).decode("utf-8"), strict=False)

    sign_date = parse_sign_date(data.get("updated_at"))
    today = datetime.datetime.now(TZ_CN).date()
    elapsed = max(0, (today - sign_date).days)
    days = max(0, PERIOD_DAYS - elapsed)
    line = f"ID 签剩余 {days} 天"

    print(f"last sign: {sign_date}, today: {today}, elapsed: {elapsed}d, days left: {days}d", flush=True)
    if data.get("days") == days and data.get("line") == line:
        print("no change needed", flush=True)
        return

    data["days"] = days
    data["line"] = line
    body = {
        "content": base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("ascii"),
        "sha": cur["sha"],
        "branch": "main",
        "message": f"chore: LC countdown {line} (last sign {sign_date})",
    }
    status, res = api("PUT", path, token, body)
    if status not in (200, 201):
        sys.exit(f"ERROR: PUT {FILENAME} failed ({status}): {res}")
    print(f"updated {FILENAME}: {line}", flush=True)


if __name__ == "__main__":
    main()
