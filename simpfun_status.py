#!/usr/bin/env python3
"""Simpfun server status checker and power helper.

Configuration is read from environment variables so this project can be safely
published without hard-coded account tokens or server IDs.

Required:
    SIMPFUN_AUTHORIZATION    Authorization header value copied from DevTools

Choose one URL configuration style:
    SIMPFUN_INSTANCE_ID      Instance ID, used to build Simpfun API URLs

Or advanced/manual:
    SIMPFUN_DETAIL_URL       Full /detail API URL
    SIMPFUN_POWER_URL        Base /power API URL, without ?action=...
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


# ==========================
# Config: environment values
# ==========================

API_BASE_URL = os.environ.get("SIMPFUN_API_BASE_URL", "https://api.simpfun.cn/api")
INSTANCE_ID = os.environ.get("SIMPFUN_INSTANCE_ID", "").strip()

DETAIL_URL = os.environ.get("SIMPFUN_DETAIL_URL", "").strip()
POWER_URL = os.environ.get("SIMPFUN_POWER_URL", "").strip()
AUTHORIZATION = os.environ.get("SIMPFUN_AUTHORIZATION", "").strip()

ORIGIN = os.environ.get("SIMPFUN_ORIGIN", "https://simpfun.cn").strip()
REFERER = os.environ.get("SIMPFUN_REFERER", "https://simpfun.cn/").strip()


STATUS_MAP = {
    "running": "正在运行",
    "stopped": "已关服",
    "starting": "启动中",
    "stopping": "关闭中",
}

POWER_ACTION_MAP = {
    "kill": "强制关机",
    "restart": "重启",
    "start": "开机",
    "stop": "关机",
}


def require_config(name: str, value: str | None) -> str:
    if not value or not value.strip():
        raise RuntimeError(f"请先设置环境变量 {name}")
    return value.strip()


def build_api_url(path: str) -> str:
    instance_id = require_config("SIMPFUN_INSTANCE_ID", INSTANCE_ID)
    return f"{API_BASE_URL.rstrip('/')}/ins/{instance_id}/{path.lstrip('/')}"


def detail_url() -> str:
    if DETAIL_URL:
        return DETAIL_URL
    return build_api_url("detail")


def power_url() -> str:
    if POWER_URL:
        return POWER_URL
    return build_api_url("power")


def fetch_json(url: str, authorization: str) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": authorization,
            "Content-Type": "application/x-www-form-urlencoded",
            "Origin": ORIGIN,
            "Referer": REFERER,
            "User-Agent": "Mozilla/5.0",
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=15) as response:
            body = response.read().decode("utf-8")
    except HTTPError as error:
        error_body = error.read().decode("utf-8", errors="replace")[:500]
        if error.code == 401:
            raise RuntimeError(
                "请求失败：HTTP 401 未登录。请重新复制当前浏览器 detail 请求里的最新 Authorization，"
                "确认只复制 Authorization 后面的值，不要复制字段名。\n"
                f"{error_body}"
            ) from error
        raise RuntimeError(f"请求失败：HTTP {error.code}\n{error_body}") from error
    except URLError as error:
        raise RuntimeError(f"请求失败：{error.reason}") from error

    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"响应不是 JSON：{body[:500]}") from error

    if not isinstance(parsed, dict):
        raise RuntimeError("接口响应格式异常：顶层不是对象")

    return parsed


def call_api(url: str) -> dict[str, Any]:
    authorization = require_config("SIMPFUN_AUTHORIZATION", AUTHORIZATION)
    return fetch_json(url, authorization)


def get_server_status() -> dict[str, Any]:
    payload = call_api(detail_url())
    if payload.get("code") != 200:
        preview = json.dumps(payload, ensure_ascii=False)[:500]
        raise RuntimeError(f"接口返回异常：{preview}")

    server = payload.get("data")
    if not isinstance(server, dict):
        raise RuntimeError("接口响应格式异常：data 不是对象")

    allocation = server.get("default_allocation")
    if not isinstance(allocation, dict):
        allocation = {}

    utilization = server.get("utilization")
    if not isinstance(utilization, dict):
        utilization = {}

    status = server.get("status", "unknown")
    if not isinstance(status, str):
        status = "unknown"

    return {
        "id": server.get("id"),
        "name": server.get("name"),
        "status": status,
        "status_text": STATUS_MAP.get(status, f"未知状态：{status}"),
        "have_task": server.get("have_task"),
        "ip": allocation.get("ip"),
        "port": allocation.get("port"),
        "uptime": utilization.get("uptime"),
    }


def call_power_action(action: str) -> dict[str, Any]:
    url = power_url()
    if action not in POWER_ACTION_MAP:
        allowed = ", ".join(sorted(POWER_ACTION_MAP))
        raise RuntimeError(f"不支持的电源操作：{action}，当前支持：{allowed}")

    separator = "&" if "?" in url else "?"
    payload = call_api(f"{url}{separator}action={action}")
    if payload.get("code") != 200:
        preview = json.dumps(payload, ensure_ascii=False)[:500]
        raise RuntimeError(f"{POWER_ACTION_MAP[action]}请求返回异常：{preview}")
    return payload


def print_status() -> None:
    result = get_server_status()

    print(f"服务器：{result['name']} #{result['id']}")
    print(f"状态：{result['status']} / {result['status_text']}")
    print(f"任务中：{result['have_task']}")
    print(f"地址：{result['ip']}:{result['port']}")

    uptime = result["uptime"]
    if isinstance(uptime, int | float):
        print(f"运行时间：{uptime:.1f} 秒")


def print_usage() -> None:
    print("用法：")
    print("  python3 simpfun_status.py          # 查询状态")
    print("  python3 simpfun_status.py status   # 查询状态")
    print("  python3 simpfun_status.py start    # 开机")
    print("  python3 simpfun_status.py stop     # 正常关机")
    print("  python3 simpfun_status.py restart  # 重启服务器")
    print("  python3 simpfun_status.py kill     # 强制关机")


def main() -> int:
    command = sys.argv[1].strip().lower() if len(sys.argv) > 1 else "status"

    try:
        if command in {"status", "check"}:
            print_status()
        elif command in POWER_ACTION_MAP:
            payload = call_power_action(command)
            print(f"{POWER_ACTION_MAP[command]}请求已发送：{json.dumps(payload, ensure_ascii=False)}")
        elif command in {"-h", "--help", "help"}:
            print_usage()
        else:
            print_usage()
            print(f"未知命令：{command}", file=sys.stderr)
            return 2
    except Exception as error:
        print(f"执行失败：{error}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
