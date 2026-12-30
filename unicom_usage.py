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

# ---- WeChat mini-program channel (openid only, no cookie / no password / no SMS) ----
# Based on the public reverse-engineering work of Testplayers/unicom-mini-ha.
WX_APPID = "wx56af9763578b9a93"
WX_API_BASE = "https://mina.10010.com/wxapplet/weixinNew/"
WX_GET_TOKEN = WX_API_BASE + "getToken"
WX_SSPBIGBALL = WX_API_BASE + "sspbigball"
WX_GET_TICKET = WX_API_BASE + "getTicket"
WX_SERVICE_ENTRANCE = "https://mxx.client.10010.com/servicebusiness/wx/serviceEntrance"
WX_SERVICE_CODE = "YH10005"
WX_SERVICE_CHANNEL = "XCXYLCXYY"
WX_MXX_FLOW = (
    "https://mxx.client.10010.com/servicequerybusiness/operationservice/"
    "queryOcsPackageFlowLeftContentRevisedInJune"
)
WX_PUBKEY_B64 = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA7vCN/AU3QMTuRcQoOsJP1fo6LbU++DxS1QQbgYrkmatPbb7Hactr7O"
    "cTLWYa/ZoOUNuYeCFQtrJ8P8YIDASn2wjIwFteCIdOeWMUcKahdaNvqiS40epA2jFSiC/4hwZXDFNlPtrWsllcCtVFPV1bEGh3"
    "rYKQNI/ZZQVMKzuccSV0BwIC/EjSwaPY1p7x7ACki5V3VPwBut2xkmVDsJDKrgwBDeevpZHKKdHJKMUV8S9NbO7Mq4MbprnTMw"
    "Gt69no7KP2P38Mh+FMbMBIaIolggjjudziyWE9HdaJQiY9cWb9PFJzwY3/nxDHU5nBOeTI/FEo3sWrKWLEdFILIlxGmQIDAQAB"
)
WX_REFERER = "https://servicewechat.com/%s/494/page-frame.html" % WX_APPID
WX_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36 MicroMessenger/7.0"
)
WX_HEADERS_JSON = {
    "Content-Type": "application/json",
    "User-Agent": WX_UA,
    "xweb_xhr": "1",
    "X-Tingyun": "c=M|4Nl_NnGbjwY",
    "Accept": "*/*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": WX_REFERER,
}
WX_HEADERS_FORM = {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": WX_UA,
    "xweb_xhr": "1",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Referer": WX_REFERER,
}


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


def wx_encrypt(text: str) -> str:
    """RSA_PKCS1v15 + base64 using the mini-program's built-in 2048-bit public key."""
    pub = serialization.load_der_public_key(base64.b64decode(WX_PUBKEY_B64))
    return base64.b64encode(pub.encrypt(text.encode("utf-8"), padding.PKCS1v15())).decode("ascii")


def wx_post_json(session: requests.Session, url: str, payload: dict) -> dict:
    resp = session.post(url, json=payload, headers=WX_HEADERS_JSON, timeout=25)
    try:
        return resp.json()
    except ValueError:
        return {"code": "parse_error", "raw": resp.text[:200]}


def wx_microhall_cookies(session: requests.Session, ticket: str) -> dict:
    """Follow serviceEntrance 302 hops manually to collect microHall session cookies."""
    cookies = {}
    url = WX_SERVICE_ENTRANCE
    params = {
        "ticket": ticket,
        "servicecode": WX_SERVICE_CODE,
        "ticketChannel": WX_SERVICE_CHANNEL,
    }
    for _ in range(4):
        if not url:
            break
        resp = session.get(url, params=params, headers=WX_HEADERS_FORM, allow_redirects=False, timeout=25)
        for key, morsel in resp.cookies.items():
            cookies[key] = morsel.value
        location = resp.headers.get("Location")
        if resp.status_code in (301, 302, 303, 307, 308) and location:
            url, params = location, None
            continue
        break
    return cookies


