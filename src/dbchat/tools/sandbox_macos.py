"""macOS 计算沙箱：Seatbelt（`sandbox-exec`）配置 + 常驻内存看门狗。

与 Linux 的 bubblewrap 对齐的隔离目标：

* **无网络**：`(deny network*)`，连同本机回环与 Unix 域套接字；
* **只能写自己的工作目录**：其余路径的 `file-write*` 一律拒绝；
* **读不到用户数据**：`/Users`、`/Volumes` 与各个临时目录下的文件内容只放行 Python
  运行时与本次的工作目录（设置、连接密码、会话库都在用户目录里，`$TMPDIR` 里有
  别的程序的临时文件）；
* **不能起新进程**：`process-fork` 拒绝，`process-exec` 只允许运行时目录里的解释器；
* **看不到别的进程**：`process-info*` / `signal` 只允许作用于自己；
* **不能借系统服务绕过**：`mach-lookup` 只放行解释器启动需要的几项基础服务
  （打开 URL、剪贴板等服务都走 mach，一并挡住）。

配置是"默认允许 + 显式拒绝"：每条拒绝都用 `require-not` 写成自包含的规则，
不依赖 SBPL 的规则先后顺序。

macOS 不执行 `RLIMIT_AS`，所以内存上限由父进程按常驻内存轮询兜底
（`watch_memory`），超过上限直接杀掉子进程。
"""

from __future__ import annotations

import asyncio
import ctypes
import ctypes.util
import os
from collections.abc import Callable, Iterable
from pathlib import Path

__all__ = [
    "SANDBOX_EXEC",
    "command",
    "resident_bytes",
    "seatbelt_profile",
    "watch_memory",
]

SANDBOX_EXEC = "/usr/bin/sandbox-exec"

#: 用户数据所在的根：这些目录下的文件内容默认不可读。
#:
#: 除了用户目录与外接卷，还有临时目录：`/private/var/folders` 是每个用户的
#: `$TMPDIR` 与缓存（别的程序的临时文件、本应用别的运行的工作目录都在这里），
#: `/private/tmp`、`/private/var/tmp` 是全系统共享的临时目录。Linux 上 bubblewrap
#: 给 /tmp 挂的是空的 tmpfs，这里对齐：本次的工作目录在 `readable` 里单独放行。
PRIVATE_ROOTS: tuple[str, ...] = (
    "/Users",
    "/Volumes",
    "/private/var/root",
    "/private/var/folders",
    "/private/tmp",
    "/private/var/tmp",
)

#: 解释器启动可能用到的系统服务（用户名解析、系统日志）。别的 mach 服务一律拒绝。
ALLOWED_MACH_SERVICES: tuple[str, ...] = (
    "com.apple.system.opendirectoryd.libinfo",
    "com.apple.system.logger",
    "com.apple.system.notification_center",
    "com.apple.logd",
    "com.apple.diagnosticd",
)

#: 允许写入的设备文件（Python 启动与 print 到被关闭的 stdout 时会碰到）。
WRITABLE_DEVICES: tuple[str, ...] = ("/dev/null", "/dev/zero", "/dev/dtracehelper", "/dev/tty")


def _quote(path: str) -> str:
    """SBPL 字符串字面量。路径来自本进程，但仍转义引号与反斜杠。"""
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _any_subpath(paths: Iterable[str]) -> str:
    items = " ".join(f"(subpath {_quote(p)})" for p in paths)
    return f"(require-any {items})"


