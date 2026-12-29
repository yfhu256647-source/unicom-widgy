#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Upload usage.json / usage.txt to a public Gitee repo via REST API.

Gitee is used as a mainland-China-friendly JSON endpoint for Widgy:
    https://gitee.com/<owner>/unicom-widgy/raw/main/usage.json

Uses file contents API instead of git push: GitHub Actions checkout is shallow,
and Gitee rejects shallow updates. Token is read from GITEE_TOKEN env only.
"""
import base64
import datetime
import json
import os
import sys
import urllib.error
import urllib.request

REPO_NAME = "unicom-widgy"
API = "https://gitee.com/api/v5"
FILES = ("usage.json", "usage.txt", "watch.json")
# Allow a workflow to mirror only its own files: python .github/mirror_gitee.py watch.json
ONLY = tuple(a for a in sys.argv[1:] if a)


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


def main():
    token = os.environ.get("GITEE_TOKEN", "").strip()
    if not token:
        print("GITEE_TOKEN not set, skip Gitee mirror", flush=True)
        return

    status, user = api("GET", "/user", token)
    if status != 200:
        sys.exit(f"ERROR: Gitee GET /user failed ({status}): {user.get('message')}")
    owner = user["login"]
    print(f"Gitee user: {owner}", flush=True)

    status, repo = api("GET", f"/repos/{owner}/{REPO_NAME}", token)
    if status == 200:
        print(f"Gitee repo exists: {repo.get('html_url')}", flush=True)
    else:
        status, repo = api(
            "POST",
            "/user/repos",
            token,
            {
                "name": REPO_NAME,
                "description": "Daily China Unicom data usage sync for Widgy (mainland mirror)",
                "private": False,
                "auto_init": False,
            },
        )
        if status == 201:
            print(f"Created Gitee repo: {repo.get('html_url')}", flush=True)
        else:
            sys.exit(f"ERROR: create Gitee repo failed ({status}): {repo.get('message')}")

    # Uploading the first file via contents API creates the main branch automatically.
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    for name in (ONLY or FILES):
        if not os.path.isfile(name):
            print(f"WARN: {name} not found, skip", flush=True)
            continue
        content = base64.b64encode(open(name, "rb").read()).decode("ascii")
        path = f"/repos/{owner}/{REPO_NAME}/contents/{name}"
        status, existing = api("GET", path + "?ref=main", token)
        body = {
            "branch": "main",
            "content": content,
            "message": f"chore: update {name} {stamp}",
        }
        method = "POST"
        if status == 200 and isinstance(existing, dict) and existing.get("sha"):
            body["sha"] = existing["sha"]
            method = "PUT"  # Gitee uses PUT to update an existing file, POST to create
        status, res = api(method, path, token, body)
        if status in (200, 201):
            print(f"uploaded {name}: HTTP {status}", flush=True)
        else:
            sys.exit(f"ERROR: upload {name} failed ({status}): {res}")

    print(f"Gitee raw usage.json: https://gitee.com/{owner}/{REPO_NAME}/raw/main/usage.json", flush=True)


if __name__ == "__main__":
    main()
