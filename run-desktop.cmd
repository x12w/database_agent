@echo off
chcp 65001 >nul
rem 数问DataMind 桌面应用（Windows，源码运行）：准备环境、构建界面并打开 Electron 窗口。需要 Node.js 22+。
call "%~dp0run.cmd" desktop %*
