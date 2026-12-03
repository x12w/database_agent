"""Windows 计算沙箱：AppContainer + 作业对象（Job Object）。

与 Linux 的 bubblewrap 对齐的隔离目标：

* **无网络**：AppContainer 不授予任何能力（capability），连本机回环都不通；
* **文件系统受限**：AppContainer 只能访问 ACL 显式授予它的对象 —— 这里只授予
  Python 运行时（只读、可执行）与**本次运行**的工作目录（可写）。用户目录、设置、
  连接密码、会话库、别的运行的工作目录都读不到；
* **资源上限**：作业对象限制提交内存、CPU 时间、进程数（=1，不能再起子进程），
  并禁止剪贴板、全局原子、桌面切换等 UI 操作；
* **随父进程退出**：`KILL_ON_JOB_CLOSE`，服务进程崩溃时子进程一起被回收；
* **不继承父进程的句柄与控制台**：`DETACHED_PROCESS`（不起 conhost —— 它会占掉
  作业里唯一的进程名额），标准流只给 NUL 与工作目录里的 `_stderr.txt`，并用
  句柄白名单（`PROC_THREAD_ATTRIBUTE_HANDLE_LIST`）保证只继承这几个句柄。

只用标准库的 ctypes。结构体字段一律用定宽类型（不用 `wintypes.DWORD`：
它在非 Windows 上是 8 字节），所以布局可以在任何 64 位平台上做单元测试；
DLL 在真正调用时才加载。
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

import anyio

__all__ = [
    "APP_CONTAINER_NAME",
    "IsolatedRun",
    "isolation_error",
    "run_isolated",
    "sandbox_root",
]

APP_CONTAINER_NAME = "dbchat.compute.sandbox"

# ---------------------------------------------------------------- 定宽类型
_HANDLE = ctypes.c_void_p
_DWORD = ctypes.c_uint32
_BOOL = ctypes.c_int32
_HRESULT = ctypes.c_int32

# ---------------------------------------------------------------- 常量
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_SUSPENDED = 0x00000004
_DETACHED_PROCESS = 0x00000008
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_STARTF_USESTDHANDLES = 0x00000100
_PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
_PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009

_JOB_OBJECT_BASIC_UI_RESTRICTIONS = 4
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000002
_JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
_JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
_JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION = 0x00000400
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
#: HANDLES | READCLIPBOARD | WRITECLIPBOARD | SYSTEMPARAMETERS | DISPLAYSETTINGS
#: | GLOBALATOMS | DESKTOP | EXITWINDOWS
_JOB_OBJECT_UILIMIT_ALL = 0x000000FF

_WAIT_OBJECT_0 = 0x00000000
_WAIT_TIMEOUT = 0x00000102
_STILL_ACTIVE = 259

_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x00000004
_GRANT_ACCESS = 1
_SUB_CONTAINERS_AND_OBJECTS_INHERIT = 0x3
_TRUSTEE_IS_SID = 0
_TRUSTEE_IS_UNKNOWN = 0
_FILE_GENERIC_READ_EXECUTE = 0x001200A9
_FILE_ALL_ACCESS = 0x001F01FF

_ERROR_ACCESS_DENIED = 5
#: "ALL APPLICATION PACKAGES"：Program Files、System32、Fonts 默认授予它读取与执行。
_ALL_APPLICATION_PACKAGES = "S-1-15-2-1"
_HRESULT_ALREADY_EXISTS = ctypes.c_int32(0x800700B7).value


# ---------------------------------------------------------------- 结构体
class SECURITY_CAPABILITIES(ctypes.Structure):  # noqa: N801 - Win32 名称
    _fields_ = [
        ("AppContainerSid", ctypes.c_void_p),
        ("Capabilities", ctypes.c_void_p),
        ("CapabilityCount", _DWORD),
        ("Reserved", _DWORD),
    ]


class STARTUPINFOW(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("cb", _DWORD),
        ("lpReserved", ctypes.c_void_p),
        ("lpDesktop", ctypes.c_void_p),
        ("lpTitle", ctypes.c_void_p),
        ("dwX", _DWORD),
        ("dwY", _DWORD),
        ("dwXSize", _DWORD),
        ("dwYSize", _DWORD),
        ("dwXCountChars", _DWORD),
        ("dwYCountChars", _DWORD),
        ("dwFillAttribute", _DWORD),
        ("dwFlags", _DWORD),
        ("wShowWindow", ctypes.c_uint16),
        ("cbReserved2", ctypes.c_uint16),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", _HANDLE),
        ("hStdOutput", _HANDLE),
        ("hStdError", _HANDLE),
    ]


class STARTUPINFOEXW(ctypes.Structure):  # noqa: N801
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class PROCESS_INFORMATION(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("hProcess", _HANDLE),
        ("hThread", _HANDLE),
        ("dwProcessId", _DWORD),
        ("dwThreadId", _DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):  # noqa: N801
    _fields_ = [
        (name, ctypes.c_uint64)
        for name in (
            "ReadOperationCount",
            "WriteOperationCount",
            "OtherOperationCount",
            "ReadTransferCount",
            "WriteTransferCount",
            "OtherTransferCount",
        )
    ]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", _DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", _DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", _DWORD),
        ("SchedulingClass", _DWORD),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):  # noqa: N801
    _fields_ = [("UIRestrictionsClass", _DWORD)]


class TRUSTEE_W(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("pMultipleTrustee", ctypes.c_void_p),
        ("MultipleTrusteeOperation", ctypes.c_int32),
        ("TrusteeForm", ctypes.c_int32),
        ("TrusteeType", ctypes.c_int32),
        ("ptstrName", ctypes.c_void_p),
    ]


class EXPLICIT_ACCESS_W(ctypes.Structure):  # noqa: N801
    _fields_ = [
        ("grfAccessPermissions", _DWORD),
        ("grfAccessMode", ctypes.c_int32),
        ("grfInheritance", _DWORD),
        ("Trustee", TRUSTEE_W),
    ]


# ---------------------------------------------------------------- DLL 绑定
class _Api:
    """延迟加载的 Win32 函数表（只在 Windows 上实例化）。"""

    def __init__(self) -> None:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        adv = ctypes.WinDLL("advapi32", use_last_error=True)  # type: ignore[attr-defined]
        env = ctypes.WinDLL("userenv", use_last_error=True)  # type: ignore[attr-defined]
        p, vp, u32 = ctypes.POINTER, ctypes.c_void_p, _DWORD

        def bind(dll, name, restype, *argtypes):
            fn = getattr(dll, name)
            fn.restype = restype
            fn.argtypes = list(argtypes)
            return fn

        self.CreateJobObjectW = bind(k32, "CreateJobObjectW", _HANDLE, vp, ctypes.c_wchar_p)
        self.SetInformationJobObject = bind(
            k32, "SetInformationJobObject", _BOOL, _HANDLE, ctypes.c_int32, vp, u32
        )
        self.AssignProcessToJobObject = bind(
            k32, "AssignProcessToJobObject", _BOOL, _HANDLE, _HANDLE
        )
        self.TerminateJobObject = bind(k32, "TerminateJobObject", _BOOL, _HANDLE, ctypes.c_uint32)
        self.TerminateProcess = bind(k32, "TerminateProcess", _BOOL, _HANDLE, ctypes.c_uint32)
        self.ResumeThread = bind(k32, "ResumeThread", u32, _HANDLE)
        self.CloseHandle = bind(k32, "CloseHandle", _BOOL, _HANDLE)
        self.WaitForSingleObject = bind(k32, "WaitForSingleObject", u32, _HANDLE, u32)
        self.GetExitCodeProcess = bind(k32, "GetExitCodeProcess", _BOOL, _HANDLE, p(u32))
        self.InitializeProcThreadAttributeList = bind(
            k32, "InitializeProcThreadAttributeList", _BOOL, vp, u32, u32, p(ctypes.c_size_t)
        )
        self.UpdateProcThreadAttribute = bind(
            k32, "UpdateProcThreadAttribute", _BOOL,
            vp, u32, ctypes.c_size_t, vp, ctypes.c_size_t, vp, vp,
        )
        self.DeleteProcThreadAttributeList = bind(
            k32, "DeleteProcThreadAttributeList", None, vp
        )
        self.CreateProcessW = bind(
            k32, "CreateProcessW", _BOOL,
            ctypes.c_wchar_p, ctypes.c_wchar_p, vp, vp, _BOOL, u32, vp, ctypes.c_wchar_p,
            vp, p(PROCESS_INFORMATION),
        )
        self.LocalFree = bind(k32, "LocalFree", vp, vp)

        self.CreateAppContainerProfile = bind(
            env, "CreateAppContainerProfile", _HRESULT,
            ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_wchar_p, vp, u32, p(vp),
        )
        self.DeriveAppContainerSidFromAppContainerName = bind(
            env, "DeriveAppContainerSidFromAppContainerName", _HRESULT, ctypes.c_wchar_p, p(vp)
        )

        self.FreeSid = bind(adv, "FreeSid", vp, vp)
        self.GetNamedSecurityInfoW = bind(
            adv, "GetNamedSecurityInfoW", u32,
            ctypes.c_wchar_p, ctypes.c_int32, u32, vp, vp, p(vp), vp, p(vp),
        )
        self.SetEntriesInAclW = bind(
            adv, "SetEntriesInAclW", u32, u32, p(EXPLICIT_ACCESS_W), vp, p(vp)
        )
        self.SetNamedSecurityInfoW = bind(
            adv, "SetNamedSecurityInfoW", u32,
            ctypes.c_wchar_p, ctypes.c_int32, u32, vp, vp, vp, vp,
        )
        self.GetEffectiveRightsFromAclW = bind(
            adv, "GetEffectiveRightsFromAclW", u32, vp, p(TRUSTEE_W), p(u32)
        )
        self.ConvertStringSidToSidW = bind(
            adv, "ConvertStringSidToSidW", _BOOL, ctypes.c_wchar_p, p(vp)
        )


_api: _Api | None = None
_api_lock = threading.Lock()
_granted: set[tuple[str, int]] = set()


def _get_api() -> _Api:
    global _api
    with _api_lock:
        if _api is None:
            _api = _Api()
        return _api


def _win_error(what: str) -> OSError:
    code = ctypes.get_last_error()  # type: ignore[attr-defined]
    return OSError(code, f"{what} 失败（Win32 错误 {code}）")


# ---------------------------------------------------------------- AppContainer
class _ContainerSid:
    """AppContainer 的 SID（进程内缓存；配置文件跨进程复用）。"""

    _sid: ctypes.c_void_p | None = None
    _lock = threading.Lock()

    @classmethod
    def get(cls) -> ctypes.c_void_p:
        with cls._lock:
            if cls._sid is not None:
                return cls._sid
            api = _get_api()
            sid = ctypes.c_void_p()
            hr = api.CreateAppContainerProfile(
                APP_CONTAINER_NAME,
                "dbchat compute sandbox",
                "dbchat 计算与绘图的隔离环境（无网络、无用户文件访问）",
                None,
                0,
                ctypes.byref(sid),
            )
            if hr == _HRESULT_ALREADY_EXISTS:
                hr = api.DeriveAppContainerSidFromAppContainerName(
                    APP_CONTAINER_NAME, ctypes.byref(sid)
                )
            if hr != 0 or not sid.value:
                raise OSError(hr, f"创建 AppContainer 失败（HRESULT {hr & 0xFFFFFFFF:#010x}）")
            cls._sid = sid
            return sid


def _trustee(sid: ctypes.c_void_p) -> TRUSTEE_W:
    return TRUSTEE_W(None, 0, _TRUSTEE_IS_SID, _TRUSTEE_IS_UNKNOWN, sid)


def _has_rights(api: _Api, dacl: ctypes.c_void_p, sid: ctypes.c_void_p, access: int) -> bool:
    trustee = _trustee(sid)
    rights = _DWORD(0)
    err = api.GetEffectiveRightsFromAclW(dacl, ctypes.byref(trustee), ctypes.byref(rights))
    return err == 0 and rights.value & access == access


def _all_packages_have(api: _Api, dacl: ctypes.c_void_p, access: int) -> bool:
    sid = ctypes.c_void_p()
    if not api.ConvertStringSidToSidW(_ALL_APPLICATION_PACKAGES, ctypes.byref(sid)):
        return False
    try:
        return _has_rights(api, dacl, sid, access)
    finally:
        api.LocalFree(sid)


def grant(path: Path, access: int, *, remember: bool = True) -> None:
    """给 AppContainer 授予目录（含子项，可继承）的访问权限。已有权限时不重复改写。

    `SetNamedSecurityInfoW` 会把可继承 ACE 传播到整棵目录树，对大的 site-packages
    要几秒 —— 所以先查有效权限，只在缺权限时写一次。装在 Program Files 里的
    Python（普通用户改不了 ACL）默认已授予 "ALL APPLICATION PACKAGES"，同样算可用。

    `remember=False` 用于每次运行新建的工作目录：路径不会重复，记下来只会让缓存无限增长。
    """
    key = (str(path).lower(), access)
    if key in _granted:
        return
    api = _get_api()
    sid = _ContainerSid.get()
    dacl = ctypes.c_void_p()
    descriptor = ctypes.c_void_p()
    err = api.GetNamedSecurityInfoW(
        str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION,
        None, None, ctypes.byref(dacl), None, ctypes.byref(descriptor),
    )
    if err != 0:
        raise OSError(err, f"读取 {path} 的权限失败（Win32 错误 {err}）")
    try:
        if _has_rights(api, dacl, sid, access) or _all_packages_have(api, dacl, access):
            if remember:
                _granted.add(key)
            return
        entry = EXPLICIT_ACCESS_W(
            access, _GRANT_ACCESS, _SUB_CONTAINERS_AND_OBJECTS_INHERIT, _trustee(sid)
        )
        new_dacl = ctypes.c_void_p()
        err = api.SetEntriesInAclW(1, ctypes.byref(entry), dacl, ctypes.byref(new_dacl))
        if err != 0:
            raise OSError(err, f"构造 {path} 的权限失败（Win32 错误 {err}）")
        try:
            err = api.SetNamedSecurityInfoW(
                str(path), _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None, new_dacl, None
            )
            if err == _ERROR_ACCESS_DENIED:
                raise OSError(
                    err,
                    f"没有权限修改 {path} 的访问控制；请把 Python 装在当前用户可写的位置"
                    "（推荐 uv python install 3.13），或以管理员身份运行一次",
                )
            if err != 0:
                raise OSError(err, f"授予沙箱访问 {path} 失败（Win32 错误 {err}）")
        finally:
            api.LocalFree(new_dacl)
    finally:
        api.LocalFree(descriptor)
    if remember:
        _granted.add(key)


def sandbox_root() -> Path:
    """沙箱工作目录的父目录（AppContainer 对它本身没有任何权限）。

    不能靠"给父目录授权、子目录继承"：Python 3.13 起 `tempfile.mkdtemp` 在 Windows
    上给新目录设置**受保护**的 DACL（只有当前用户、SYSTEM、Administrators），
    不继承父目录的任何 ACE。所以每次运行由 `run_isolated` 单独给它的工作目录授权
    —— 沙箱也就碰不到同一父目录下别的运行的工作目录。
    """
    root = Path(tempfile.gettempdir()) / "dbchat-sandbox"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _runtime_dirs() -> list[Path]:
    """解释器、标准库与 site-packages 所在目录（去重、去包含关系）。"""
    import sysconfig

    candidates = {
        Path(sys.base_prefix).resolve(),
        Path(sys.prefix).resolve(),
        Path(sysconfig.get_path("purelib")).resolve(),
        Path(sysconfig.get_path("platlib")).resolve(),
        Path(base_executable()).resolve().parent,
    }
    ordered = sorted(candidates, key=lambda p: len(str(p)))
    kept: list[Path] = []
    for path in ordered:
        if path.exists() and not any(path.is_relative_to(parent) for parent in kept):
            kept.append(path)
    return kept


def base_executable() -> str:
    """真正的 python.exe：venv 里的 python.exe 只是个启动器，会再起一个子进程
    （作业对象限制了进程数，启动器会直接失败）。"""
    return getattr(sys, "_base_executable", None) or sys.executable


def isolation_error() -> str | None:
    """不可用时返回原因（面向用户），可用返回 None。"""
    if sys.platform != "win32":
        return "当前不是 Windows"
    version = sys.getwindowsversion()  # type: ignore[attr-defined]
    if (version.major, version.minor) < (6, 2):
        return "需要 Windows 8 / Windows Server 2012 或更新版本（AppContainer）"
    try:
        _ContainerSid.get()
        _grant_runtime()
    except OSError as exc:
        return f"无法建立 AppContainer 隔离：{exc}"
    return None


def _grant_runtime() -> None:
    for path in _runtime_dirs():
        grant(path, _FILE_GENERIC_READ_EXECUTE)


def _prepare(
    cwd: Path, stderr_path: Path | None
) -> tuple[contextlib.ExitStack, tuple[int, int, int]]:
    """运行前的阻塞准备（改 ACL、开文件），在工作线程里调用。

    授权：运行时只读、可执行；`cwd` 是本次运行唯一可写的目录。然后打开子进程的
    三个标准流（可继承句柄 stdin / stdout / stderr）：输入输出接 NUL，标准错误写进
    `stderr_path`（缺省也接 NUL）。父进程这边的句柄由调用方在进程创建后关掉。
    """
    import msvcrt

    _grant_runtime()
    grant(cwd, _FILE_ALL_ACCESS, remember=False)
    stack = contextlib.ExitStack()
    try:
        stdin = stack.enter_context(open(os.devnull, "rb"))  # noqa: SIM115 - 由 stack 关闭
        stdout = stack.enter_context(open(os.devnull, "wb"))  # noqa: SIM115
        stderr = stack.enter_context(open(stderr_path, "wb")) if stderr_path else stdout  # noqa: SIM115
        handles = tuple(
            msvcrt.get_osfhandle(f.fileno())  # type: ignore[attr-defined]
            for f in (stdin, stdout, stderr)
        )
        for handle in set(handles):
            os.set_handle_inheritable(handle, True)  # type: ignore[attr-defined]
    except BaseException:
        stack.close()
        raise
    return stack, (handles[0], handles[1], handles[2])


# ---------------------------------------------------------------- 运行
@dataclass(slots=True)
class IsolatedRun:
    exit_code: int | None
    timed_out: bool


def _environment_block(env: dict[str, str]) -> ctypes.Array:
    items = sorted(env.items(), key=lambda kv: kv[0].upper())
    text = "\0".join(f"{k}={v}" for k, v in items) + "\0"
    return ctypes.create_unicode_buffer(text)  # 末尾自带一个 NUL → 双 NUL 结尾


def _limits(cpu_s: int, memory_bytes: int) -> JOBOBJECT_EXTENDED_LIMIT_INFORMATION:
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    basic = info.BasicLimitInformation
    basic.LimitFlags = (
        _JOB_OBJECT_LIMIT_PROCESS_TIME
        | _JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | _JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION
        | _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    basic.PerProcessUserTimeLimit = max(1, cpu_s) * 10_000_000  # 100ns 为单位
    basic.ActiveProcessLimit = 1
    if memory_bytes > 0:
        basic.LimitFlags |= _JOB_OBJECT_LIMIT_PROCESS_MEMORY
        info.ProcessMemoryLimit = memory_bytes
    return info


def _spawn(
    argv: list[str],
    env: dict[str, str],
    cwd: Path,
    cpu_s: int,
    memory_bytes: int,
    stdio: tuple[int, int, int],
):
    """以挂起状态在 AppContainer 里创建进程，放进作业对象后再恢复。

    `stdio` 是 (stdin, stdout, stderr) 三个可继承句柄。句柄白名单保证子进程只继承
    它们 —— 父进程里别的可继承句柄（套接字、管道）一个也带不进沙箱。
    """
    api = _get_api()
    sid = _ContainerSid.get()

    job = api.CreateJobObjectW(None, None)
    if not job:
        raise _win_error("CreateJobObjectW")
    try:
        info = _limits(cpu_s, memory_bytes)
        if not api.SetInformationJobObject(
            job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        ):
            raise _win_error("设置作业对象资源上限")
        ui = JOBOBJECT_BASIC_UI_RESTRICTIONS(_JOB_OBJECT_UILIMIT_ALL)
        if not api.SetInformationJobObject(
            job, _JOB_OBJECT_BASIC_UI_RESTRICTIONS, ctypes.byref(ui), ctypes.sizeof(ui)
        ):
            raise _win_error("设置作业对象界面限制")

        size = ctypes.c_size_t(0)
        api.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(size))
        attributes = ctypes.create_string_buffer(size.value)
        if not api.InitializeProcThreadAttributeList(attributes, 2, 0, ctypes.byref(size)):
            raise _win_error("InitializeProcThreadAttributeList")
        try:
            caps = SECURITY_CAPABILITIES(sid, None, 0, 0)
            if not api.UpdateProcThreadAttribute(
                attributes, 0, _PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                ctypes.byref(caps), ctypes.sizeof(caps), None, None,
            ):
                raise _win_error("UpdateProcThreadAttribute(SECURITY_CAPABILITIES)")
            # 白名单里不能有重复句柄（stdout 与 stderr 可能都是 NUL）
            unique = list(dict.fromkeys(stdio))
            inherited = (_HANDLE * len(unique))(*unique)
            if not api.UpdateProcThreadAttribute(
                attributes, 0, _PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                ctypes.byref(inherited), ctypes.sizeof(inherited), None, None,
            ):
                raise _win_error("UpdateProcThreadAttribute(HANDLE_LIST)")
            startup = STARTUPINFOEXW()
            startup.StartupInfo.cb = ctypes.sizeof(startup)
            startup.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
            startup.StartupInfo.hStdInput = stdio[0]
            startup.StartupInfo.hStdOutput = stdio[1]
            startup.StartupInfo.hStdError = stdio[2]
            startup.lpAttributeList = ctypes.cast(attributes, ctypes.c_void_p)
            info_out = PROCESS_INFORMATION()
            command_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
            environment = _environment_block(env)
            if not api.CreateProcessW(
                None,
                ctypes.cast(command_line, ctypes.c_wchar_p),
                None,
                None,
                True,  # 只继承上面白名单里的句柄
                _EXTENDED_STARTUPINFO_PRESENT
                | _CREATE_SUSPENDED
                | _DETACHED_PROCESS
                | _CREATE_UNICODE_ENVIRONMENT,
                ctypes.cast(environment, ctypes.c_void_p),
                str(cwd),
                ctypes.byref(startup),
                ctypes.byref(info_out),
            ):
                raise _win_error("在 AppContainer 中创建进程")
        finally:
            api.DeleteProcThreadAttributeList(attributes)

        if not api.AssignProcessToJobObject(job, info_out.hProcess):
            error = _win_error("把进程放入作业对象")
            api.TerminateProcess(info_out.hProcess, 1)
            api.CloseHandle(info_out.hThread)
            api.CloseHandle(info_out.hProcess)
            raise error
        api.ResumeThread(info_out.hThread)
        api.CloseHandle(info_out.hThread)
        return job, info_out.hProcess
    except BaseException:
        api.CloseHandle(job)
        raise


async def _wait_exit(api: _Api, process: int, timeout_s: float) -> bool:
    """轮询等进程退出（不阻塞事件循环）。按时退出返回 True。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while True:
        state = api.WaitForSingleObject(process, 0)
        if state == _WAIT_OBJECT_0:
            return True
        if state != _WAIT_TIMEOUT:
            raise _win_error("等待沙箱进程")
        if loop.time() >= deadline:
            return False
        await asyncio.sleep(0.02)


