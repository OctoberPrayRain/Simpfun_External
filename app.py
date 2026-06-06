#!/usr/bin/env python3
"""Tiny web control panel for the Simpfun server helper.

Run:
    python3 app.py

Optional protection before exposing it on a domain:
    SIMPFUN_WEB_TOKEN='change-this-password' python3 app.py
"""

from __future__ import annotations

import json
import os
import sys
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
HELPER_DIR = BASE_DIR

if str(HELPER_DIR) not in sys.path:
    sys.path.insert(0, str(HELPER_DIR))

import simpfun_status  # noqa: E402


HOST = os.environ.get("SIMPFUN_WEB_HOST", "127.0.0.1")
PORT = int(os.environ.get("SIMPFUN_WEB_PORT", "8080"))
PANEL_TOKEN = os.environ.get("SIMPFUN_WEB_TOKEN", "").strip()


ALLOWED_ACTIONS_BY_STATUS = {
    "running": {"kill", "restart", "stop"},
    "starting": {"kill"},
    "stopping": {"kill"},
    "stopped": {"start"},
}


def allowed_actions_for_status(status: str) -> set[str]:
    if status == "running":
        return ALLOWED_ACTIONS_BY_STATUS["running"]
    if status == "starting":
        return ALLOWED_ACTIONS_BY_STATUS["starting"]
    if status == "stopping":
        return ALLOWED_ACTIONS_BY_STATUS["stopping"]
    return ALLOWED_ACTIONS_BY_STATUS["stopped"]


def json_bytes(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class SimpfunWebHandler(SimpleHTTPRequestHandler):
    server_version = "SimpfunWeb/1.0"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def do_GET(self) -> None:
        if self.path == "/api/status":
            self.handle_status()
            return
        if self.path == "/api/actions":
            self.handle_actions()
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path == "/api/power":
            self.handle_power()
            return
        self.send_json({"ok": False, "error": "接口不存在"}, HTTPStatus.NOT_FOUND)

    def handle_status(self) -> None:
        if not self.require_panel_token():
            return

        try:
            status = simpfun_status.get_server_status()
        except Exception as error:
            self.send_json({"ok": False, "error": str(error)}, HTTPStatus.BAD_GATEWAY)
            return

        self.send_json({"ok": True, "data": status})

    def handle_actions(self) -> None:
        self.send_json(
            {
                "ok": True,
                "authRequired": bool(PANEL_TOKEN),
                "actions": simpfun_status.POWER_ACTION_MAP,
                "rules": {
                    "running": sorted(ALLOWED_ACTIONS_BY_STATUS["running"]),
                    "starting": sorted(ALLOWED_ACTIONS_BY_STATUS["starting"]),
                    "stopping": sorted(ALLOWED_ACTIONS_BY_STATUS["stopping"]),
                    "notRunning": sorted(ALLOWED_ACTIONS_BY_STATUS["stopped"]),
                },
            }
        )

    def handle_power(self) -> None:
        if not self.require_panel_token():
            return

        content_length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(content_length).decode("utf-8") if content_length else "{}"

        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            self.send_json({"ok": False, "error": "请求体不是 JSON"}, HTTPStatus.BAD_REQUEST)
            return

        action = payload.get("action")
        if not isinstance(action, str):
            self.send_json({"ok": False, "error": "缺少 action"}, HTTPStatus.BAD_REQUEST)
            return

        action = action.strip().lower()
        if action not in simpfun_status.POWER_ACTION_MAP:
            allowed = ", ".join(sorted(simpfun_status.POWER_ACTION_MAP))
            self.send_json({"ok": False, "error": f"不支持的操作：{action}，支持：{allowed}"}, HTTPStatus.BAD_REQUEST)
            return

        try:
            current_status = simpfun_status.get_server_status()
            status_name = current_status.get("status")
            if not isinstance(status_name, str):
                status_name = "unknown"
            allowed_actions = allowed_actions_for_status(status_name)
            if action not in allowed_actions:
                allowed_text = ", ".join(sorted(allowed_actions))
                status_text = current_status.get("status_text", status_name)
                self.send_json(
                    {
                        "ok": False,
                        "error": f"当前状态 {status_name} / {status_text} 不允许执行 {action}，只允许：{allowed_text}",
                        "status": current_status,
                        "allowedActions": sorted(allowed_actions),
                    },
                    HTTPStatus.CONFLICT,
                )
                return
            result = simpfun_status.call_power_action(action)
        except Exception as error:
            self.send_json({"ok": False, "error": str(error)}, HTTPStatus.BAD_GATEWAY)
            return

        self.send_json(
            {
                "ok": True,
                "action": action,
                "actionText": simpfun_status.POWER_ACTION_MAP[action],
                "statusBeforeAction": current_status,
                "result": result,
            }
        )

    def require_panel_token(self) -> bool:
        if not PANEL_TOKEN:
            return True

        token = self.headers.get("X-Panel-Token", "").strip()
        if token == PANEL_TOKEN:
            return True

        self.send_json({"ok": False, "error": "面板口令错误或缺失"}, HTTPStatus.UNAUTHORIZED)
        return False

    def send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    if not STATIC_DIR.exists():
        raise RuntimeError(f"静态文件目录不存在：{STATIC_DIR}")

    server = ThreadingHTTPServer((HOST, PORT), SimpfunWebHandler)
    print(f"Simpfun 控制面板已启动：http://{HOST}:{PORT}")
    if PANEL_TOKEN:
        print("已启用 SIMPFUN_WEB_TOKEN 面板口令保护。")
    else:
        print("警告：未设置 SIMPFUN_WEB_TOKEN。挂到公网域名前建议先设置口令。")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
