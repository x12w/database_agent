#!/usr/bin/env bash
# 数问DataMind 启动脚本（Linux / macOS）：准备环境并启动 Web 服务。
#
#   ./run.sh                 # http://localhost:8000
#   ./run.sh --port 8010     # 换端口（也可用环境变量 PORT）
#   ./run.sh setup           # 只准备环境，不启动
#
# 全部逻辑在 run.py（Windows 的 run.cmd 也调用它）；这里只负责找一个 Python 3 来运行它。
# 项目本身固定跑在 venv/ 里的 Python 3.13 上，run.py 会自动创建。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [ -x venv/bin/python ]; then
    exec venv/bin/python run.py "$@"
fi
for candidate in python3.13 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        exec "$candidate" run.py "$@"
    fi
done
if command -v uv >/dev/null 2>&1; then
    exec uv run --no-project --python 3.13 run.py "$@"
fi
echo "[错误] 找不到 Python 3。请安装 uv（https://docs.astral.sh/uv/，会自动下载 Python 3.13）或 Python 3.13。" >&2
exit 1
