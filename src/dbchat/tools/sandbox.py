"""Python 计算沙箱 —— **子进程**执行，不在进程内 `exec`。

历史实现（`app/agent/tools.py:165-279`）有三个结构性毛病：

1. `os.chdir(_CHARTS_DIR)`（`:205`）改的是**整个进程**的工作目录 ——
   沙箱代码跑图表的同时，别的请求正在按相对路径读配置或写缓存；
2. `signal.alarm(15)`（`:200`）只对主线程有效，在工作线程里调用直接抛
   `ValueError`；而且它只打断 Python 字节码，`numpy` 的长循环或 C 层
   分配照样跑到底；
3. 受限内建函数是**进程级共享**的，`_lazy_module_cache` 也是全局可变状态。

不可信代码必须跑在操作系统级隔离里，三个平台各用原生机制，目标一致
（无网络、读不到用户数据、只能写本次的工作目录、不能再起子进程、有资源上限）：

| 平台 | 隔离 | 资源上限 |
| --- | --- | --- |
| Linux | bubblewrap（文件系统 / 进程 / 网络命名空间） | `setrlimit`（CPU、地址空间、文件大小、句柄、进程数） |
| macOS | Seatbelt `sandbox-exec`（见 `sandbox_macos`） | `setrlimit` + 父进程常驻内存看门狗 |
| Windows | AppContainer + 作业对象（见 `sandbox_windows`） | 作业对象（提交内存、CPU 时间、进程数=1） |

隔离不可用时**拒绝执行**，绝不退回裸跑 Python。超时或取消会终止整个进程组 /
作业。输出落在临时目录，图表产出后再搬进 `Settings.artifacts_dir`。

模块白名单语义（`_PRELOADED_MODULES` / `_LAZY_MODULES` / `_restricted_import`）
与图表 GC（保留最新 50 张）刻意与历史实现保持一致。
"""

from __future__ import annotations

import asyncio
import contextlib
import glob
import json
import logging
import math
import os
import shutil
import signal
import stat
import subprocess
import sys
import sysconfig
import tempfile
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import anyio

from dbchat.domain.query import Artifact
from dbchat.tools import sandbox_macos

logger = logging.getLogger(__name__)

__all__ = [
    "ARTIFACT_ROUTE_PREFIX",
    "CJK_FONT_FALLBACK",
    "PYTHON_BOOTSTRAP",
    "IsolationStatus",
    "SandboxResult",
    "cleanup_artifacts",
    "isolation_status",
    "python_sandbox_available",
    "run_python_code",
]

#: 图表等产物对外的下载路径前缀。API 层按这个前缀提供静态文件。
ARTIFACT_ROUTE_PREFIX = "/api/artifacts"

#: 沙箱保留的图表数量上限（历史实现同样是 50）。
KEEP_ARTIFACTS = 50

#: 子进程地址空间上限。给 matplotlib + numpy 留足虚拟内存，
#: 同时让 runaway 分配（如 `[0] * 10**9`）在几百毫秒内撞墙退出。
DEFAULT_ADDRESS_SPACE_BYTES = 2 * 1024 * 1024 * 1024

#: 预加载模块 —— 沙箱代码 import 这些一定成功，不依赖懒加载。
PRELOADED_MODULES: tuple[str, ...] = (
    "math",
    "statistics",
    "json",
    "decimal",
    "fractions",
    "collections",
    "itertools",
    "functools",
    "random",
    "datetime",
    "time",
)

#: 懒加载模块 —— 只有沙箱代码真的 import 时才载入（matplotlib 导入很贵）。
LAZY_MODULES: tuple[str, ...] = ("matplotlib", "matplotlib.pyplot")

#: 图表的中文字体候选（按平台常见程度排列）。matplotlib ≥3.6 会逐字形回退，
#: 装了哪个用哪个；沙箱里任何对 `font.sans-serif` 的赋值都会自动补上这串候选，
#: 所以模型写死某一个字体（历史上是 Sarasa Gothic SC）也不会在别的系统上变成方块。
CJK_FONT_FALLBACK: tuple[str, ...] = (
    "Sarasa Gothic SC",
    # Windows
    "Microsoft YaHei",
    "DengXian",
    "SimHei",
    # macOS
    "PingFang SC",
    "Hiragino Sans GB",
    "Heiti SC",
    "STHeiti",
    "Arial Unicode MS",
    # Linux
    "Noto Sans CJK SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "Droid Sans Fallback",
    "DejaVu Sans",
)

