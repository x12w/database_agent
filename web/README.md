# 数问DataMind 前端

自然语言数据库查询助手的前端（Vue 3 + Vite + TypeScript）。

**无 CDN 依赖**：markdown 渲染器（`marked`）与 sanitizer（`dompurify`）是本地
npm 依赖，字体走系统字体栈。离线机器上 `npm install` 之后即可开发与构建。

## 命令

```bash
npm install          # 安装依赖
npm run dev          # 开发服务器 http://localhost:5173（/api 代理到 :8000）
npm run build        # 类型检查 + 生产构建 → web/dist
npm run preview      # 预览构建产物
npm run typecheck    # 只做类型检查（vue-tsc --noEmit）
npm test             # 归约层单元测试（node --test，无需浏览器）
npm run smoke        # 渲染冒烟测试（Node 里 SSR 真实组件，检查渲染出的 HTML）
npm run check:types  # 事件契约漂移检查（读后端 pydantic 源码）
```

`npm run build` 会先跑 `vue-tsc --noEmit`，类型不过就不产出构建物。

## 路由

| 路径 | 内容 |
| --- | --- |
| `/` | 查询界面（agent 执行过程 + 回答 + 会话历史 + 表筛选） |
| `/admin` | 管理面板（待回答 / 已回答 / 数据库探索） |
| `/settings` | 应用设置（模型服务、超时、查询限制等） |
| `/dev` | **开发夹具**：无后端预览执行过程 |

这些路径都需要服务端回落到 `index.html`（构建产物是单页应用）。

### 无后端预览：`/dev`

`/dev` 把合成的事件序列喂进与线上**完全相同**的归约函数与组件，因此看到的就是
后端接上以后的真实渲染。两条通道各有夹具，用顶部开关切换：

| 通道 | 归约 | 组件 | 夹具 |
| --- | --- | --- | --- |
| 查询通道 | `core/run.ts` 的 `applyEvent` + `core/timeline.ts` | `RunView` / `AgentProcess` / `StageStepper` / `TimelineItem` | `dev/fixture.ts` |
| 探索通道（管理面板） | `core/explore.ts` 的 `applyExploreEvent` | `ExploreStage` | `dev/exploreFixture.ts` |

页面顶部可以：

- 选择场景（查询：长任务/需要用户确认/失败/短任务；探索：全库扫描/探索中断）；
- 调倍速（1×–16×）、播放 / 暂停 / 单步 / 跳到结尾 / 重置；
- 观察运行中的样子：顶部"此刻在做什么"、阶段进度条、阶段 ⊃ 子步骤 ⊃ 动作的时间线、
  滴答的耗时、流式的思考文本；
- 探索通道还能看到管理面板的样子：进度条（带当前表）、就地冒出的问答卡片
  （推测 / 样本值 / 上下文表）、去重命中展示已有答案、收尾时"等待管理员回答"。
  夹具里卡片是只读的，不会真的提交。

夹具的事件字段与 `src/dbchat/events/chat.py` / `explore.py` 一一对应。

也可以用 URL 直接驱动，便于截图或自动化：

```
/dev?fixture=long&speed=8&play=1               # 查询通道：播放（8 倍速）
/dev?fixture=failed&jump=1                     # 查询通道：直接跳到结尾
/dev?channel=explore&fixture=scan&play=1       # 探索通道：全库扫描
/dev?channel=explore&fixture=failed&jump=1     # 探索通道：探索中断
/dev                                           # 场景：chat / question / failed / fast
```

管理面板（`/admin`）本身需要后端提供问题列表与探索流；没有后端时用上面
`channel=explore` 的夹具看它的渲染。

## agent 在做什么：三层进度

查询通道把一次回答拆成三层，每层都有开始与结束事件，界面上任何时刻都有一行在"转"：

| 层 | 事件 | 例子 | 说明 |
| --- | --- | --- | --- |
| 阶段 | `stage.started` / `stage.finished` | 理解问题 → 查询数据 → 进行计算 → 生成图表 → 组织回答 | 计划来自 `run.started.stages`，没走到的阶段结束后标"跳过" |
| 子步骤 | `phase.started` / `phase.finished` | 读取数据库结构、分析问题意图、制定查询计划、编写并执行查询、检查结果是否充分 | 填补模型"想"的空档；`ok=false` 显示为黄色提醒（如"结果还不够"），不是红色失败 |
| 动作 | `activity.started` / `activity.finished` | 查询数据 · `exam_records、departments` | 一次工具调用；目标只给表名这类名词，绝不给 SQL |

视图层只读 `core/timeline.ts` 的三个纯函数：

- `currentFocus(run)` —— 此刻在做什么（标题、所在位置、正在执行的动作、最新思考、计时），
  驱动卡片顶部与输入框上方的状态条；
- `stageProgress(run)` —— 阶段进度条（完成 / 进行中 / 未开始 / 跳过 / 已停止）；
- `buildTimeline(run)` —— 按 `parentId` 组装的步骤树。

运行中时间线展开、回答开始流出后自动收起成一行 `已完成 N 步 · 12.4s`；失败时保持展开，
让人看到停在哪一步。用户主动停止不算失败：没做完的步骤标为"已停止"（中性灰），
卡片按钮是"重新回答"。

界面有深色 / 浅色两套主题（顶栏右侧切换，存在 `localStorage`），颜色全部来自
`styles/theme.css` 的变量；组件里不写死颜色。

