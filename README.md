# dbchat — 自然语言数据库查询 Agent

用中文提问，Agent 自主探索数据库、生成并执行 SQL、必要时计算与绘图，最后用自然语言回答。
支持 **MySQL / PostgreSQL / 达梦(Dameng)**，并预留了人大金仓、openGauss、OceanBase 的接入点。

> 当前状态：v4 重构已完成。旧实现的完整快照保存在 git tag `baseline`，
> 可随时 `git diff baseline` 对照。

## 平台支持

Web 服务与桌面应用都支持 Linux、macOS、Windows。差异只在系统相关的部分：

| 功能 | Linux | macOS | Windows |
| --- | --- | --- | --- |
| 问答、MySQL / PostgreSQL、管理面板、设置 | ✓ | ✓ | ✓ |
| 达梦 | ✓（x86_64 / aarch64） | ✗ 厂商未提供 macOS 驱动 | ✓ x64，需另装达梦客户端 |
| 计算与绘图的隔离沙箱（`run_python`） | bubblewrap | Seatbelt（`sandbox-exec`） | AppContainer + 作业对象 |
| 沙箱不可用时 | 改用固定统计与绘图工具 | 同左 | 同左 |
| 向量知识检索 | ✓ | Apple 芯片 ✓；Intel Mac 退回关键词 | ✓ |
| 桌面安装包 | tar.gz | DMG（本地临时签名） | NSIS 安装程序 |

计算与绘图是"沙箱优先、固定工具兜底"：首次需要计算时探测本系统的隔离后端
（真的在隔离里加载 numpy 与 matplotlib），可用就让模型写 Python 并在沙箱里执行；
不可用就改用不执行任何代码的固定工具（合计、均值、中位数、极值、标准差、
逐行比值与差值；柱状图、折线图、饼图），设置页会说明原因。两条路径都不会退回裸进程执行。

各系统沙箱的边界一致：无网络、只能写本次运行的临时目录、读不到用户目录里的
其他文件、进程数受限（macOS / Windows 不允许再起子进程）、有 CPU 时间与内存上限。几点差异：

* **Linux**：需要 `bubblewrap`，且内核允许非特权用户命名空间
  （Ubuntu 24.04 默认的 AppArmor 限制会让探测失败，此时自动改用固定工具）。
* **macOS**：系统不执行 `RLIMIT_AS`，内存上限由父进程按常驻内存轮询兜底。
* **Windows**：首次使用会给 Python 运行时目录（解释器、标准库、site-packages）
  添加 AppContainer 的只读与执行权限，并在 `%TEMP%\dbchat-sandbox` 下创建工作目录。
  Python 若装在 `Program Files` 下，系统通常已授予该权限。

> Windows 与 macOS 的隔离沙箱目前只在 Linux 上做了结构与配置层面的测试，
> 尚未在真机上跑完整的 `tests/unit/test_sandbox.py`；探测不通过时会自动使用固定工具。

## 桌面应用（macOS、Windows、Linux）

安装包内置 Electron、Python、数据库驱动和绘图库。使用时需要可访问的模型服务和数据库。演示库、个人密钥、会话记录均单独配置。

| 系统 | 安装与启动 | 默认数据目录 |
| --- | --- | --- |
| macOS | 打开与芯片匹配的 DMG，将 dbchat 拖入应用程序 | `~/Library/Application Support/dbchat/data` |
| Windows x64 | 运行安装程序，从开始菜单或桌面启动 | `%APPDATA%\dbchat\data` |
| Linux | 解压 tar.gz，运行 `start-dbchat.sh` | `~/.config/dbchat/data` |

首次启动进入设置。填写模型地址、模型名和自己的密钥，测试连接，保存并应用。再添加只读数据库连接，按需选择本地业务知识和结构文档。返回查询即可提问。更改设置后，本地引擎会重启并保留会话。

桌面端使用独立数据目录，忽略服务端的 `.env`。模型密钥以明文保存在本机 `preferences.json`，数据库连接保存在本机 SQLite 中。请勿分发数据目录。macOS 和 Linux 将目录权限设为 0700，模型配置文件权限设为 0600。Windows 使用当前用户目录的访问权限。

桌面引擎仅监听本机随机端口。主进程持有临时令牌，界面通过固定的 `dbchat://app` 地址访问。独立包使用关键词知识检索。各系统的安装包都包含 MySQL、PostgreSQL 驱动；Linux 与 Windows x64 包另含达梦驱动（Windows 上连接达梦还需安装达梦客户端）。计算与绘图按上文"平台支持"的规则选择沙箱或固定工具。