def fetch_by_openid(openid: str, mobile: str, total_gb_env: float | None) -> dict | None:
    """Query usage via WeChat mini-program openid (long-lived, no cookie/password needed)."""
    import urllib.parse

    session = requests.Session()
    token_resp = wx_post_json(session, WX_GET_TOKEN, {"openid": wx_encrypt(openid), "channel": "wxmini"})
    if token_resp.get("code") != "0000":
        print(f"[wx] getToken failed: {str(token_resp)[:200]}")
        return None
    token = urllib.parse.unquote(str(token_resp.get("data") or ""))
    blob = wx_encrypt(token + openid)

    overview_resp = wx_post_json(session, WX_SSPBIGBALL, {"openid": blob, "channel": "wxmini"})
    if overview_resp.get("code") != "0000":
        print(f"[wx] sspbigball failed: {str(overview_resp)[:200]}")
        return None
    overview = overview_resp.get("data") or {}
    flow_res = overview.get("flowResource") or {}
    print(f"[wx] overview flow={flow_res.get('flowPersent')} {flow_res.get('newUnit')}")

    used_gb = None
    total_gb = None
    remain_gb = None
    items = []
    main_item = "剩余通用流量"

    # Try the micro-hall detailed flow endpoint first (gives used/total/remain in GB).
    try:
        ticket_resp = wx_post_json(session, WX_GET_TICKET, {"openId": blob, "channel": "wxmini"})
        ticket = str(ticket_resp.get("data") or "") if ticket_resp.get("code") == "0000" else ""
        if ticket:
            cookies = wx_microhall_cookies(session, ticket)
            if cookies.get("microHallUser"):
                headers = dict(WX_HEADERS_FORM)
                headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
                form = {
                    "duanlianjieabc": "", "channelCode": "", "serviceType": "",
                    "saleChannel": "", "externalSources": "", "contactCode": "",
                    "ticket": ticket, "ticketPhone": "wx", "ticketChannel": WX_SERVICE_CHANNEL,
                    "language": "chinese",
                }
                resp = session.post(WX_MXX_FLOW, data=form, headers=headers, timeout=30)
                detail = resp.json()
                blocks = {
                    str(x.get("type", "")).lower(): x
                    for x in (detail.get("resources") or [])
                    if isinstance(x, dict)
                }
                flow_blk = blocks.get("flow") or {}
                def mb_to_gb(v):
                    try:
                        return round(float(v) / 1024, 2)
                    except (TypeError, ValueError):
                        return None
                used_gb = mb_to_gb(flow_blk.get("userResource"))
                remain_gb = mb_to_gb(flow_blk.get("remainResource"))
                if used_gb is not None and remain_gb is not None:
                    total_gb = round(used_gb + remain_gb, 2)
                for det in (flow_blk.get("details") or []):
                    if not isinstance(det, dict):
                        continue
                    items.append({
                        "name": det.get("addUpItemName") or "",
                        "used_gb": mb_to_gb(det.get("use")),
                        "remain_gb": mb_to_gb(det.get("remain")),
                        "total_gb": mb_to_gb(det.get("total")),
                    })
                main_item = detail.get("packageName") or "微信微厅余量明细"
                print(f"[wx] microhall flow: used={used_gb} remain={remain_gb} total={total_gb}")
    except Exception as exc:
        print(f"[wx] microhall detail unavailable: {type(exc).__name__}: {str(exc)[:120]}")

    # Fallback to the overview "big ball" remaining data.
    if remain_gb is None:
        try:
            remain_gb = float(flow_res.get("flowPersent"))
            unit = (flow_res.get("newUnit") or "GB").upper()
            if unit in ("MB", "M"):
                remain_gb = round(remain_gb / 1024, 2)
        except (TypeError, ValueError):
            remain_gb = None
        if total_gb_env is not None and remain_gb is not None:
            total_gb = total_gb_env
            used_gb = round(max(0.0, total_gb - remain_gb), 2)

    if remain_gb is None and used_gb is None:
        print("[wx] no flow numbers parsed")
        return None

    percent = round(used_gb / total_gb * 100, 1) if (used_gb is not None and total_gb) else None
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    return {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "mobile": mask_mobile(mobile),
        "main_item": main_item,
        "remain_gb": remain_gb,
        "total_gb": total_gb,
        "used_gb": used_gb,
        "percent": percent,
        "balance": {},
        "items": items,
        "channel": "wxmini",
    }


ECS_ACC = (
    "sGPt3BqyB6Z8STGQtqwLkkapYkz97jot5FVcLTq2IuxlXuBzS1vqZlKEe9Ac4QHJBkBAZYrKQKZyUhWatBMozAVYOL1Wd7sO"
    "/hXwCTggEcCFgpgaBytbG99HN3xavOGbeDtTZGV7eiBYSsQNhJ3wRvnvN2PKXFzBLhPa8i0j8Gs="
)
ECS_FLOW_URL = (
    "https://m.client.10010.com/servicequerybusiness/operationservice/"
    "queryOcsPackageFlowLeftContentRevisedInJune"
)
ECS_PROXY_URL = "https://networkapi.2t.hk/ocs_proxy/"
ECS_FORM_BASE = {
    "duanlianjieabc": "", "channelCode": "", "serviceType": "", "saleChannel": "",
    "externalSources": "", "contactCode": "", "ticket": "", "ticketPhone": "",
    "ticketChannel": "", "userNumber": "", "language": "chinese",
}

