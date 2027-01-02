import socket

from exe_packaging.entry import (
    browser_url,
    find_free_port,
    main,
    open_browser_when_ready,
    should_open_browser,
)


def test_find_free_port_returns_preferred_or_none_when_busy():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    port = s.getsockname()[1]
    try:
        assert find_free_port("127.0.0.1", port, attempts=1) is None
        assert find_free_port("127.0.0.1", port, attempts=3) != port
    finally:
        s.close()


def test_find_free_port_does_not_overflow_at_highest_port(monkeypatch):
    class Busy:
        def bind(self, address):
            assert address[1] <= 65535
            raise OSError("busy")

        def close(self):
            pass

    monkeypatch.setattr(socket, "socket", lambda *args: Busy())
    assert find_free_port("127.0.0.1", 65535) is None


def test_browser_url_and_should_open_browser(monkeypatch):
    assert browser_url(8123) == "http://127.0.0.1:8123"
    monkeypatch.delenv("FINANCE_ASSISTANT_NO_BROWSER", raising=False)
    assert should_open_browser(False, True) is True
    assert should_open_browser(True, True) is False
    assert should_open_browser(False, False) is False
    monkeypatch.setenv("FINANCE_ASSISTANT_NO_BROWSER", "1")
    assert should_open_browser(False, True) is False


def test_open_browser_when_ready_calls_webbrowser(monkeypatch):
    seen = []
    monkeypatch.setattr("exe_packaging.entry.webbrowser.open", lambda url: seen.append(url))
    timer = open_browser_when_ready("http://127.0.0.1:8123", delay=0.01)
    timer.join(timeout=1)
    assert seen == ["http://127.0.0.1:8123"]


def test_main_uses_free_port_and_opens_browser(monkeypatch, tmp_path):
    monkeypatch.setattr("exe_packaging.entry.get_app_root", lambda: tmp_path)
    monkeypatch.setattr("exe_packaging.entry.ensure_user_layout", lambda root: None)

    class S:
        mobile_enabled = True
        mobile_host = "0.0.0.0"
        mobile_port = 8000

        def model_copy(self, *, update):
            self.mobile_port = update["mobile_port"]
            return self

    settings = S()
    captured = {}
    monkeypatch.setattr("exe_packaging.entry.load_settings", lambda root: settings)
    monkeypatch.setattr("exe_packaging.entry.find_free_port", lambda host, port: 8123)
    monkeypatch.setattr("exe_packaging.entry.create_app", lambda s: captured.setdefault("app", object()))
    monkeypatch.setattr("exe_packaging.entry.should_open_browser", lambda *a, **k: True)
    monkeypatch.setattr("exe_packaging.entry.open_browser_when_ready", lambda url: captured.setdefault("url", url))
    monkeypatch.setattr(
        "exe_packaging.entry.uvicorn.run",
        lambda app, host, port, log_level="info": captured.update(host=host, port=port),
    )
    assert main([]) == 0
    assert captured["url"] == "http://127.0.0.1:8123"
    assert captured["host"] == "0.0.0.0" and captured["port"] == 8123
    assert settings.mobile_port == 8123


def test_main_returns_1_when_no_port(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("exe_packaging.entry.get_app_root", lambda: tmp_path)
    monkeypatch.setattr("exe_packaging.entry.ensure_user_layout", lambda root: None)

    class S:
        mobile_enabled = False
        mobile_host = "127.0.0.1"
        mobile_port = 8000

        def model_copy(self, *, update):
            return self

    monkeypatch.setattr("exe_packaging.entry.load_settings", lambda root: S())
    monkeypatch.setattr("exe_packaging.entry.find_free_port", lambda host, port: None)
    assert main([]) == 1
    captured = capsys.readouterr()
    assert "端口" in captured.err or "端口" in captured.out
