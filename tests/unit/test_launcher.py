"""根目录启动器 `run.py`（标准库实现，三平台共用）的纯逻辑部分。"""

from __future__ import annotations

import runpy
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
launcher = runpy.run_path(str(ROOT / "run.py"))


def test_venv_python_path_per_platform(tmp_path: Path) -> None:
    assert launcher["venv_python"](tmp_path, windows=True) == tmp_path / "Scripts" / "python.exe"
    assert launcher["venv_python"](tmp_path, windows=False) == tmp_path / "bin" / "python"


def test_nix_library_dirs(tmp_path: Path) -> None:
    lib = tmp_path / "abc-gcc-14.2.0-lib" / "lib"
    lib.mkdir(parents=True)
    (lib / "libstdc++.so.6").touch()
    (lib / "libgcc_s.so.1").touch()
    fhs = tmp_path / "zzz-fhsenv-zlib-1.3" / "lib"  # fhsenv 里的库不能用
    fhs.mkdir(parents=True)
    (fhs / "libz.so.1").touch()
    found = launcher["nix_library_dirs"](tmp_path)
    if launcher["sys"].platform.startswith("linux"):
        assert found == [str(lib)]
    else:
        assert found == []


def _serve(status: int, headers: dict[str, str], body: bytes) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server 的约定名
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.parametrize(
    ("status", "headers", "body", "expected"),
    [
        (401, {"WWW-Authenticate": 'Basic realm="dbchat", charset="UTF-8"'}, b"{}", True),
        (503, {}, "请先配置 AUTH_ADMIN_TOKEN".encode(), True),
        (200, {}, b'{"status":"ok","llm_available":false}', True),
        (401, {"WWW-Authenticate": 'Basic realm="router"'}, b"", False),
        (200, {}, b"<html>other app</html>", False),
    ],
)
def test_is_dbchat_recognises_only_dbchat(
    status: int, headers: dict[str, str], body: bytes, expected: bool
) -> None:
    """端口被占用时只停掉旧的 dbchat，别的程序一律不碰。"""
    server = _serve(status, headers, body)
    try:
        port = server.server_address[1]
        assert launcher["port_in_use"](port)
        assert launcher["is_dbchat"](port) is expected
    finally:
        server.shutdown()
        server.server_close()


def test_parse_args_defaults_to_server() -> None:
    args = launcher["parse_args"]([])
    assert args.command is None and args.port is None
    args = launcher["parse_args"](["--port", "8010"])
    assert args.port == 8010
    assert launcher["parse_args"](["setup", "--rebuild-web"]).rebuild_web