#: 允许 import 的顶层模块名（错误信息里也用它列清单）。
ALLOWED_MODULES: tuple[str, ...] = tuple(sorted(set(PRELOADED_MODULES) | {m.split(".")[0] for m in LAZY_MODULES}))


@dataclass(slots=True)
class SandboxResult:
    """一次沙箱执行的结果。"""

    ok: bool
    stdout: str = ""
    stderr: str = ""
    #: `result` 变量的渲染文本。
    result_text: str = ""
    #: 沙箱产出的图表（已搬到 artifacts 目录）。
    artifacts: tuple[Artifact, ...] = ()
    #: 失败原因（面向用户）。
    error: str = ""
    #: 原始细节（只进日志/调试）。
    error_detail: str = ""
    execution_ms: int = 0
    extra: dict[str, object] = field(default_factory=dict)


#: 子进程引导脚本。
#:
#: 必须自包含：它由 `sys.executable -c` 直接执行，不 import 项目里的任何模块
#: （否则沙箱进程会带着整个应用上下文，隔离就没意义了）。
PYTHON_BOOTSTRAP = r'''
import io
import json
import os
import sys

_ARGS = sys.argv[1:]
_PAYLOAD_PATH, _OUT_PATH, _WORKDIR, _CPU_S, _ADDR_LIMIT = (
    _ARGS[0], _ARGS[1], _ARGS[2], int(_ARGS[3]), int(_ARGS[4]),
)

# Windows 上父进程把 stdout 接到 NUL、stderr 接到工作目录里的 _stderr.txt；
# 万一标准流缺失（None），同样落到那里，父进程读回。
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.path.join(_WORKDIR, "_stderr.txt"), "w", encoding="utf-8")


def _diag(message):
    try:
        sys.stderr.write(message + "\n")
    except Exception:  # noqa: BLE001 - 诊断输出失败不影响执行
        pass


# ---- 资源限制（POSIX）：CPU 硬上限 + 地址空间等 ----
# Windows 由作业对象限制；macOS 不执行 RLIMIT_AS，由父进程按常驻内存兜底。
# 每一项单独设置：某一项不被支持（如 macOS 的 RLIMIT_AS）不能连累其余几项。
if os.name == "posix":
    import resource

    def _limit(name, soft, hard):
        try:
            resource.setrlimit(getattr(resource, name), (soft, hard))
        except (AttributeError, ValueError, OSError) as _exc:
            _diag("sandbox: %s unavailable: %r" % (name, _exc))

    _cpu = max(1, _CPU_S)
    _limit("RLIMIT_CPU", _cpu, _cpu + 1)
    if _ADDR_LIMIT > 0 and sys.platform != "darwin":
        _limit("RLIMIT_AS", _ADDR_LIMIT, _ADDR_LIMIT)
    _limit("RLIMIT_FSIZE", 32 * 1024 * 1024, 32 * 1024 * 1024)
    _limit("RLIMIT_NOFILE", 128, 128)
    _limit("RLIMIT_NPROC", 32, 32)

# ---- 工作目录在**子进程**里设置，绝不碰父进程的 cwd ----
os.chdir(_WORKDIR)

_PRELOADED = {}
_LAZY = set()
with open(_PAYLOAD_PATH, "r", encoding="utf-8") as _fh:
    _payload = json.load(_fh)
_CODE = _payload.get("code", "")
_INPUT_DATA = _payload.get("input_data", {})
for _name in _payload.get("preloaded", ()):
    __import__(_name)
for _name in _payload.get("lazy", ()):
    _LAZY.add(_name.split(".")[0])

_LAZY_CACHE = {}
_ALLOWED = set(_PRELOADED) | set(_payload.get("preloaded", ())) | _LAZY
_FONTS = [str(f) for f in _payload.get("fonts", ())]
_MPL_READY = []


def _configure_matplotlib():
    """非交互后端 + 中文字体候选；对 `font.sans-serif` 的任何赋值都补上候选。"""
    if _MPL_READY:
        return
    _MPL_READY.append(True)
    try:
        import logging

        # 缺字体的 findfont 警告会混进 stderr 回给模型，关掉。
        logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
        import matplotlib
        from matplotlib import rcsetup

        _base = rcsetup._validators["font.sans-serif"]

        def _with_fallback(value):
            fonts = list(_base(value))
            return fonts + [f for f in _FONTS if f not in fonts]

        rcsetup._validators["font.sans-serif"] = _with_fallback
        matplotlib.rcParams["font.sans-serif"] = list(matplotlib.rcParams["font.sans-serif"])
        matplotlib.rcParams["axes.unicode_minus"] = False
    except Exception as _exc:  # noqa: BLE001 - 字体配置失败不影响计算
        _diag("sandbox: matplotlib font setup failed: %r" % (_exc,))


def _restricted_import(name, *args, **kwargs):
    """只允许导入白名单模块；matplotlib 按需懒加载。"""
    top = name.split(".")[0]
    if top not in _ALLOWED:
        raise ImportError(
            "不允许导入模块: %s（仅允许 %s）"
            % (name, ", ".join(sorted(_ALLOWED)))
        )
    if name in _LAZY_CACHE:
        return _LAZY_CACHE[name]
    module = __import__(name, *args, **kwargs)
    if top == "matplotlib":
        _configure_matplotlib()
    if top in _LAZY:
        _LAZY_CACHE[name] = module
    return module


def _restricted_open(file, mode="r", *args, **kwargs):
    """只允许**写入**工作目录内的文件；任何读取都被拒绝。"""
    write_modes = {"w", "wb", "a", "ab", "x", "xb"}
    if mode not in write_modes:
        raise PermissionError(
            "不允许读取文件。仅支持写入图表文件（mode in %s）" % (sorted(write_modes),)
        )
    target = os.path.abspath(os.path.join(_WORKDIR, str(file)))
    if target != _WORKDIR and not target.startswith(_WORKDIR + os.sep):
        raise PermissionError("不允许写入工作目录之外的文件: %s" % (file,))
    parent = os.path.dirname(target)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return open(target, mode, *args, **kwargs)


def _build_builtins():
    import builtins as _b

    safe = {
        "__import__": _restricted_import,
        "open": _restricted_open,
        "True": True, "False": False, "None": None,
        "abs": abs, "all": all, "any": any, "ascii": ascii,
        "bin": bin, "bool": bool, "bytearray": bytearray, "bytes": bytes,
        "chr": chr, "complex": complex, "dict": dict, "divmod": divmod,
        "enumerate": enumerate, "filter": filter, "float": float,
        "format": format, "frozenset": frozenset, "getattr": getattr,
        "hasattr": hasattr, "hash": hash, "hex": hex, "id": id,
        "int": int, "isinstance": isinstance, "issubclass": issubclass,
        "iter": iter, "len": len, "list": list, "map": map, "max": max,
        "min": min, "next": next, "object": object, "oct": oct,
        "ord": ord, "pow": pow, "print": print, "range": range,
        "repr": repr, "reversed": reversed, "round": round, "set": set,
        "slice": slice, "sorted": sorted, "str": str, "sum": sum,
        "tuple": tuple, "type": type, "zip": zip,
        "ValueError": ValueError, "TypeError": TypeError, "KeyError": KeyError,
        "IndexError": IndexError, "ZeroDivisionError": ZeroDivisionError,
        "MemoryError": MemoryError, "Exception": Exception,
        "RuntimeError": RuntimeError, "ArithmeticError": ArithmeticError,
    }
    # 刻意不放 eval / exec / compile / __loader__ / globals / locals
    return safe, _b


_SAFE_BUILTINS, _builtins = _build_builtins()

_globals = {"__builtins__": _SAFE_BUILTINS, "__name__": "__sandbox__"}
for _name in _payload.get("preloaded", ()):
    _globals[_name.split(".")[0]] = __import__(_name)
_locals = {"input_data": _INPUT_DATA, "result": None}

_out = {"ok": False, "stdout": "", "stderr": "", "result": None, "error": "", "traceback": ""}
_stdout_buf = io.StringIO()
_stderr_buf = io.StringIO()
_real_stdout, _real_stderr = sys.stdout, sys.stderr

try:
    _code_obj = compile(_CODE, "<run_python>", "exec")
except SyntaxError as _exc:
    _out["error"] = "Python 语法错误：%s（第 %s 行）" % (_exc.msg, _exc.lineno)
else:
    sys.stdout, sys.stderr = _stdout_buf, _stderr_buf
    try:
        exec(_code_obj, _globals, _locals)
        _out["ok"] = True
    except BaseException as _exc:  # noqa: BLE001 - 沙箱里的任何异常都要变成结果
        import traceback as _tb
        _out["error"] = "执行错误：%s: %s" % (type(_exc).__name__, _exc)
        _out["traceback"] = _tb.format_exc()[-2000:]
    finally:
        sys.stdout, sys.stderr = _real_stdout, _real_stderr

_out["stdout"] = _stdout_buf.getvalue()
_out["stderr"] = _stderr_buf.getvalue()
_value = _locals.get("result")
if isinstance(_value, (dict, list, tuple)):
    _out["result"] = json.dumps(_value, ensure_ascii=False, indent=2, default=str)
elif _value is None:
    _out["result"] = ""
else:
    _out["result"] = str(_value)

with open(_OUT_PATH, "w", encoding="utf-8") as _fh:
    json.dump(_out, _fh, ensure_ascii=False, default=str)

# matplotlib 的退出钩子可能很慢，直接退出，避免父进程等一个没有意义的收尾。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.flush()
    except Exception:  # noqa: BLE001
        pass
os._exit(0 if _out["ok"] else 1)
'''


