#!/usr/bin/env bash
# 数问DataMind 桌面应用（Linux / macOS，源码运行）：准备环境、构建界面并打开 Electron 窗口。
# 需要 Node.js 22+。逻辑在 run.py 的 desktop 子命令里。
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec ./run.sh desktop "$@"
