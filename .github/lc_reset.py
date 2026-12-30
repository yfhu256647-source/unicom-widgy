#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Reset LiveContainer signing countdown to 7 days after the 05:01 auto-sign.

Runs daily at Beijing 05:30. Writes lc.json on Gitee directly so Widgy shows
"ID 签剩余 7 天" even if the iOS Shortcut's Gitee upload step failed overnight.
The 00:00 countdown job then decrements from updated_at as usual.
"""
import base64
import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://gitee.com/api/v5"
REPO_NAME = "unicom-widgy"
FILENAME = "lc.json"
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
    last_err = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                return e.code, json.loads(raw or "{}")
            except json.JSONDecodeError:
                return e.code, {"message": raw[:200]}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = e
            print(f"Gitee {method} {path} attempt {attempt + 1} failed: {e}", flush=True)
            if attempt < 3:
                time.sleep(2 + attempt * 3)
    return 0, {"message": str(last_err)}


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

    today = datetime.datetime.now(TZ_CN).date()
    data["days"] = 7
    data["line"] = "ID 签剩余 7 天"
    data["updated_at"] = today.strftime("%Y-%m-%d")
    data["expiry"] = (today + datetime.timedelta(days=7)).strftime("%Y-%m-%d")

    body = {
        "content": base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("ascii"),
        "sha": cur["sha"],
        "branch": "main",
        "message": f"chore: LC reset to 7d after auto-sign {data['updated_at']}",
    }
    status, res = api("PUT", path, token, body)
    if status not in (200, 201):
        sys.exit(f"ERROR: PUT {FILENAME} failed ({status}): {res}")
    print(f"reset {FILENAME}: {data['line']}, updated_at={data['updated_at']}, expiry={data['expiry']}", flush=True)


if __name__ == "__main__":
    main()
