"""Stage a clean, relocatable interpreter and only the application source."""
import argparse
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "desktop" / "runtime"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--windows", action="store_true", help="Build for Windows x64")
    windows = parser.parse_args().windows or sys.platform == "win32"
    system = "win32" if windows else sys.platform
    if system not in {"linux", "darwin", "win32"}:
        raise SystemExit("Unsupported desktop platform")
    if TARGET.exists():
        shutil.rmtree(TARGET)
    python = TARGET / "python"
    TARGET.mkdir()
    # A fresh install prevents local site-packages, .pth files and editable
    # environments from being copied into a release.
    request = "cpython-3.13-windows-x86_64-none" if windows else "cpython-3.13"
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["uv", "python", "install", "--no-bin", "--install-dir", tmp, request], check=True)
        base, = [p for p in Path(tmp).glob("cpython-*") if p.is_dir() and not p.is_symlink()]
        for name in (["DLLs", "Lib", "LICENSE.txt", *[p.name for p in base.glob("*.dll")], "python.exe"]
                     if windows else ["lib", "bin/python3.13"]):
            src, dest = base / name, python / name
            if src.is_dir():
                shutil.copytree(src, dest, symlinks=True, ignore=shutil.ignore_patterns(
                    "site-packages", "__pycache__", "*.pyc", "idlelib", "tkinter", "ensurepip"))
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
        version = base.name
    packages = python / ("Lib" if windows else "lib/python3.13") / "site-packages"
    requirements = ROOT / ("desktop/requirements-runtime.txt" if system == "linux" else "requirements-web.txt")
    target_args = ["--python-platform", "x86_64-pc-windows-msvc", "tzdata", "colorama"] if windows else []
    subprocess.run(["uv", "pip", "install", "--python-version", "3.13", "--target", str(packages),
                    *target_args, "-r", str(requirements)], check=True)
    # uv may leave absolute build-machine paths in generated console scripts.
    shutil.rmtree(packages / "bin", ignore_errors=True)
    shutil.rmtree(packages / "Scripts", ignore_errors=True)
    source = ROOT / "src" / "dbchat"
    for pattern in ("**/*.py", "storage/migrations/*.sql"):
        for src in source.glob(pattern):
            dest = TARGET / "src" / "dbchat" / src.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    shutil.copy2(ROOT / "pyproject.toml", TARGET / "pyproject.toml")
    for path in TARGET.rglob("*"):
        if path.is_symlink() and (not path.resolve().is_relative_to(TARGET) or not path.exists()):
            raise ValueError(f"Non-portable link: {path.relative_to(TARGET)}")
        if path.name.lower() in {".env", "preferences.json", "profiles.json", "model.key"}:
            raise ValueError("Private configuration in runtime")
    (TARGET / "platform.txt").write_text(f"{system} {'x64' if windows else platform.machine()} {version}\n")


if __name__ == "__main__":
    main()