@dataclass(frozen=True, slots=True)
class IsolationStatus:
    """当前平台的隔离后端是否可用。`reason` 面向用户（设置页直接展示）。"""

    available: bool
    backend: str
    reason: str = ""


def isolation_status() -> IsolationStatus:
    """探测隔离后端。首次会真的在隔离里起一个空解释器（结果按后端缓存）。

    会阻塞（起子进程 / 改 ACL），异步路径上请用 `anyio.to_thread.run_sync` 调用。
    """
    if sys.platform == "linux":
        bwrap = shutil.which("bwrap")
        if bwrap is None:
            return IsolationStatus(
                False,
                "bubblewrap",
                "需要安装 bubblewrap（Debian/Ubuntu: sudo apt install bubblewrap；"
                "Fedora: sudo dnf install bubblewrap；Arch: sudo pacman -S bubblewrap）",
            )
        return _probe("bubblewrap", bwrap)
    if sys.platform == "darwin":
        if not Path(sandbox_macos.SANDBOX_EXEC).exists():
            return IsolationStatus(False, "seatbelt", "系统缺少 /usr/bin/sandbox-exec")
        return _probe("seatbelt", sandbox_macos.SANDBOX_EXEC)
    if sys.platform == "win32":
        return _probe("appcontainer", "")
    return IsolationStatus(False, "", f"不支持的操作系统：{sys.platform}")


