@echo off
chcp 65001 >nul
setlocal
rem 数问DataMind 启动脚本（Windows）：准备环境并启动 Web 服务。
rem   run.cmd                 浏览器打开 http://localhost:8000
rem   run.cmd --port 8010     换端口
rem   run.cmd setup           只准备环境，不启动
rem 全部逻辑在 run.py；这里只负责找一个 Python 3 来运行它。
cd /d "%~dp0"

if exist "venv\Scripts\python.exe" (
    "venv\Scripts\python.exe" run.py %*
    goto done
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 run.py %*
    goto done
)
where uv >nul 2>nul
if not errorlevel 1 (
    uv run --no-project --python 3.13 run.py %*
    goto done
)
where python >nul 2>nul
if not errorlevel 1 (
    python run.py %*
    goto done
)
echo [错误] 找不到 Python。请安装 uv（https://docs.astral.sh/uv/，会自动下载 Python 3.13）或 Python 3.13（安装时勾选 py 启动器）。
cmd /c exit 1

:done
rem 双击运行时出错，窗口不要一闪而过。
if errorlevel 1 pause
endlocal
