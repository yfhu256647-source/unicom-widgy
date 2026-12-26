#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Query China Unicom remaining data via service password and write Widgy-friendly files.

Based on the public RSA login flow from Leozgu/HiCnUnicom (CnUnicom.sh).
Only queries balance/remaining data; does NOT trigger check-in, lottery, or flow packages.
Outputs usage.json and usage.txt into the repository root.
"""

import base64
import datetime
import json
import os
import random
import re
import sys
from pathlib import Path

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

RSA_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDc+CZK9bBA9IU+gZUOc6
FUGu7yO9WpTNB0PzmgFBh96Mg1WrovD1oqZ+eIF4LjvxKXGOdI79JRdve9
NPhQo07+uqGQgE4imwNnRx7PFtCRryiIEcUoavuNtuRVoBAm6qdB0Srctg
aqGfLgKvZHOnwTjyNqjBUxzMeQlEC2czEMSwIDAQAB
-----END PUBLIC KEY-----"""

DEFAULT_APP_ID = "247b001385de5cc6ce11731ba1b15835313d489d604e58280e455a6c91e5058651acfb0f0b77029c2372659c319e02645b54c0acc367e692ab24a546b83c302d"
VERSION = "8.0200"

LOGIN_URL = "https://m.client.10010.com/mobileService/login.htm"
FLOW_URL = "https://m.client.10010.com/mobileservicequery/operationservice/queryOcsPackageFlowLeftContent"
BALANCE_URL = "https://m.client.10010.com/mobileservicequery/balancenew/accountBalancenew.htm"


def rsa_encrypt(text: str) -> str:
    pub = serialization.load_pem_public_key(RSA_PUBLIC_KEY.encode("ascii"))
    encrypted = pub.encrypt(text.encode("utf-8"), padding.PKCS1v15())
    return base64.b64encode(encrypted).decode("ascii")


def build_ua(mobile: str) -> str:
    return (
        "Mozilla/5.0 (Linux; Android 11; MI 9 Build/RKQ1.200826.002; wv) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/87.0.4280.141 "
        f"Mobile Safari/537.36; unicom{{version:android@{VERSION},desmobile:{mobile}}};"
        "devicetype{deviceBrand:Xiaomi,deviceModel:MI 9}"
    )


def mask_mobile(mobile: str) -> str:
    if len(mobile) == 11:
        return mobile[:2] + "*******" + mobile[-2:]
    return "***"


def login(session: requests.Session, mobile: str, password: str, app_id: str, ua: str) -> bool:
    device_id = "".join(str(random.randint(1, 9)) for _ in range(15))
    form = {
        "isRemberPwd": "true",
        "deviceId": device_id,
        "password": rsa_encrypt(password),
        "simCount": "0",
        "netWay": "Wifi",
        "mobile": rsa_encrypt(mobile),
        "yw_code": "",
        "timestamp": datetime.datetime.now().strftime("%Y%m%d%H%M%S"),
        "appId": app_id,
        "keyVersion": "1",
        "deviceBrand": "Xiaomi",
        "pip": f"10.0.{random.randint(1, 255)}.{random.randint(1, 255)}",
        "provinceChanel": "general",
        "version": f"android%40{VERSION}",
        "deviceModel": "MI%209",
        "deviceOS": "android11",
        "deviceCode": device_id,
    }
    resp = session.post(LOGIN_URL, data=form, headers={"User-Agent": ua}, timeout=20)
    has_token = "a_token" in session.cookies or "token_online" in resp.text
    print(f"[login] HTTP {resp.status_code}, a_token={'yes' if 'a_token' in session.cookies else 'no'}")
    if not has_token:
        try:
            body = resp.json()
            print(f"[login] code={body.get('code')} dsc={body.get('dsc') or body.get('mainDesc')}")
        except ValueError:
            print(f"[login] body={resp.text[:300]}")
    return has_token


def find_all(text: str, key: str) -> list:
    """Extract values of "key":"value" or "key":value from JSON/JSONP text in order."""
    return re.findall(r'"' + re.escape(key) + r'"\s*:\s*"([^"]*)"', text)


def parse_amount(raw: str):
    """Return (value_in_gb, unit) from strings like '12.3', '12.3GB', '1230MB'."""
    if raw is None:
        return None, ""
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)?", str(raw))
    if not m:
        return None, ""
    value = float(m.group(1))
    unit = (m.group(2) or "").upper()
    if unit in ("GB", "G"):
        return round(value, 2), "GB"
    if unit in ("MB", "M"):
        return round(value / 1024, 2), "MB"
    if unit in ("KB", "K"):
        return round(value / 1024 / 1024, 2), "KB"
    if unit in ("B", ""):
        # Unicom's queryOcsPackageFlowLeftContent usually returns MB for plain numbers.
        return round(value / 1024, 2), "MB(assumed)"
    return round(value, 2), unit