async def python_sandbox_available() -> bool:
    """异步路径上用：隔离后端能不能跑 `run_python`（探测放进工作线程，结果有缓存）。"""
    status = await anyio.to_thread.run_sync(isolation_status)
    return status.available


#: 探测脚本：不只启动解释器，还要加载 numpy 与 matplotlib 的 C 扩展 ——
#: 隔离环境最常见的坏法是动态库读不到（ACL、Seatbelt 规则、NixOS 库路径），
#: 只跑 `pass` 会误报可用，之后每次画图都失败，而不是退回固定绘图工具。
_PROBE_CODE = "import numpy, matplotlib.ft2font"


@lru_cache(maxsize=4)
def _probe(backend: str, tool: str) -> IsolationStatus:
    """在隔离环境里跑一段探测代码，确认后端真的能用（配置写错时宁可报不可用）。"""
    workdir = _make_workdir()
    try:
        if backend == "appcontainer":
            from dbchat.tools import sandbox_windows

            error = sandbox_windows.isolation_error()
            if error:
                return IsolationStatus(False, backend, error)
            stderr_path = workdir / "_stderr.txt"
            outcome = asyncio.run(
                sandbox_windows.run_isolated(
                    [sandbox_windows.base_executable(), "-s", "-c", _PROBE_CODE],
                    env=sandbox_windows.environment(workdir, _pythonpath()),
                    cwd=workdir,
                    timeout_s=30,
                    cpu_s=30,
                    memory_bytes=DEFAULT_ADDRESS_SPACE_BYTES,
                    stderr_path=stderr_path,
                )
            )
            ok = outcome.exit_code == 0
            detail = f"exit_code={outcome.exit_code}"
            if outcome.timed_out:
                detail += "（超时）"
            if stderr_path.is_file() and not stderr_path.is_symlink():
                tail = stderr_path.read_bytes()[-300:].decode(errors="replace").strip()
                detail = f"{detail}: {tail}" if tail else detail
        else:
            completed = subprocess.run(
                [*_posix_command(backend, tool, workdir), "-c", _PROBE_CODE],
                cwd=str(workdir),
                env=_sandbox_env(workdir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=30,
                check=False,
            )
            ok = completed.returncode == 0
            detail = completed.stderr.decode(errors="replace").strip()[-300:]
    except (OSError, subprocess.SubprocessError) as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    finally:
        _rmtree(workdir)
    if ok:
        return IsolationStatus(True, backend)
    logger.warning("计算隔离后端 %s 不可用: %s", backend, detail)
    hint = {
        "bubblewrap": "bubblewrap 无法创建隔离环境（常见原因：系统禁止非特权用户命名空间，"
        "如 Ubuntu 24.04 的 AppArmor 限制）",
        "seatbelt": "Seatbelt 沙箱无法运行 Python 及其计算库",
        "appcontainer": "AppContainer 沙箱无法运行 Python 及其计算库",
    }[backend]
    return IsolationStatus(False, backend, f"{hint}：{detail}" if detail else hint)


@dataclass(slots=True)
class _Outcome:
    exit_code: int | None
    timed_out: bool = False
    memory_exceeded: bool = False
    stderr_tail: bytes = b""


async def run_python_code(
    code: str,
    *,
    input_data: dict | None = None,
    artifacts_dir: Path,
    timeout_s: float,
    address_space_bytes: int = DEFAULT_ADDRESS_SPACE_BYTES,
) -> SandboxResult:
    """在隔离的子进程里执行一段 Python 代码。

    Args:
        code: 待执行代码。
        input_data: 注入沙箱的 `input_data` 变量（查询结果）。
        artifacts_dir: 图表等产物的落地目录。
        timeout_s: 硬超时（秒）；到点杀子进程，不指望它自己停。
        address_space_bytes: 子进程内存上限（0 表示不限制）。

    Returns:
        `SandboxResult`。**不抛异常** —— 沙箱失败也是一种结果。
    """
    started = time.perf_counter()
    # Python object introspection defeats builtins allowlists. Only run untrusted
    # code inside a mandatory OS sandbox; never fall back to plain Python.
    status = await anyio.to_thread.run_sync(isolation_status)
    if not status.available:
        return SandboxResult(ok=False, error=f"计算隔离环境不可用：{status.reason}")

    workdir = await anyio.to_thread.run_sync(_make_workdir)
    try:
        payload_path = workdir / "_payload.json"
        out_path = workdir / "_result.json"
        payload = json.dumps(
            {
                "code": code,
                "input_data": input_data or {},
                "preloaded": list(PRELOADED_MODULES),
                "lazy": list(LAZY_MODULES),
                "fonts": list(CJK_FONT_FALLBACK),
            },
            ensure_ascii=False,
            default=str,
        )
        # 文件 IO 一律下线程池：沙箱是异步路径，别让磁盘把事件循环卡住。
        await anyio.to_thread.run_sync(_write_text, payload_path, payload)
        cpu_s = max(1, math.ceil(timeout_s))
        args = [
            "-c",
            PYTHON_BOOTSTRAP,
            str(payload_path),
            str(out_path),
            str(workdir),
            str(cpu_s),
            str(int(address_space_bytes)),
        ]
        try:
            if status.backend == "appcontainer":
                outcome = await _run_windows(args, workdir, timeout_s, cpu_s, address_space_bytes)
            else:
                outcome = await _run_posix(status.backend, args, workdir, timeout_s, address_space_bytes)
        except Exception as exc:  # noqa: BLE001 - 起进程失败也要变成结果
            logger.warning("启动计算沙箱失败: %s: %s", type(exc).__name__, exc, exc_info=True)
            return SandboxResult(
                ok=False,
                error="计算沙箱启动失败",
                error_detail=f"{type(exc).__name__}: {exc}",
                execution_ms=_elapsed_ms(started),
            )

        if outcome.timed_out:
            return SandboxResult(
                ok=False,
                error=f"Python 代码执行超时（超过 {timeout_s:g} 秒限制）",
                error_detail=f"子进程超过 {timeout_s:g}s 未结束，已强制终止",
                execution_ms=_elapsed_ms(started),
            )
        if outcome.memory_exceeded:
            limit_mb = address_space_bytes // (1024 * 1024)
            return SandboxResult(
                ok=False,
                error=f"执行错误：MemoryError: 内存超过上限（{limit_mb} MB），已强制终止",
                error_detail=f"常驻内存超过 {limit_mb} MB，子进程已被终止",
                execution_ms=_elapsed_ms(started),
            )

        raw = await anyio.to_thread.run_sync(_read_result, out_path)
        if raw is None:
            return SandboxResult(
                ok=False,
                error="Python 代码执行失败（子进程未返回结果）",
                error_detail=(
                    f"exit_code={outcome.exit_code}: "
                    f"{outcome.stderr_tail.decode(errors='replace')[-2000:]}"
                ),
                execution_ms=_elapsed_ms(started),
            )

        artifacts = await anyio.to_thread.run_sync(_collect_artifacts, workdir, artifacts_dir)
        extra: dict[str, object] = {}
        if raw.get("traceback"):
            extra["traceback"] = raw["traceback"]
        return SandboxResult(
            ok=bool(raw.get("ok")),
            stdout=str(raw.get("stdout") or ""),
            stderr=str(raw.get("stderr") or ""),
            result_text=str(raw.get("result") or ""),
            artifacts=artifacts,
            error=str(raw.get("error") or ""),
            error_detail=str(raw.get("traceback") or raw.get("error") or ""),
            execution_ms=_elapsed_ms(started),
            extra=extra,
        )
    finally:
        with anyio.CancelScope(shield=True):
            await anyio.to_thread.run_sync(_rmtree, workdir)


async def _run_posix(
    backend: str, args: list[str], workdir: Path, timeout_s: float, memory_bytes: int
) -> _Outcome:
    """Linux（bubblewrap）与 macOS（Seatbelt）：子进程独占一个会话，超时杀整组。"""
    if backend == "bubblewrap":
        tool = shutil.which("bwrap") or "bwrap"
    else:
        tool = sandbox_macos.SANDBOX_EXEC
    command = await anyio.to_thread.run_sync(_posix_command, backend, tool, workdir)
    env = await anyio.to_thread.run_sync(_sandbox_env, workdir)
    proc = await asyncio.create_subprocess_exec(
        *command,
        *args,
        cwd=str(workdir),
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    outcome = _Outcome(exit_code=None)

    def exceeded() -> None:
        outcome.memory_exceeded = True
        _kill_group(proc)

    # macOS 不执行 RLIMIT_AS：按常驻内存轮询兜底。
    watchdog = (
        asyncio.create_task(sandbox_macos.watch_memory(proc.pid, memory_bytes, exceeded))
        if backend == "seatbelt"
        else None
    )
    try:
        outcome.stderr_tail = await asyncio.wait_for(_wait_with_stderr(proc), timeout=timeout_s)
    except TimeoutError:
        outcome.timed_out = True
        _kill_group(proc)
        await proc.wait()
    except asyncio.CancelledError:
        with anyio.CancelScope(shield=True):
            if proc.returncode is None:
                _kill_group(proc)
            await proc.wait()
        raise
    finally:
        if watchdog is not None:
            watchdog.cancel()
    outcome.exit_code = proc.returncode
    return outcome


async def _run_windows(
    args: list[str], workdir: Path, timeout_s: float, cpu_s: int, memory_bytes: int
) -> _Outcome:
    """Windows：AppContainer + 作业对象。stderr 由引导脚本写进工作目录。"""
    from dbchat.tools import sandbox_windows

    env = sandbox_windows.environment(workdir, _pythonpath())
    await anyio.to_thread.run_sync(lambda: (workdir / ".mplconfig").mkdir(exist_ok=True))
    stderr_path = workdir / "_stderr.txt"
    run = await sandbox_windows.run_isolated(
        [sandbox_windows.base_executable(), "-s", *args],
        env={**env, "MPLBACKEND": "Agg"},
        cwd=workdir,
        timeout_s=timeout_s,
        cpu_s=cpu_s,
        memory_bytes=memory_bytes,
        stderr_path=stderr_path,
    )
    tail = b""
    if stderr_path.is_file() and not stderr_path.is_symlink():
        tail = (await anyio.to_thread.run_sync(stderr_path.read_bytes))[-2000:]
    return _Outcome(exit_code=run.exit_code, timed_out=run.timed_out, stderr_tail=tail)


def _kill_group(proc: asyncio.subprocess.Process) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(proc.pid, signal.SIGKILL)


def _make_workdir() -> Path:
    """本次运行的工作目录（真实路径：macOS 的 /var 实际是 /private/var，
    Seatbelt 按真实路径匹配）。Windows 上统一放在 `sandbox_root()` 下，
    每次运行前由 `sandbox_windows.run_isolated` 单独授权。"""
    if sys.platform == "win32":
        from dbchat.tools import sandbox_windows

        parent: str | None = str(sandbox_windows.sandbox_root())
    else:
        parent = None
    return Path(tempfile.mkdtemp(prefix="dbchat-sandbox-", dir=parent)).resolve()


def _pythonpath() -> str:
    """沙箱解释器的 site-packages（venv 里是 venv 的，打包运行时里是自带的）。"""
    paths: list[str] = []
    for key in ("purelib", "platlib"):
        path = sysconfig.get_path(key)
        if path and path not in paths:
            paths.append(path)
    return os.pathsep.join(paths)


def _runtime_paths() -> list[str]:
    """Python 运行时所在目录：解释器、标准库、site-packages。"""
    return sorted(
        {
            sys.base_prefix,
            sys.prefix,
            str(Path(sys.executable).resolve().parent.parent),
            *(p for p in _pythonpath().split(os.pathsep) if p),
        }
    )


def _posix_command(backend: str, tool: str, workdir: Path) -> list[str]:
    if backend == "bubblewrap":
        return _isolation_command(tool, workdir)
    return sandbox_macos.command(str(Path(sys.executable).resolve()), workdir, _runtime_paths())


async def _wait_with_stderr(proc: asyncio.subprocess.Process) -> bytes:
    """Drain diagnostic output without letting untrusted writes grow parent RAM."""
    tail = b""
    assert proc.stderr is not None
    while chunk := await proc.stderr.read(8192):
        tail = (tail + chunk)[-2000:]
    await proc.wait()
    return tail


def _isolation_command(bwrap: str, workdir: Path) -> list[str]:
    """Expose only runtime dependencies and this job's writable directory."""
    command = [
        bwrap, "--unshare-all", "--unshare-user", "--die-with-parent", "--new-session",
        "--disable-userns", "--cap-drop", "ALL", "--proc", "/proc",
        "--dev", "/dev", "--tmpfs", "/tmp",
    ]
    # Mount Python/venv at their original paths to preserve pyvenv.cfg and .so RPATHs.
    runtime_paths = {
        *_runtime_paths(),
        "/nix/store", "/usr/lib", "/usr/lib64", "/lib", "/lib64",
        "/usr/share/fonts", "/etc/fonts",
    }
    for path in sorted(runtime_paths, key=lambda p: (len(p), p)):
        if Path(path).exists():
            command.extend(["--ro-bind", path, path])
    command.extend(["--bind", str(workdir), str(workdir), "--chdir", str(workdir), str(Path(sys.executable).resolve())])
    return command


def _sandbox_env(workdir: Path) -> dict[str, str]:
    """子进程环境变量（Linux / macOS）。

    必须**最小化**：`HOME` 与 `MPLCONFIGDIR` 指到工作目录，否则 matplotlib
    会往真实 HOME 写字体缓存（沙箱的副作用就漏到进程外了）。
    """
    config_dir = workdir / ".mplconfig"
    config_dir.mkdir(parents=True, exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(workdir),
        "TMPDIR": str(workdir),
        "MPLCONFIGDIR": str(config_dir),
        "MPLBACKEND": "Agg",
        "PYTHONHASHSEED": "0",
        "PYTHONPATH": _pythonpath(),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "LC_ALL": os.environ.get("LC_ALL", ""),
        "PYTHONIOENCODING": "utf-8",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
    # 保持与父进程一致的库搜索路径（NixOS 上 numpy/matplotlib 依赖它）
    nix_loader = Path("/run/current-system/sw/share/nix-ld/lib/ld.so")
    if nix_loader.exists():
        env["NIX_LD"] = str(nix_loader.resolve())
    if os.environ.get("LD_LIBRARY_PATH"):
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    return env


def _rmtree(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def _write_text(path: Path, payload: str) -> None:
    path.write_text(payload, encoding="utf-8")


def _read_result(out_path: Path) -> dict | None:
    if not out_path.exists() or out_path.is_symlink():
        return None
    try:
        info = out_path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4 * 1024 * 1024:
            return None
        result = json.loads(out_path.read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else None
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("读取沙箱结果失败: %s: %s", type(exc).__name__, exc)
        return None


def _collect_artifacts(workdir: Path, artifacts_dir: Path) -> tuple[Artifact, ...]:
    """把沙箱产出的图表搬进 artifacts 目录。

    先搬后 GC：否则刚生成的图表可能被"保留最新 50 张"的逻辑按时间戳淘汰。
    """
    produced: list[Artifact] = []
    try:
        artifacts_dir.mkdir(parents=True, exist_ok=True)
        for source in sorted(glob.glob(str(workdir / "*.png"))):
            if Path(source).is_symlink() or not Path(source).is_file():
                continue
            name = _unique_name(artifacts_dir, Path(source).name)
            target = artifacts_dir / name
            shutil.move(source, target)
            produced.append(
                Artifact(
                    artifact_id=Path(name).stem,
                    kind="chart",
                    url=f"{ARTIFACT_ROUTE_PREFIX}/{name}",
                    title=Path(name).stem,
                )
            )
    except OSError as exc:
        logger.warning("搬运沙箱产物失败: %s: %s", type(exc).__name__, exc)
    finally:
        cleanup_artifacts(artifacts_dir)
    return tuple(produced)


def _unique_name(directory: Path, name: str) -> str:
    """避免同名图表互相覆盖（模型很爱把图都叫 chart.png）。"""
    candidate = directory / name
    if not candidate.exists():
        return name
    stem, suffix = Path(name).stem, Path(name).suffix
    for index in range(1, 1000):
        alt = f"{stem}_{index}{suffix}"
        if not (directory / alt).exists():
            return alt
    return f"{stem}_{int(time.time() * 1000)}{suffix}"


def cleanup_artifacts(directory: Path, keep: int = KEEP_ARTIFACTS) -> None:
    """只保留最新的 `keep` 张图表（历史 `_cleanup_charts` 的语义）。

    清理失败不影响本次结果，但必须记日志 —— 磁盘被图表塞满是真实发生过的
    问题（历史实现把它 `except: pass` 掉了）。
    """
    if not directory.is_dir():
        return
    try:
        files = [p for p in directory.glob("*.png")]
    except OSError as exc:
        logger.warning("列举图表目录失败: %s: %s", type(exc).__name__, exc)
        return
    if len(files) <= keep:
        return
    try:
        files.sort(key=lambda p: p.stat().st_mtime)
    except OSError as exc:
        logger.warning("图表按时间排序失败，跳过清理: %s: %s", type(exc).__name__, exc)
        return
    for path in files[:-keep]:
        try:
            path.unlink()
        except OSError as exc:
            logger.warning("删除旧图表 %s 失败: %s", path.name, exc)


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
