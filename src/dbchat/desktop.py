"""Private desktop engine. No .env, fixed port, or manually managed login needed."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from dbchat import preferences
from dbchat.app import create_app
from dbchat.config import Settings, configure_runtime


def desktop_settings(data_dir: Path, web_dir: Path, token: str) -> Settings:
    if len(token) < 32:
        raise ValueError("桌面会话凭据无效")
    data_dir = data_dir.resolve()
    # Pass every field explicitly: desktop settings must not inherit server env secrets.
    values = {key: field.default for key, field in Settings.model_fields.items()}
    values.update(
        db_name="",
        db_user="",
        rag_doc_path=data_dir / "knowledge.md",
        rag_structure_doc_path=data_dir / "structure.md",
    )
    values.update(preferences.load(data_dir / "preferences.json"))
    values.update(
        var_dir=data_dir,
        web_dist_dir=web_dir.resolve(),
        desktop_mode=True,
        host="127.0.0.1",
        port=0,
        debug=False,
        auth_admin_token=token,
        auth_user_token="",
    )
    return Settings(_env_file=None, **values)


#: 收到退出请求后给 uvicorn 收尾的时间；超时强制退出，绝不留下孤儿进程。
GRACEFUL_EXIT_S = 8.0


def _watch_parent(loop: asyncio.AbstractEventLoop, server: uvicorn.Server) -> None:
    """桌面主进程持有 stdin：它关闭 stdin（正常退出）或崩溃时，这里读到 EOF。

    请 uvicorn 优雅退出（跑完 lifespan，SQLite 正常关闭），三个平台行为一致 ——
    Windows 上没有 SIGTERM，向自己发信号等于 TerminateProcess，什么都来不及收尾。
    """
    with contextlib.suppress(OSError, ValueError):
        sys.stdin.buffer.read()
    loop.call_soon_threadsafe(setattr, server, "should_exit", True)
    killer = threading.Timer(GRACEFUL_EXIT_S, os._exit, args=(0,))
    killer.daemon = True
    killer.start()


async def serve(settings: Settings, *, watch_stdin: bool = False) -> None:
    configure_runtime(settings)
    app = create_app(settings)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    if watch_stdin:
        loop = asyncio.get_running_loop()
        threading.Thread(target=_watch_parent, args=(loop, server), daemon=True).start()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        sock.setblocking(False)
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started:
            if task.done():
                await task
                raise RuntimeError("本地引擎启动失败")
            await asyncio.sleep(0.02)
        print(json.dumps({"event": "ready", "port": sock.getsockname()[1]}), flush=True)
        await task


def main() -> None:
    parser = argparse.ArgumentParser(description="dbchat 桌面引擎（由桌面应用管理）")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--web-dir", type=Path, required=True)
    args = parser.parse_args()
    token = os.environ.pop("DBCHAT_DESKTOP_TOKEN", "")
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)

    # The main process owns stdin. If it closes it or crashes, shut down gracefully.
    asyncio.run(serve(desktop_settings(args.data_dir, args.web_dir, token), watch_stdin=True))


if __name__ == "__main__":
    main()