def seatbelt_profile(workdir: Path, runtime_paths: Iterable[str]) -> str:
    """生成一次沙箱运行的 SBPL 配置。

    Args:
        workdir: 本次运行唯一可写的目录（必须是解析后的真实路径：
            Seatbelt 按真实路径匹配，`/var` 实际是 `/private/var`）。
        runtime_paths: Python 运行时（解释器、标准库、site-packages）所在目录，
            只读、可执行。
    """
    work = os.path.realpath(workdir)
    runtime = sorted({os.path.realpath(p) for p in runtime_paths if p})
    readable = [*runtime, work]
    writable_devices = " ".join(f"(literal {_quote(d)})" for d in WRITABLE_DEVICES)
    mach = " ".join(f"(global-name {_quote(name)})" for name in ALLOWED_MACH_SERVICES)
    return "\n".join(
        [
            "(version 1)",
            "(allow default)",
            "(deny network*)",
            "(deny process-fork)",
            f"(deny process-exec (require-not {_any_subpath(runtime)}))",
            "(deny process-info* (target others))",
            "(deny signal (target others))",
            f"(deny mach-lookup (require-not (require-any {mach})))",
            "(deny file-write* (require-not (require-any "
            f"(subpath {_quote(work)}) {writable_devices})))",
            "(deny file-read-data (require-all "
            f"{_any_subpath(PRIVATE_ROOTS)} (require-not {_any_subpath(readable)})))",
        ]
    )


def command(python: str, workdir: Path, runtime_paths: Iterable[str]) -> list[str]:
    """`sandbox-exec -p <profile> <python>`；调用方在后面接解释器参数。"""
    return [SANDBOX_EXEC, "-p", seatbelt_profile(workdir, runtime_paths), python]


# ------------------------------------------------------------------ 内存看门狗


class _ProcTaskInfo(ctypes.Structure):
    """`struct proc_taskinfo`（<sys/proc_info.h>），只用到前两个字段。"""

    _fields_ = [
        ("pti_virtual_size", ctypes.c_uint64),
        ("pti_resident_size", ctypes.c_uint64),
        ("pti_total_user", ctypes.c_uint64),
        ("pti_total_system", ctypes.c_uint64),
        ("pti_threads_user", ctypes.c_uint64),
        ("pti_threads_system", ctypes.c_uint64),
        ("pti_policy", ctypes.c_int32),
        ("pti_faults", ctypes.c_int32),
        ("pti_pageins", ctypes.c_int32),
        ("pti_cow_faults", ctypes.c_int32),
        ("pti_messages_sent", ctypes.c_int32),
        ("pti_messages_received", ctypes.c_int32),
        ("pti_syscalls_mach", ctypes.c_int32),
        ("pti_syscalls_unix", ctypes.c_int32),
        ("pti_csw", ctypes.c_int32),
        ("pti_threadnum", ctypes.c_int32),
        ("pti_numrunning", ctypes.c_int32),
        ("pti_priority", ctypes.c_int32),
    ]


_PROC_PIDTASKINFO = 4
_libproc: ctypes.CDLL | None = None


def resident_bytes(pid: int) -> int | None:
    """进程当前常驻内存（字节）；读不到（进程已退出等）返回 None。"""
    global _libproc
    if _libproc is None:
        path = ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib"
        _libproc = ctypes.CDLL(path, use_errno=True)
        _libproc.proc_pidinfo.argtypes = [
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint64,
            ctypes.c_void_p,
            ctypes.c_int,
        ]
        _libproc.proc_pidinfo.restype = ctypes.c_int
    info = _ProcTaskInfo()
    size = ctypes.sizeof(info)
    got = _libproc.proc_pidinfo(pid, _PROC_PIDTASKINFO, 0, ctypes.byref(info), size)
    if got != size:
        return None
    return int(info.pti_resident_size)


async def watch_memory(
    pid: int,
    limit_bytes: int,
    on_exceeded: Callable[[], None],
    *,
    read: Callable[[int], int | None] = resident_bytes,
    interval_s: float = 0.05,
) -> bool:
    """轮询常驻内存，超过上限时调用 `on_exceeded` 并返回 True。

    进程退出（读不到）时返回 False。调用方负责在子进程结束后取消本协程。
    """
    if limit_bytes <= 0:
        return False
    while True:
        try:
            used = read(pid)
        except OSError:
            used = None
        if used is None:
            return False
        if used > limit_bytes:
            on_exceeded()
            return True
        await asyncio.sleep(interval_s)
