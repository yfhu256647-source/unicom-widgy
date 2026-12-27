#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mirror the current repo (including usage.json / usage.txt) to a public Gitee repo.

Gitee is used as a mainland-China-friendly JSON endpoint for Widgy:
    https://gitee.com/<owner>/unicom-widgy/raw/main/usage.json

Requires GITEE_TOKEN env var (Gitee private token with `projects` / repo read-write scope).
Token is never written to disk or repo config.
"""
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

REPO_NAME = "unicom-widgy"
API = "https://gitee.com/api/v5"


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


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    if r.stdout:
        print(r.stdout.strip(), flush=True)
    if r.stderr:
        print(r.stderr.strip(), flush=True)
    if r.returncode:
        sys.exit(r.returncode)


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

    auth = base64.b64encode(("oauth2:" + token).encode()).decode()
    url = f"https://gitee.com/{owner}/{REPO_NAME}.git"
    run(
        [
            "git",
            "-c", f"http.extraHeader=Authorization: Basic {auth}",
            "push", "--force", url, "HEAD:main",
        ]
    )
    print(f"Gitee raw usage.json: https://gitee.com/{owner}/{REPO_NAME}/raw/main/usage.json", flush=True)


if __name__ == "__main__":
    main()