## 目录结构

```
src/
  api/          # 后端路径与请求（endpoints.ts 是路径的唯一来源）
    endpoints.ts   所有 /api 路径
    client.ts      fetch 封装 + 中文错误文案
    sse.ts         自写的 SSE 分帧读取器（不用 EventSource：它会自动重连）
    chat.ts / admin.ts / databases.ts
  core/run.ts      # 聊天事件 → 步骤流 的纯函数归约（不 import Vue，可被 node 直接测试）
  core/timeline.ts # 步骤流 → 视图模型：此刻在做什么 / 阶段进度 / 步骤树（同上）
  core/explore.ts  # 探索事件 → 管理面板状态 的纯函数归约（同上）
  types/
    events.ts   # 两条通道事件契约的 TS 镜像（手写，由 scripts/check-types.mjs 校验漂移）
    api.ts      # HTTP 响应形状
  stores/       # chat（会话/流）/ databases（连接状态）
  composables/  # useTicker（共享时钟）/ useFixturePlayer（/dev 回放器）/ useTheme（主题）
  components/   # 执行过程（AgentProcess / StageStepper / TimelineItem）、探索面板与各个弹层
    icons.ts       图标路径与"步骤 → 图标/色调"的映射（Icon.vue 只渲染这里的常量）
  views/        # ChatView / AdminView / SettingsView / FixtureView
  dev/          # fixture.ts（聊天）/ exploreFixture.ts（探索）
scripts/check-types.mjs     # 契约漂移检查
test/eventStore.test.ts     # 聊天归约层测试
test/explore.test.ts        # 探索归约层测试
```

## 事件契约与漂移检查

线上事件有**两条通道**，前端在 `src/types/events.ts` 里手工镜像它们：

| 通道 | 契约 | 读者 | 镜像 | 归约 |
| --- | --- | --- | --- | --- |
| 聊天 | `src/dbchat/events/chat.py`（`ChatEvent`） | 提问的普通用户 | `ChatEvent` | `core/run.ts` |
| 探索 | `src/dbchat/events/explore.py`（`ExploreEvent`） | 管理员 | `ExploreEvent` | `core/explore.ts` |

两条通道的差别是刻意的：聊天事件只带用户看得懂的名词（动作目标里的表名、
需要用户确认的那一列），探索事件**必须**带上完整的表名列名、样本值、上下文与
agent 的推测 —— 否则管理员无从判断该怎么回答。
前端不做"猜测式渲染"：契约里没有的字段，界面上就不会出现。

两个归约函数的 `type` 分发都是**穷尽 switch**，`default` 分支调用 `assertNever`。
后端新增事件而前端没处理时，`ev` 无法收窄成 `never`，**编译失败**。

`npm run check:types` 用纯文本解析读 pydantic 模型，对**两条通道**都比对事件
清单、字段名，再加上枚举成员、中文标签表与 `RETRYABLE_ERRORS`；有漂移时退出码 1。
不需要 Python 工具链，也不引入 codegen 依赖。

```bash
$ npm run check:types
✔ 事件契约无漂移（chat 15 + explore 5 = 20 种事件，4 个模型）
  python: src/dbchat/events/chat.py + src/dbchat/events/explore.py + src/dbchat/events/base.py
  ts:     web/src/types/events.ts
```

注入故障自测（不动真文件）：把 `src/dbchat/events/` 复制到别处改坏，再指过去：

```bash
cp -r src/dbchat/events /tmp/fault/src/dbchat/events   # 然后改 /tmp/fault 里的某处
DBCHAT_CONTRACT_ROOT=/tmp/fault npm run check:types    # 改名事件 / 增删字段都会被抓到，退出码 1
```

## 界面上刻意不出现的东西

契约里没有的字段，前端不会去"猜"一个显示方式。具体地：

| 不显示 | 机制 |
| --- | --- |
| 原始 SQL | 只可能存在于 `activity.finished.sql_preview`，渲染在默认收起的「查看 SQL」折叠块里；后端默认不发这个字段 |
| 原始报错 | 只在 `error_detail` 折叠块里，`run.failed` 默认只显示友好 `message` |
| 阶段/子步骤/动作的内部枚举值 | 只用 `label` 字段，缺失时回落到 `STAGE_LABELS` / `PHASE_LABELS` / `ACTIVITY_LABELS` 的中文；`Stage` / `Phase` / `ActivityKind` 的原始值不进 DOM |
| 轮次上限 | `stage.retried.max_attempts` 不渲染；重试提示只用 `reason`（+ 第几轮），子步骤的 `detail` 也只写"第 N 轮" |
| 工具名 / agent 代号 / 分类枚举 | 契约里不存在，`ChatEvent` 的字段是唯一数据来源 |

单元测试覆盖了这些边界（`test/eventStore.test.ts` 里的「不泄漏」用例）。
注意这些约束只针对**聊天通道**：探索通道的读者是管理员，表名、列名、样本值、
上下文与原始报错都是契约要求带的，管理面板照实展示（原始报错仍默认收起）。

## 流式渲染与 XSS

回答与思考文本在流式过程中一律走 Vue 插值（`{{ }}`，自动转义），**只有**
回答结束之后才交给 `marked` 渲染，且渲染结果必须过 `DOMPurify`。
旧实现 `app/static/app.js:684` 的 `cd.innerHTML += text` 在流式过程中直接
注入未转义的模型输出，这里从结构上不会重现。