### 构建独立应用包

准备 Node.js 22+、npm 和 uv。制作 Windows 安装包还需将 NSIS 的 `makensis` 加入 PATH。macOS 包在对应架构的 Mac 上构建，采用本地临时签名，未做 Apple 公证。跨平台构建的 Windows 安装程序未签名，交付前应在 Windows 上验证安装、问数、绘图、退出及卸载。

```bash
npm --prefix web ci
npm --prefix desktop ci
npm --prefix desktop test
npm --prefix desktop run dist       # 本机系统，输出到 desktop/release
npm --prefix desktop run dist:win   # Windows x64，也可在 Mac 上执行
```

每次构建会重新编译当前前端。合并新版界面后重新执行对应的构建命令即可。两个目标共享临时运行目录，请顺序构建。只需要应用目录时可运行 `npm --prefix desktop run pack`。

从源码直接运行桌面应用（需要 Node.js 22+，会自动准备 Python 环境并构建界面）：Linux / macOS 执行 `./run-desktop.sh`，Windows 执行 `run-desktop.cmd`。

构建脚本使用全新 CPython 3.13 和指定依赖，仅复制应用源码、迁移脚本和界面资源。打包时检查私有文件名。可将环境变量 `DBCHAT_VERIFY_KEY_FILE` 指向仓库外的单行密钥文件，额外逐文件比对密钥内容。只分发最终安装包。

验证打包版本时，将 `DBCHAT_PACKAGED` 设为 `1`，将 `DBCHAT_ELECTRON` 设为已安装的可执行文件路径，再运行 `npm --prefix desktop run test:app`。测试使用独立临时目录和模拟模型，覆盖首次启动、配置保存、重启和密钥脱敏。真实数据库与模型需另行联调。

## 兼容的 Web 服务模式

