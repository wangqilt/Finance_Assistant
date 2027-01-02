from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import traceback
import webbrowser

import uvicorn

from backend.main import create_app
from backend.paths import ensure_user_layout, get_app_root, is_frozen
from backend.config import load_settings


def find_free_port(host: str, preferred: int, attempts: int = 11) -> int | None:
    for port in range(preferred, min(65536, preferred + attempts)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, port))
        except OSError:
            sock.close()
            continue
        sock.close()
        return port
    return None


def browser_url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def should_open_browser(no_browser: bool, frozen: bool) -> bool:
    if no_browser:
        return False
    if os.environ.get("FINANCE_ASSISTANT_NO_BROWSER", "").strip():
        return False
    return bool(frozen)


def open_browser_when_ready(url: str, delay: float = 1.5) -> threading.Timer:
    timer = threading.Timer(delay, lambda: webbrowser.open(url))
    timer.daemon = True
    timer.start()
    return timer


def _safe_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _safe_console()
    parser = argparse.ArgumentParser(prog="FinanceAssistant")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    args = parser.parse_args(argv)

    try:
        root = get_app_root()
        ensure_user_layout(root)
        settings = load_settings(root)
        host = settings.mobile_host if settings.mobile_enabled else "127.0.0.1"
        port = find_free_port(host, settings.mobile_port)
        if port is None:
            last = min(settings.mobile_port + 10, 65535)
            print(f"没有可用端口（{settings.mobile_port}–{last}），请关闭占用端口的程序后重试", file=sys.stderr)
            return 1
        settings = settings.model_copy(update={"mobile_port": port})
        app = create_app(settings)
        if should_open_browser(args.no_browser, is_frozen()):
            open_browser_when_ready(browser_url(port))
        uvicorn.run(app, host=host, port=port, log_level="info")
        return 0
    except Exception as exc:
        traceback.print_exc()
        print(f"启动失败: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
