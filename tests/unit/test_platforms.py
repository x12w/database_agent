"""三个平台的隔离后端里，能在任何系统上验证的部分。

真正的隔离效果（Seatbelt / AppContainer 是否拦得住）只能在对应系统上跑
`test_sandbox.py`；这里守住不依赖系统调用的部分：Seatbelt 配置的内容、
Windows 结构体在 x64 上的布局、macOS 内存看门狗的判定、不支持平台的降级。
"""

from __future__ import annotations

import ctypes
import os
from pathlib import Path

import pytest

from dbchat.tools import sandbox, sandbox_macos, sandbox_windows

# ---------------------------------------------------------------- Seatbelt


def _profile(tmp_path: Path) -> tuple[str, str, str]:
    workdir = tmp_path / "work"
    workdir.mkdir()
    runtime = tmp_path / "py"
    runtime.mkdir()
    profile = sandbox_macos.seatbelt_profile(workdir, [str(runtime), ""])
    return profile, os.path.realpath(workdir), os.path.realpath(runtime)


def test_seatbelt_profile_denies_what_bubblewrap_denies(tmp_path: Path) -> None:
    profile, work, runtime = _profile(tmp_path)
    lines = profile.splitlines()
    assert lines[:2] == ["(version 1)", "(allow default)"]
    for rule in ("(deny network*)", "(deny process-fork)", "(deny signal (target others))"):
        assert rule in lines
    write_rule = next(line for line in lines if line.startswith("(deny file-write*"))
    assert f'(subpath "{work}")' in write_rule
    assert runtime not in write_rule  # 运行时只读
    exec_rule = next(line for line in lines if line.startswith("(deny process-exec"))
    assert f'(subpath "{runtime}")' in exec_rule
    read_rule = next(line for line in lines if line.startswith("(deny file-read-data"))
    assert '(subpath "/Users")' in read_rule and f'(subpath "{work}")' in read_rule
    # 临时目录（每个用户的 $TMPDIR 与全系统共享的 /tmp）同样读不到
    for root in ("/private/var/folders", "/private/tmp", "/private/var/tmp"):
        assert f'(subpath "{root}")' in read_rule
    assert profile.count("(") == profile.count(")")


def test_seatbelt_profile_quotes_paths(tmp_path: Path) -> None:
    odd = tmp_path / 'we"ird\\dir'
    odd.mkdir()
    profile = sandbox_macos.seatbelt_profile(odd, [])
    assert 'we\\"ird\\\\dir' in profile
    assert profile.count("(") == profile.count(")")


def test_seatbelt_command_shape(tmp_path: Path) -> None:
    argv = sandbox_macos.command("/opt/py/bin/python3", tmp_path, ["/opt/py"])
    assert argv[0] == sandbox_macos.SANDBOX_EXEC and argv[1] == "-p"
    assert argv[3] == "/opt/py/bin/python3"


@pytest.mark.asyncio
async def test_memory_watchdog_kills_when_over_limit() -> None:
    readings = iter([10, 20, 2_000])
    killed: list[bool] = []
    exceeded = await sandbox_macos.watch_memory(
        1, 1_000, lambda: killed.append(True), read=lambda pid: next(readings), interval_s=0
    )
    assert exceeded and killed == [True]


@pytest.mark.asyncio
async def test_memory_watchdog_stops_when_process_is_gone() -> None:
    readings = iter([10, None])
    exceeded = await sandbox_macos.watch_memory(
        1, 1_000, lambda: pytest.fail("不该杀"), read=lambda pid: next(readings), interval_s=0
    )
    assert not exceeded
    assert not await sandbox_macos.watch_memory(1, 0, lambda: None, read=lambda pid: 1)


# ---------------------------------------------------------------- Windows

_X64_SIZES = {
    "SECURITY_CAPABILITIES": 24,
    "STARTUPINFOW": 104,
    "STARTUPINFOEXW": 112,
    "PROCESS_INFORMATION": 24,
    "IO_COUNTERS": 48,
    "JOBOBJECT_BASIC_LIMIT_INFORMATION": 64,
    "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": 144,
    "JOBOBJECT_BASIC_UI_RESTRICTIONS": 4,
    "TRUSTEE_W": 32,
    "EXPLICIT_ACCESS_W": 48,
}


@pytest.mark.skipif(ctypes.sizeof(ctypes.c_void_p) != 8, reason="布局按 64 位 Windows 校验")
@pytest.mark.parametrize(("name", "size"), sorted(_X64_SIZES.items()))
def test_windows_structs_match_x64_layout(name: str, size: int) -> None:
    """结构体字段全用定宽类型，在 64 位 Linux 上的大小就等于 Windows x64 上的大小。"""
    assert ctypes.sizeof(getattr(sandbox_windows, name)) == size


def test_windows_environment_is_confined_to_workdir(tmp_path: Path) -> None:
    env = sandbox_windows.environment(tmp_path, "site-packages")
    for key in ("TEMP", "TMP", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA"):
        assert env[key] == str(tmp_path)
    assert env["PYTHONNOUSERSITE"] == "1"
    assert env["PYTHONPATH"] == "site-packages"
    assert not any(name.upper().endswith(("KEY", "TOKEN", "PASSWORD")) for name in env)


# ---------------------------------------------------------------- 平台降级


def test_unsupported_platform_reports_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox.sys, "platform", "sunos5")
    status = sandbox.isolation_status()
    assert not status.available
    assert "sunos5" in status.reason


def test_cjk_fallback_covers_each_platform() -> None:
    fonts = set(sandbox.CJK_FONT_FALLBACK)
    assert {"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"} <= fonts
    assert sandbox.CJK_FONT_FALLBACK[-1] == "DejaVu Sans"