async def run_isolated(
    argv: list[str],
    *,
    env: dict[str, str],
    cwd: Path,
    timeout_s: float,
    cpu_s: int,
    memory_bytes: int,
    stderr_path: Path | None = None,
) -> IsolatedRun:
    """运行并等待结束；超时或被取消时终止整个作业。

    `cwd` 是本次运行唯一可写的目录（这里给 AppContainer 授权）。子进程的标准错误
    写进 `stderr_path`（缺省丢弃）。
    """
    api = _get_api()
    stdio, handles = await anyio.to_thread.run_sync(_prepare, cwd, stderr_path)
    with stdio:
        job, process = _spawn(argv, env, cwd, cpu_s, memory_bytes, handles)
    try:
        try:
            exited = await _wait_exit(api, process, timeout_s)
        finally:
            # 超时、取消、异常时终止整个作业（正常结束时是空操作），并等进程真正退出：
            # 否则它还占着工作目录里的文件，调用方删不掉目录。
            api.TerminateJobObject(job, 1)
            with anyio.CancelScope(shield=True), contextlib.suppress(OSError):
                await _wait_exit(api, process, 5.0)
        code = _DWORD(0)
        exit_code = int(code.value) if api.GetExitCodeProcess(process, ctypes.byref(code)) else None
        if exit_code == _STILL_ACTIVE:
            exit_code = None
        return IsolatedRun(exit_code=exit_code, timed_out=not exited)
    finally:
        api.CloseHandle(process)
        api.CloseHandle(job)


def environment(workdir: Path, pythonpath: str) -> dict[str, str]:
    """沙箱子进程的最小环境变量（Windows）。"""
    # Windows 的环境变量名不区分大小写（os.environ 统一成大写）。
    system_root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return {
        "SystemRoot": system_root,
        "windir": os.environ.get("WINDIR", system_root),
        "PATH": os.pathsep.join(
            [str(Path(base_executable()).parent), str(Path(system_root) / "System32")]
        ),
        "TEMP": str(workdir),
        "TMP": str(workdir),
        "USERPROFILE": str(workdir),
        "HOME": str(workdir),
        "LOCALAPPDATA": str(workdir),
        "APPDATA": str(workdir),
        "MPLCONFIGDIR": str(workdir / ".mplconfig"),
        "PYTHONPATH": pythonpath,
        "PYTHONHASHSEED": "0",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
    }