def parse_flow(raw: str) -> list:
    """Parse the queryOcsPackageFlowLeftContent response.

    Real-world sample: addUpItemName="套内国内流量(20.00G)", remain="20480.00",
    total="20480.00", use="0.00" -- plain numbers are in MB.
    """
    names = find_all(raw, "addUpItemName")
    remains = find_all(raw, "remain")
    totals = find_all(raw, "total")
    uses = find_all(raw, "use")
    ends = find_all(raw, "endDate")
    items = []
    for i in range(max(len(names), len(remains))):
        name = names[i] if i < len(names) else ""
        remain_raw = remains[i] if i < len(remains) else ""
        total_raw = totals[i] if i < len(totals) else ""
        use_raw = uses[i] if i < len(uses) else ""
        end_date = ends[i] if i < len(ends) else ""
        remain_gb, unit = parse_amount(remain_raw)
        total_gb, _ = parse_amount(total_raw)
        used_gb, _ = parse_amount(use_raw)
        items.append({
            "name": name,
            "remain_raw": remain_raw,
            "remain_gb": remain_gb,
            "total_gb": total_gb,
            "used_gb": used_gb,
            "unit": unit,
            "end_date": end_date,
        })
    return items


def parse_balance(raw: str) -> dict:
    result = {}
    for key in ("curntbalancecust", "realfeecust"):
        vals = find_all(raw, key)
        if not vals:
            nums = re.findall(r'"' + key + r'"\s*:\s*(-?[0-9,]+\.[0-9]+)', raw)
            vals = nums
        if vals:
            result[key] = vals[0]
    return result


def main() -> int:
    mobile = os.environ.get("UNICOM_MOBILE", "").strip()
    password = os.environ.get("UNICOM_PASSWORD", "").strip()
    app_id = os.environ.get("UNICOM_APP_ID", "").strip() or DEFAULT_APP_ID
    total_gb_env = os.environ.get("UNICOM_TOTAL_GB", "").strip()
    total_gb = float(total_gb_env) if total_gb_env else None

    cookie = os.environ.get("UNICOM_COOKIE", "").strip()

    if not re.fullmatch(r"1\d{10}", mobile) or (not cookie and not password):
        print("ERROR: UNICOM_MOBILE (11 digits) and UNICOM_PASSWORD or UNICOM_COOKIE are required.")
        return 1

    ua = build_ua(mobile)
    session = requests.Session()

    if cookie:
        session.headers.update({"Cookie": cookie, "User-Agent": ua})
        print("[auth] using existing session cookie (skipping password login)")
    elif not login(session, mobile, password, app_id, ua):
        print("ERROR: Login failed. Check UNICOM_PASSWORD / UNICOM_APP_ID, or retry later.")
        return 2

    flow_raw = session.post(FLOW_URL, data={"mobile": mobile}, headers={"User-Agent": ua}, timeout=20).text
    balance_raw = session.post(BALANCE_URL, data={"channel": "client"}, headers={"User-Agent": ua}, timeout=20).text

    items = parse_flow(flow_raw)
    balance = parse_balance(balance_raw)
    print(f"[flow] parsed {len(items)} items; [balance] keys={list(balance.keys())}")
    if not items:
        print("[debug flow snippet]", flow_raw[:600].replace(mobile, mask_mobile(mobile)))
        print("ERROR: No flow items parsed. Unicom may have changed the response format.")
        return 3

    # Pick the main general-data item: name match first, then largest total, then largest remain
    preferred = [x for x in items if any(k in x["name"] for k in ("套内国内流量", "通用", "国内流量"))]
    pool = preferred or items
    main_item = max(pool, key=lambda x: (x["total_gb"] or 0, x["remain_gb"] or 0))
    remain_gb = main_item["remain_gb"]
    if total_gb is None:
        total_gb = main_item["total_gb"]
    used_gb = main_item["used_gb"]
    if used_gb is None and total_gb is not None and remain_gb is not None:
        used_gb = round(max(0.0, total_gb - remain_gb), 2)
    if total_gb is not None and used_gb is not None:
        percent = round(used_gb / total_gb * 100, 1)
    else:
        percent = None

    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    data = {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "mobile": mask_mobile(mobile),
        "main_item": main_item["name"],
        "remain_gb": remain_gb,
        "total_gb": total_gb,
        "used_gb": used_gb,
        "percent": percent,
        "balance": balance,
        "items": items,
    }

    lines = []
    if used_gb is not None and total_gb is not None:
        lines.append(f"已用 {used_gb:g} GB / {total_gb:g} GB")
        lines.append(f"剩余 {remain_gb:g} GB")
    elif remain_gb is not None:
        lines.append(f"剩余流量 {remain_gb:g} GB")
        lines.append(f"更新 {now.strftime('%m-%d %H:%M')}")
    else:
        lines.append("流量查询成功但无法解析数值，请查看 usage.json")
    usage_txt = "\n".join(lines) + "\n"

    root = Path(__file__).resolve().parent
    (root / "usage.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "usage.txt").write_text(usage_txt, encoding="utf-8")
    print("[output]", usage_txt.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