项目运行在 Python 3.13 上（dmPython 只发布了 cp313 的安装包）。推荐先装
[uv](https://docs.astral.sh/uv/)，启动器会用它自动下载 Python 3.13；没有 uv 时需要自行安装
Python 3.13（Windows 安装时保留 `py` 启动器）。构建前端需要 Node.js 22+。

```bash
# 1. 配置模型服务与默认数据库（首次启动时若没有 .env，会从模板自动创建）
cp .env.example .env && $EDITOR .env

# 2. 启动：首次自动创建 venv、安装依赖、构建前端；依赖随 pyproject.toml 变化才重装
./run.sh                 # Linux / macOS
./run.sh --port 8010     # 换端口（也可用环境变量 PORT）
./run.sh setup           # 只准备环境，不启动
```

Windows 在项目目录双击 `run.cmd`，或在终端运行 `run.cmd`（参数相同）。
两个入口都只是调用 `run.py`，也可以直接 `python run.py …`。端口被旧的 dbchat
占用时会先停掉它；被其他程序占用则报错退出，不会误杀。

访问 http://localhost:8000 。管理面板在同一服务下的 `/admin`。

> `run_web.py` 与 `start-mac.command` / `start-windows.cmd` 是演示库专用的启动器
> （固定连接演示库、配置保存在用户目录），用法见 `使用说明.txt`。

启动前在 `.env` 设置 `AUTH_ADMIN_TOKEN`（必填）；可用
`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` 生成随机令牌。
浏览器会弹出登录框，用户名为 `admin`，密码为管理员令牌。
如需普通查询角色，另外设置不同的 `AUTH_USER_TOKEN`，用户名为 `user`；
普通角色不能操作管理面板、修改连接或重建缓存。API 客户端也可使用
`Authorization: Bearer <token>`。未配置管理员令牌时接口返回 503；匿名请求返回 401。

默认仅监听 `127.0.0.1`。如需远程访问，应通过 HTTPS 反向代理提供服务，
避免明文传输登录凭据。升级已有安装时，请同时检查原 `.env` 中的 `HOST`。

未配置模型服务时，仍可提问“数据库有哪些表？”等纯结构问题：优先读取缓存，
首次连接则加载数据库结构，不调用模型或启动探索。当前范围内没有可见表时，
会提示检查表筛选、访问权限或建表情况。统计、查询业务数据和绘图等请求仍需配置模型。

## 架构

依赖方向自上而下，禁止反向导入：

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 领域 | `src/dbchat/domain/` | 纯数据模型，零 IO |
| 事件 | `src/dbchat/events/` | 内部事件与线上事件两层契约 |
| 数据库 | `src/dbchat/db/` | 连接、**方言**、内省、SQL 校验、执行 |
| 模型 | `src/dbchat/llm/` | 异步流式客户端与消息格式 |
| 工具 | `src/dbchat/tools/` | 工具注册表（定义唯一来源） |
| Agent | `src/dbchat/agent/` | 唯一的 agent 循环 + 各 agent 配置 |
| 检索 | `src/dbchat/rag/` | 文档索引与检索 |
| 存储 | `src/dbchat/storage/` | SQLite 会话、配置、澄清记录 |
| 用例 | `src/dbchat/usecases/` | 聊天 / 主动探索两条业务流程 |
| 接口 | `src/dbchat/api/` | FastAPI 路由与 SSE |

### 三条硬约束

1. **`db_type` 分支不得出现在 `db/dialects/` 之外。**
   所有方言差异收敛到 `Dialect` 子类。新增一个国产库 = 新建一个模块 + 注册一行。

2. **内部信息不得进入线上事件。**
   `AgentEvent`（内部，可含原始 SQL/工具名/行数据）只能经
   `events/project.py` 投影为 `ChatEvent`（线上）。原始 SQL、工具内部名、
   问题分类枚举不是 `ChatEvent` 的字段，想泄漏必须显式改契约。

3. **异步路径上不得有阻塞调用。**
   DB 驱动、向量编码、网络请求统一走 `anyio.to_thread.run_sync`。

## 开发

```bash
python run.py setup                  # 或手动：uv venv --python 3.13 venv && uv pip install -e ".[dev]"
pytest tests/unit -q                 # 不依赖外部服务（Windows 上的解释器是 venv\Scripts\python.exe）
pytest -m live_mysql -q              # 需要真实数据库
ruff check src tests
```

审计回归测试在 `tests/unit/test_audit_regressions.py`，覆盖匿名/越权请求、
跨站请求、沙箱越界文件与网络访问、SQL 作用域及行数限制、会话历史保护、
RAG 数据库隔离和失败状态传播。前端请求取消竞态由 `web/test/requestRace.test.ts` 覆盖。

SQL 现在必须通过完整解析与只读检查；无法识别的 SQL、未确认只读的函数、
写入型 SELECT 和未授权 schema 会被拒绝，请将查询改写为支持的形式。
MySQL/PostgreSQL 连接默认启用只读事务，达梦在每次业务查询前开启
[只读事务](https://eco.dameng.com/document/dm/zh-cn/pm/management-affairs.html)并在结束后回滚。
PostgreSQL 当前限定业务 schema 为 `public`。连接账号仍应仅拥有所需表的 SELECT 权限，
避免使用 root、超级用户或拥有文件访问权限的账号。

查询流程和文档工具共享应用 RAG 实例；管理员知识使用按数据库隔离的关键词索引，
保存后即时生效，启动时从 SQLite 恢复，不会混入其他数据库的回答。

集成测试需要以下数据库在线（`docker start` 即可）：

| 容器 | 端口 | 用途 |
| --- | --- | --- |
| `mysql-training` | 3307 | 培训考试库 |
| `mysql-ecommerce` | 3308 | 电商库 |
| `postgres-hospital` | 5433 | 医院库 |
| `dameng-db` | 5237 | 达梦 |

## 版本管理说明

`data/` 与 `var/` 下的运行时状态不进版本控制，其中 `profiles.json` 含明文密码，
仓库里只保留脱敏的 `data/profiles.example.json`。

## 工具

| 脚本 | 用途 |
| --- | --- |
| `tools/capture_baseline.py` | 抓取一组标准问题的完整 SSE 事件流（`--path` 指定端点） |
| `tools/compare_runs.py` | 对比两次采集 —— 能同时读新旧两套事件契约 |
| `tools/browser_check.mjs` | 用 CDP 驱动真实浏览器走完一次提问，验证界面端到端可用 |
| `tools/probe_stream.mjs` | 在浏览器里直连 SSE，隔离"后端没发"与"前端没解析" |

`tests/golden/` 是重构前的行为基线，`tests/golden/README.md` 记录了它的覆盖范围
与已知局限（它是"旧行为"的记录，不是"正确行为"的标杆）。
