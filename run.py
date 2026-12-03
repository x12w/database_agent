#!/usr/bin/env python3
"""数问DataMind 启动器 —— Windows / macOS / Linux 共用一份逻辑。

    python run.py                 # 准备环境并启动 Web 服务（默认 http://localhost:8000）
    python run.py --port 8010     # 换端口（也可用环境变量 PORT）
    python run.py desktop         # 准备环境并启动桌面应用（Electron）
    python run.py setup           # 只准备环境（虚拟环境、依赖、前端构建），不启动

平台入口只是薄包装：Linux / macOS 用 `./run.sh`、`./run-desktop.sh`，
Windows 用 `run.cmd`、`run-desktop.cmd`（双击或在终端里运行）。

只用标准库，能被任意 Python 3.8+（或 `uv run`）执行；项目本身跑在 `venv/` 里的
Python 3.13 上（dmPython 只发布了 cp313 的 ABI 安装包，换版本会让达梦支持消失）。
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import NoReturn

ROOT = Path(__file__).resolve().parent
VENV = ROOT / "venv"
PYTHON_PIN = "3.13"
STAMP = VENV / ".dbchat-install"
IS_WINDOWS = os.name == "nt"


# --------------------------------------------------------------------- 输出
def say(tag: str, message: str) -> None:
    print(f"[{tag}] {message}", flush=True)


def fail(message: str) -> NoReturn:
    print(f"[错误] {message}", file=sys.stderr, flush=True)
    raise SystemExit(1)


def run(command: list[str], **kwargs) -> None:
    """运行命令；失败时带上命令行退出（不打印环境变量，里面可能有密钥）。"""
    try:
        subprocess.run(command, check=True, **kwargs)
    except FileNotFoundError:
        fail(f"找不到命令：{command[0]}")
    except subprocess.CalledProcessError as exc:
        fail(f"命令失败（退出码 {exc.returncode}）：{' '.join(command)}")


# --------------------------------------------------------------- 虚拟环境
def venv_python(venv: Path = VENV, windows: bool = IS_WINDOWS) -> Path:
    """虚拟环境里的解释器路径（Windows 是 Scripts\\python.exe）。"""
    return venv / "Scripts" / "python.exe" if windows else venv / "bin" / "python"


def python_version(python: Path) -> str | None:
    try:
        out = subprocess.run(
            [str(python), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def find_python_pin() -> list[str | None]:
    """没有 uv 时找一个 Python 3.13 来建虚拟环境。"""
    if (
        IS_WINDOWS
        and shutil.which("py")
        and python_version_cmd(["py", f"-{PYTHON_PIN}"]) == PYTHON_PIN
    ):
        return ["py", f"-{PYTHON_PIN}"]
    for name in (f"python{PYTHON_PIN}", "python3", "python"):
        exe = shutil.which(name)
        if exe and python_version_cmd([exe]) == PYTHON_PIN:
            return [exe]
    if sys.version_info[:2] == tuple(int(p) for p in PYTHON_PIN.split(".")):
        return [sys.executable]
    return None


def python_version_cmd(prefix: list[str]) -> str | None:
    try:
        out = subprocess.run(
            [*prefix, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def ensure_venv() -> Path:
    python = venv_python()
    if not python.exists():
        say("env", f"创建虚拟环境（Python {PYTHON_PIN}）...")
        shutil.rmtree(VENV, ignore_errors=True)  # 半拉子目录留着只会一直报同一个错
        uv = shutil.which("uv")
        if uv:
            run([uv, "venv", "--python", PYTHON_PIN, str(VENV)])
        else:
            base = find_python_pin()
            if base is None:
                fail(
                    f"找不到 Python {PYTHON_PIN}。推荐安装 uv（https://docs.astral.sh/uv/），"
                    f"它会自动下载 Python {PYTHON_PIN}；或者手动安装 Python {PYTHON_PIN}。"
                )
            run([*base, "-m", "venv", str(VENV)])
    found = python_version(python)
    if found != PYTHON_PIN:
        fail(
            f"{VENV.name} 里的 Python 是 {found or '未知版本'}，需要 {PYTHON_PIN}"
            "（dmPython 只发布了 cp313 的安装包）。请删除 venv 目录后重新运行。"
        )
    return python


def install_fingerprint() -> str:
    digest = hashlib.sha256((ROOT / "pyproject.toml").read_bytes())
    digest.update(f"{sys.platform}-{PYTHON_PIN}".encode())
    return digest.hexdigest()


def ensure_dependencies(python: Path, force: bool = False) -> None:
    """依赖随 pyproject.toml 变化重装；没变就跳过（启动快很多）。"""
    fingerprint = install_fingerprint()
    if not force and STAMP.is_file() and STAMP.read_text(encoding="utf-8").strip() == fingerprint:
        return
    say("env", "安装依赖（首次会下载较多文件，请耐心等待）...")
    uv = shutil.which("uv")
    if uv:
        run([uv, "pip", "install", "-q", "--python", str(python), "-e", ".[dev]"], cwd=ROOT)
    else:
        run([str(python), "-m", "pip", "install", "-q", "--upgrade", "pip"], cwd=ROOT)
        run([str(python), "-m", "pip", "install", "-q", "-e", ".[dev]"], cwd=ROOT)
    STAMP.write_text(fingerprint, encoding="utf-8")


# --------------------------------------------------------------------- 前端
def npm() -> str | None:
    # Windows 上是 npm.cmd：必须用 which 拿到完整路径，裸名 "npm" 起不来。
    return shutil.which("npm")


def build_web(always: bool = False) -> None:
    if not always and (ROOT / "web" / "dist" / "index.html").is_file():
        return
    npm_cmd = npm()
    if npm_cmd is None:
        say("web", "警告：没有 npm，跳过前端构建。")
        say("web", "服务仍可启动，/ 会返回『前端尚未构建』的提示页，/api/* 正常。")
        return
    web = ROOT / "web"
    if not (web / "node_modules").is_dir():
        say("web", "安装前端依赖（npm ci）...")
        run([npm_cmd, "ci", "--no-audit", "--no-fund"], cwd=web)
    say("web", "构建前端（npm run build）...")
    run([npm_cmd, "run", "build"], cwd=web)


# ------------------------------------------------------------ NixOS 动态库
NIX_LIBRARIES = (
    ("libstdc++.so.6", "-gcc-*-lib"),
    ("libgcc_s.so.1", "-gcc-*-lib"),
    ("libz.so.1", "-zlib-*"),
    ("libglib-2.0.so.0", "-glib-*"),
)


def nix_library_dirs(store: Path = Path("/nix/store")) -> list[str]:
    """pip 装的 numpy / matplotlib / torch 在 NixOS 上找不到系统库，补上它们的目录。"""
    if not sys.platform.startswith("linux") or not store.is_dir():
        return []
    found: list[str] = []
    for soname, pattern in NIX_LIBRARIES:
        matches = sorted(
            p for p in store.glob(f"*{pattern}/lib/{soname}") if "fhsenv" not in str(p)
        )
        if matches:
            directory = str(matches[-1].parent)
            if directory not in found:
                found.append(directory)
    return found


def runtime_env() -> dict[str, str]:
    env = dict(os.environ)
    # 无论控制台代码页是什么，子进程读写文件、打印中文都按 UTF-8。
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    nix = nix_library_dirs()
    if nix:
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = os.pathsep.join([*nix, *([existing] if existing else [])])
        say("nix", "已把系统库路径加入 LD_LIBRARY_PATH")
    return env


# ---------------------------------------------------------------------- .env
def ensure_dotenv() -> None:
    target = ROOT / ".env"
    if target.exists():
        return
    template = ROOT / ".env.example"
    print()
    say("env", "未找到 .env，正在从模板创建...")
    if template.is_file():
        shutil.copyfile(template, target)
    say("env", "服务会以受限模式启动（没有模型 key 时只能回答结构类问题）。")
    say("env", "请编辑 .env 配置模型服务、访问令牌与默认数据库。")
    print()


# ---------------------------------------------------------------------- 端口
def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def is_dbchat(port: int) -> bool:
    """端口上是不是一个（旧的）dbchat：未登录访问会得到 dbchat 的认证质询。"""
    request = urllib.request.Request(f"http://127.0.0.1:{port}/api/health")
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            body = response.read(4096).decode("utf-8", "replace")
            return "llm_available" in body
    except urllib.error.HTTPError as exc:
        challenge = exc.headers.get("WWW-Authenticate", "")
        body = exc.read(4096).decode("utf-8", "replace")
        return 'realm="dbchat"' in challenge or "AUTH_ADMIN_TOKEN" in body
    except (OSError, ValueError):
        return False


def listening_pids(port: int) -> list[int]:
    """找监听该端口的进程号（尽力而为：找不到就返回空表）。"""
    pids: set[int] = set()
    try:
        if IS_WINDOWS:
            out = subprocess.run(
                ["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10
            ).stdout
            for line in out.splitlines():
                parts = line.split()
                if (
                    len(parts) >= 5
                    and parts[3].upper() == "LISTENING"
                    and parts[1].endswith(f":{port}")
                ):
                    pids.add(int(parts[4]))
        elif shutil.which("lsof"):
            out = subprocess.run(
                ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
            pids.update(int(p) for p in out.split() if p.isdigit())
        elif shutil.which("ss"):
            out = subprocess.run(
                ["ss", "-tlnpH", f"sport = :{port}"], capture_output=True, text=True, timeout=10
            ).stdout
            pids.update(int(p) for p in re.findall(r"pid=(\d+)", out))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    pids.discard(os.getpid())
    return sorted(pids)


def stop_process(pid: int) -> None:
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False)
    else:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)


def free_port(port: int) -> None:
    """端口被占用时：是旧的 dbchat 就停掉它（与以前的 run.sh 一致），否则报错退出。"""
    if not port_in_use(port):
        return
    if not is_dbchat(port):
        fail(f"端口 {port} 已被其他程序占用。换一个端口：python run.py --port 8010")
    pids = listening_pids(port)
    if not pids:
        fail(f"端口 {port} 上已有一个 数问DataMind 在运行，但找不到它的进程号，请先手动关闭它。")
    for pid in pids:
        say("port", f"端口 {port} 上有旧的 数问DataMind（进程 {pid}），先停掉它...")
        stop_process(pid)
    for _ in range(50):
        if not port_in_use(port):
            return
        time.sleep(0.1)
    fail(f"端口 {port} 仍被占用，请手动关闭占用它的程序。")


# ---------------------------------------------------------------------- 启动
def exec_child(command: list[str], env: dict[str, str], cwd: Path = ROOT) -> NoReturn:
    """POSIX 上直接替换当前进程（信号直达服务）；Windows 的 exec 是"起新进程再退出"，
    会让 Ctrl+C 失灵，所以那里改为等待子进程并转交退出码。"""
    if IS_WINDOWS:
        try:
            completed = subprocess.run(command, env=env, cwd=cwd, check=False)
        except KeyboardInterrupt:
            raise SystemExit(130) from None
        raise SystemExit(completed.returncode)
    os.chdir(cwd)
    os.execvpe(command[0], command, env)


def prepare(force_install: bool = False, rebuild_web: bool = False) -> Path:
    python = ensure_venv()
    ensure_dependencies(python, force=force_install)
    build_web(always=rebuild_web)
    return python


def cmd_server(args: argparse.Namespace) -> None:
    python = prepare(force_install=args.reinstall)
    ensure_dotenv()
    env = runtime_env()
    port = args.port if args.port is not None else int(os.environ.get("PORT", "8000"))
    free_port(port)
    (ROOT / "var").mkdir(exist_ok=True)
    print()
    say("数问DataMind", f"启动 http://localhost:{port}  （管理面板：/admin）")
    print()
    command = [str(python), "-m", "dbchat", "--port", str(port)]
    if args.host:
        command += ["--host", args.host]
    exec_child(command, env)


def cmd_desktop(args: argparse.Namespace) -> None:
    prepare(force_install=args.reinstall, rebuild_web=True)
    npm_cmd = npm()
    node = shutil.which("node")
    if npm_cmd is None or node is None:
        fail("桌面应用需要 Node.js（含 npm）：https://nodejs.org/")
    desktop = ROOT / "desktop"
    if not (desktop / "node_modules").is_dir():
        env = dict(os.environ)
        if Path("/nix/store").is_dir():
            # NixOS 上用系统的 electron，下载的预编译版跑不起来。
            env["ELECTRON_SKIP_BINARY_DOWNLOAD"] = "1"
        say("desktop", "安装桌面端依赖（npm ci）...")
        run([npm_cmd, "ci", "--no-audit", "--no-fund"], cwd=desktop, env=env)
    # Electron 自己的环境保持原样：引擎（Python）的库路径由 desktop/nix.cjs 准备。
    env = dict(os.environ)
    env.setdefault("PYTHONUTF8", "1")
    exec_child([node, str(desktop / "scripts" / "launch.cjs")], env)


def cmd_setup(args: argparse.Namespace) -> None:
    prepare(force_install=args.reinstall, rebuild_web=args.rebuild_web)
    say("env", f"环境已就绪：{venv_python()}")


def parse_args(argv: list[str | None] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="run.py", description="数问DataMind 启动器（Windows / macOS / Linux）"
    )
    parser.add_argument("--reinstall", action="store_true", help="强制重新安装 Python 依赖")
    sub = parser.add_subparsers(dest="command")
    server = sub.add_parser("server", help="启动 Web 服务（默认）")
    for p in (parser, server):
        p.add_argument(
            "--port", type=int, default=None, help="监听端口（默认 8000，或环境变量 PORT）"
        )
        p.add_argument("--host", default=None, help="监听地址（默认见 .env 的 HOST）")
    sub.add_parser("desktop", help="启动桌面应用")
    setup = sub.add_parser("setup", help="只准备环境，不启动")
    setup.add_argument("--rebuild-web", action="store_true", help="强制重新构建前端")
    return parser.parse_args(argv)


def main(argv: list[str | None] = None) -> None:
    # 重定向到文件 / 管道时，Windows 上 stdout 用的是系统代码页，中文可能编码失败。
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")
    args = parse_args(argv)
    os.chdir(ROOT)
    command = args.command or "server"
    if command == "desktop":
        cmd_desktop(args)
    elif command == "setup":
        cmd_setup(args)
    else:
        cmd_server(args)


if __name__ == "__main__":
    main()