# ---- token_online channel (long-lived online token, no password / no SMS) ----
# Based on dengfhqqq/ChinaUnicomMonitor (ChinaUnicom_Token.py)
TOKEN_ONLINE_URL = "https://loginxhm.10010.com/mobileService/onLine.htm"
TOKEN_ONLINE_APP_ID = (
    "86b8be06f56ba55e9fa7dff134c6b16c62ca7f319da4a958dd0afa0bf9f36f1daa9922869a8d2313b6f2f"
    "9f3b57f2901f0021c4575e4b6949ae18b7f6761d465c12321788dcd980aa1a641789d1188bb"
)
TOKEN_ONLINE_VERSION = "iphone_c@11.0503"
TOKEN_ONLINE_DEVICE_CODE = "866265039370040"
TOKEN_ONLINE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_1_2 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Mobile/15E148 unicom{version:iphone_c@11.0503}"
)
TOKEN_ONLINE_FLOW_URL = (
    "https://m.client.10010.com/servicequerybusiness/operationservice/"
    "queryOcsPackageFlowLeftContentRevisedInJune"
)


def fetch_by_token_online(token: str, mobile: str, total_gb) -> dict | None:
    """Exchange a long-lived token_online for a session and query remaining data."""
    session = requests.Session()
    headers = {"User-Agent": TOKEN_ONLINE_UA, "Content-Type": "application/x-www-form-urlencoded"}
    form = {
        "token_online": token,
        "reqtime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "appId": TOKEN_ONLINE_APP_ID,
        "version": TOKEN_ONLINE_VERSION,
        "step": "bindlist",
        "isFirstInstall": 0,
        "deviceModel": "iPhone",
        "deviceCode": TOKEN_ONLINE_DEVICE_CODE,
    }
    try:
        r = session.post(TOKEN_ONLINE_URL, data=form, headers=headers, timeout=25)
        res = r.json()
        dsc = res.get("dsc") or res.get("msg") or ""
        try:
            dsc = dsc.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
        print(
            f"[token_online/login] HTTP {r.status_code}, code={res.get('code')}, "
            f"dsc={dsc}, keys={list(res.keys())[:12]}"
        )
        if str(res.get("code")) != "0":
            return None
    except Exception as e:
        print(f"[token_online/login] ERROR {type(e).__name__}: {str(e)[:120]}")
        return None

    h = {"User-Agent": TOKEN_ONLINE_UA, "Referer": "https://img.client.10010.com/"}
    try:
        r = session.post(TOKEN_ONLINE_FLOW_URL, headers=h, timeout=25)
        raw = r.text
        print(f"[token_online/flow] HTTP {r.status_code}, len={len(raw)}")
        items = parse_flow(raw)
        if items:
            return build_data(items, {}, total_gb, mobile, "token_online")
        print("[token_online/flow] snippet:", raw[:300])
        try:
            data = parse_proxy_usage(r.json(), mobile, total_gb)
            if data:
                data["channel"] = "token_online"
                return data
        except ValueError:
            pass
    except Exception as e:
        print(f"[token_online/flow] ERROR {type(e).__name__}: {str(e)[:120]}")
    return None


def fetch_by_ecs_token(ecs_token: str, mobile: str, total_gb) -> dict | None:
    """Query remaining data with a captured ecs_token only (no login -> no risk control)."""
    ua = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 "
        "(KHTML, like Gecko) Mobile/15E148 unicom{version:iphone_c@13.0100}"
    )
    base_h = {
        "User-Agent": ua,
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": "https://imgxx.client.10010.com",
        "Referer": "https://imgxx.client.10010.com/",
        "Accept": "*/*",
    }

    # Primary: public panel proxy (accepts ecs_token + ecs_acc, returns structured usage)
    try:
        r = requests.post(
            ECS_PROXY_URL,
            data=json.dumps({"ecs_token": ecs_token, "ecs_acc": ECS_ACC}),
            headers={"Content-Type": "text/plain;charset=UTF-8", "Accept": "application/json"},
            timeout=30,
        )
        j = r.json()
        print(f"[ecs_token/proxy] HTTP {r.status_code}, keys={list(j.keys())[:12]}")
        if j.get("ok") is not False:
            data = parse_proxy_usage(j, mobile, total_gb)
            if data:
                return data
        else:
            print(f"[ecs_token/proxy] {j.get('code')}: {j.get('msg')}")
    except Exception as e:
        print(f"[ecs_token/proxy] ERROR {type(e).__name__}: {str(e)[:120]}")

    # Fallback: direct H5 endpoint
    attempts = [
        ("cookie", dict(base_h, Cookie=f"ecs_token={ecs_token}"), dict(ECS_FORM_BASE, ecs_acc=ECS_ACC)),
        ("header", dict(base_h, ecs_token=ecs_token), dict(ECS_FORM_BASE, ecs_acc=ECS_ACC)),
        ("form", base_h, dict(ECS_FORM_BASE, ecs_token=ecs_token, ecs_acc=ECS_ACC)),
    ]
    for label, headers, form in attempts:
        try:
            r = requests.post(ECS_FLOW_URL, data=form, headers=headers, timeout=25)
            raw = r.text
            items = parse_flow(raw)
            print(f"[ecs_token/{label}] HTTP {r.status_code}, len={len(raw)}, items={len(items)}")
            if items:
                return build_data(items, {}, total_gb, mobile, "ecs_token/" + label)
            if len(raw) < 120:
                print(f"[ecs_token/{label}] resp={raw[:120]}")
        except Exception as e:
            print(f"[ecs_token/{label}] ERROR {type(e).__name__}: {str(e)[:120]}")
    return None


def parse_proxy_usage(j: dict, mobile: str, total_gb) -> dict | None:
    """Parse the Unicom usage panel JSON (MB values inside flowType=1 details)."""
    import datetime as _dt

    def num(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    # Collect candidate general-data (flowType == 1) detail records from known paths
    candidates = []
    for container in (j.get("resources"), j.get("shareData", {}).get("details"), j.get("details")):
        if not isinstance(container, list):
            continue
        for entry in container:
            details = entry.get("details") if isinstance(entry, dict) else None
            if isinstance(details, list):
                candidates.extend(d for d in details if isinstance(d, dict))
            elif isinstance(entry, dict) and ("remain" in entry or "use" in entry):
                candidates.append(entry)
    general = [d for d in candidates if str(d.get("flowType")) == "1"]
    picked = general[0] if general else None

    remain_mb = num(picked.get("remain")) if picked else None
    used_mb = num(picked.get("use")) if picked else None
    total_mb = num(picked.get("total")) if picked else None

    # Fallback to flowSumList / fresSumList (flowtype=1, values in MB)
    if remain_mb is None or used_mb is None:
        for key in ("flowSumList", "fresSumList"):
            for row in j.get(key, []) or []:
                if isinstance(row, dict) and str(row.get("flowtype")) == "1":
                    remain_mb = remain_mb if remain_mb is not None else num(row.get("xcanusevalue"))
                    used_mb = used_mb if used_mb is not None else num(row.get("xusedvalue"))
                    break

    def to_gb(v):
        return round(v / 1024, 2) if v is not None else None

    remain_gb, used_gb, total_gb_v = to_gb(remain_mb), to_gb(used_mb), to_gb(total_mb)
    # Cross-check with the panel's own GB summary
    can_use_all = num(j.get("canUseFlowAll"))
    if remain_gb is None and can_use_all is not None:
        remain_gb = round(can_use_all, 2)
    if total_gb_v is None and remain_gb is not None and used_gb is not None:
        total_gb_v = round(remain_gb + used_gb, 2)
    if total_gb is not None:
        total_gb_v = total_gb
    if used_gb is None and total_gb_v is not None and remain_gb is not None:
        used_gb = round(max(0.0, total_gb_v - remain_gb), 2)
    if remain_gb is None and total_gb_v is not None and used_gb is not None:
        remain_gb = round(max(0.0, total_gb_v - used_gb), 2)
    if remain_gb is None and used_gb is None:
        print("[ecs_token/proxy] raw snippet:", json.dumps(j, ensure_ascii=False)[:600])
        return None
    pct = num(picked.get("usedPercent")) if picked else None
    if pct is None and total_gb_v and used_gb is not None:
        pct = round(used_gb / total_gb_v * 100, 1)
    now = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8)))
    return {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "mobile": mask_mobile(mobile),
        "main_item": "通用流量（余量面板）",
        "remain_gb": remain_gb,
        "total_gb": total_gb_v,
        "used_gb": used_gb,
        "percent": pct,
        "items": [],
        "channel": "ecs_token/proxy",
    }


def build_data(items: list, balance: dict, total_gb, mobile: str, channel: str) -> dict:
    preferred = [x for x in items if any(k in x["name"] for k in ("套内国内流量", "通用", "国内流量"))]
    pool = preferred or items
    main_item = max(pool, key=lambda x: (x["total_gb"] or 0, x["remain_gb"] or 0))
    remain_gb = main_item["remain_gb"]
    if total_gb is None:
        total_gb = main_item["total_gb"]
    used_gb = main_item["used_gb"]
    if used_gb is None and total_gb is not None and remain_gb is not None:
        used_gb = round(max(0.0, total_gb - remain_gb), 2)
    percent = round(used_gb / total_gb * 100, 1) if total_gb and used_gb is not None else None
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    return {
        "updated_at": now.strftime("%Y-%m-%d %H:%M"),
        "mobile": mask_mobile(mobile),
        "main_item": main_item["name"],
        "remain_gb": remain_gb,
        "total_gb": total_gb,
        "used_gb": used_gb,
        "percent": percent,
        "balance": balance,
        "items": items,
        "channel": channel,
    }


def main() -> int:
    mobile = os.environ.get("UNICOM_MOBILE", "").strip()
    password = os.environ.get("UNICOM_PASSWORD", "").strip()
    app_id = os.environ.get("UNICOM_APP_ID", "").strip() or DEFAULT_APP_ID
    total_gb_env = os.environ.get("UNICOM_TOTAL_GB", "").strip()
    total_gb = float(total_gb_env) if total_gb_env else None

    cookie = os.environ.get("UNICOM_COOKIE", "").strip()
    openid = os.environ.get("UNICOM_OPENID", "").strip()
    ecs_token = os.environ.get("UNICOM_ECS_TOKEN", "").strip()
    token_online = os.environ.get("UNICOM_TOKEN_ONLINE", "").strip()

    if not (token_online or ecs_token or openid or cookie or password):
        print("ERROR: One of UNICOM_TOKEN_ONLINE, UNICOM_ECS_TOKEN, UNICOM_OPENID, UNICOM_COOKIE or UNICOM_PASSWORD is required.")
        return 1

    if token_online:
        print("[auth] using long-lived token_online (no password / no SMS)")
        data = fetch_by_token_online(token_online, mobile, total_gb)
        if data:
            return write_output(data)
        print("[auth] token_online failed, falling back to next credential")

    if ecs_token:
        print("[auth] using captured ecs_token (no login, no risk control)")
        data = fetch_by_ecs_token(ecs_token, mobile, total_gb)
        if not data:
            print("ERROR: ecs_token query failed (token may be expired). Re-capture UNICOM_ECS_TOKEN.")
            return 5
        return write_output(data)

    if openid:
        print("[auth] using WeChat mini-program openid (no cookie / password needed)")
        data = fetch_by_openid(openid, mobile, total_gb)
        if not data:
            print("ERROR: WeChat mini-program query failed. Check UNICOM_OPENID.")
            return 4
        return write_output(data)

    if not re.fullmatch(r"1\d{10}", mobile):
        print("ERROR: UNICOM_MOBILE (11 digits) is required for cookie/password mode.")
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
        "channel": "client",
    }
    return write_output(data)


def write_output(data: dict) -> int:
    """Write usage.json and the Widgy-friendly two-line usage.txt."""
    used_gb, total_gb, remain_gb = data.get("used_gb"), data.get("total_gb"), data.get("remain_gb")
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    if remain_gb is None and used_gb is not None and total_gb is not None:
        remain_gb = round(max(0.0, total_gb - used_gb), 2)
    lines = []
    if remain_gb is not None:
        lines.append(f"本月流量剩余 {remain_gb:g} GB")
        if total_gb is not None:
            lines.append(f"共 {total_gb:g} GB")
        else:
            lines.append(f"更新 {now.strftime('%m-%d %H:%M')}")
    else:
        lines.append("流量查询成功但无法解析数值，请查看 usage.json")
    usage_txt = "\n".join(lines) + "\n"
    data["line1"] = lines[0] if len(lines) > 0 else ""
    data["line2"] = lines[1] if len(lines) > 1 else ""
    data["updated_at"] = now.strftime("%Y-%m-%d %H:%M")

    root = Path(__file__).resolve().parent
    (root / "usage.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "usage.txt").write_text(usage_txt, encoding="utf-8")
    print("[output]", usage_txt.strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
