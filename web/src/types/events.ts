/**
 * 事件契约的 TypeScript 镜像。
 *
 * 手写镜像自 `src/dbchat/events/chat.py`（聊天通道）、
 * `src/dbchat/events/explore.py`（探索通道）与 `src/dbchat/events/base.py`。
 * 漂移由 `node scripts/check-types.mjs` 检查（读 pydantic 模型源码，不依赖 Python）。
 *
 * 约定：线上事件的字段**永远存在**（后端 `model_dump_json(exclude_none=False)`），
 * 可空字段是 `T | null` 而不是可选属性 —— 这样前端不会因为 `undefined` 与 `null`
 * 混淆而写出两套分支。
 *
 * 两条通道的差别是**刻意的**：聊天事件的读者是提问的普通用户，字段里没有表名列名；
 * 探索事件的读者是管理员，必须看到表名、列名、样本值与 agent 的推测。因此探索
 * 事件里出现这些内容不是泄漏，而是契约要求。
 */

// ---------------------------------------------------------------------------
// 枚举（base.py）
// ---------------------------------------------------------------------------

export const EVENT_TYPES = [
  'run.started',
  'stage.started',
  'stage.finished',
  'stage.retried',
  'phase.started',
  'phase.finished',
  'activity.started',
  'activity.finished',
  'thought.delta',
  'answer.delta',
  'answer.reset',
  'artifact.created',
  'question.asked',
  'run.finished',
  'run.failed',
] as const

export type ChatEventType = (typeof EVENT_TYPES)[number]

export type Stage = 'understanding' | 'querying' | 'computing' | 'visualizing' | 'answering'

/** `Stage` 的原始值是内部标识，前端只用这张表里的中文。 */
export const STAGE_LABELS: Record<Stage, string> = {
  understanding: '理解问题',
  querying: '查询数据',
  computing: '进行计算',
  visualizing: '生成图表',
  answering: '组织回答',
}

export type Phase =
  | 'load_schema'
  | 'explore'
  | 'classify'
  | 'plan'
  | 'query'
  | 'evaluate'
  | 'decide'

/** 阶段内子步骤（"此刻在做什么"）的中文；`Phase` 的原始值不进 DOM。 */
export const PHASE_LABELS: Record<Phase, string> = {
  load_schema: '读取数据库结构',
  explore: '首次探索数据库',
  classify: '分析问题意图',
  plan: '制定查询计划',
  query: '编写并执行查询',
  evaluate: '检查结果是否充分',
  decide: '判断是否需要计算或绘图',
}

export type ActivityKind = 'query' | 'schema' | 'search' | 'docs' | 'compute' | 'chart' | 'admin_ask'

/** `ActivityKind` 的原始值是内部标识，前端只用这张表里的中文。 */
export const ACTIVITY_LABELS: Record<ActivityKind, string> = {
  query: '正在查询数据',
  schema: '正在查看表结构',
  search: '正在检索资料',
  docs: '正在查证文档',
  compute: '正在计算',
  chart: '正在生成图表',
  admin_ask: '正在向你确认',
}

export type ErrorCode =
  | 'llm_unavailable'
  | 'llm_failed'
  | 'db_unreachable'
  | 'db_auth'
  | 'db_timeout'
  | 'db_query_failed'
  | 'validation'
  | 'timeout'
  | 'cancelled'
  | 'internal'

/** 与 base.py 的 `RETRYABLE_ERRORS` 保持一致；`run.failed.retryable` 才是权威值。 */
export const RETRYABLE_ERRORS: readonly ErrorCode[] = [
  'llm_failed',
  'db_timeout',
  'timeout',
  'internal',
]

// ---------------------------------------------------------------------------
// 公共结构（base.py）
// ---------------------------------------------------------------------------

export interface EventBase {
  seq: number
  ts: number
  run_id: string
}

export interface RunStats {
  queries: number
  rows: number
  charts: number
}

export interface StageView {
  stage: Stage
  label: string
}

export interface ProfileView {
  id: string
  name: string
  dialect_label: string
}

// ---------------------------------------------------------------------------
// 事件（chat.py）
// ---------------------------------------------------------------------------

export interface RunStartedEvent extends EventBase {
  type: 'run.started'
  profile: ProfileView
  stages: StageView[]
  will_load_schema: boolean
}

export interface StageStartedEvent extends EventBase {
  type: 'stage.started'
  stage: Stage
  label: string
  index: number
  total: number
  detail: string | null
}

export interface StageFinishedEvent extends EventBase {
  type: 'stage.finished'
  stage: Stage
  ok: boolean
  summary: string
  elapsed_ms: number
}

export interface StageRetriedEvent extends EventBase {
  type: 'stage.retried'
  stage: Stage
  attempt: number
  max_attempts: number
  reason: string
}

export interface PhaseStartedEvent extends EventBase {
  type: 'phase.started'
  phase_id: string
  /** 落在两个阶段之间的子步骤为 null。 */
  stage: Stage | null
  phase: Phase
  label: string
  detail: string | null
}

export interface PhaseFinishedEvent extends EventBase {
  type: 'phase.finished'
  phase_id: string
  ok: boolean
  summary: string
  elapsed_ms: number
}

export interface ActivityStartedEvent extends EventBase {
  type: 'activity.started'
  activity_id: string
  kind: ActivityKind
  label: string
  target: string | null
}

export interface ActivityFinishedEvent extends EventBase {
  type: 'activity.finished'
  activity_id: string
  ok: boolean
  summary: string
  row_count: number | null
  elapsed_ms: number | null
  sql_preview: string | null
  error_detail: string | null
  artifact_ids: string[]
}

export interface ThoughtDeltaEvent extends EventBase {
  type: 'thought.delta'
  text: string
}

export interface AnswerDeltaEvent extends EventBase {
  type: 'answer.delta'
  text: string
}

export interface AnswerResetEvent extends EventBase {
  type: 'answer.reset'
}

export interface ArtifactCreatedEvent extends EventBase {
  type: 'artifact.created'
  artifact_id: string
  kind: 'chart' | 'table' | 'file'
  url: string
  title: string
}

export interface QuestionAskedEvent extends EventBase {
  type: 'question.asked'
  question_id: string
  label: string
  table: string
  column: string
  samples: string[]
}

export interface RunFinishedEvent extends EventBase {
  type: 'run.finished'
  status: 'ok' | 'partial'
  elapsed_ms: number
  stats: RunStats
  answer_markdown: string
  caveats: string[]
}

export interface RunFailedEvent extends EventBase {
  type: 'run.failed'
  code: ErrorCode
  message: string
  retryable: boolean
  error_detail: string | null
}

/** `type` → 事件的映射。新增后端事件时这里缺一条，`ChatEventMap` 的使用处就会编译失败。 */
export interface ChatEventMap {
  'run.started': RunStartedEvent
  'stage.started': StageStartedEvent
  'stage.finished': StageFinishedEvent
  'stage.retried': StageRetriedEvent
  'phase.started': PhaseStartedEvent
  'phase.finished': PhaseFinishedEvent
  'activity.started': ActivityStartedEvent
  'activity.finished': ActivityFinishedEvent
  'thought.delta': ThoughtDeltaEvent
  'answer.delta': AnswerDeltaEvent
  'answer.reset': AnswerResetEvent
  'artifact.created': ArtifactCreatedEvent
  'question.asked': QuestionAskedEvent
  'run.finished': RunFinishedEvent
  'run.failed': RunFailedEvent
}

export type ChatEvent = ChatEventMap[ChatEventType]

/** 按 `type` 取事件类型：`Of<'run.failed'>` = `RunFailedEvent`。 */
export type Of<T extends ChatEventType> = ChatEventMap[T]

/**
 * 穷尽性检查。两条通道的分发 switch 都用它兜底：
 * 后端新增一个事件而前端没处理时，`ev` 无法收窄成 `never`，编译失败。
 */
export function assertNever(value: never, context = 'chat event'): never {
  throw new Error(`未处理的事件类型（${context}）: ${JSON.stringify(value)}`)
}

/** 运行时判断一个未知的 SSE 载荷是不是本契约里的事件。 */
export function isChatEventType(value: unknown): value is ChatEventType {
  return typeof value === 'string' && (EVENT_TYPES as readonly string[]).includes(value)
}

// ---------------------------------------------------------------------------
// 探索通道（explore.py）
//
// 与聊天通道分开：这条通道的读者是**管理员**，所以它**必须**携带表名、列名、
// 样本值、上下文与 agent 的推测 —— 否则管理员无从判断该怎么回答。
// ---------------------------------------------------------------------------

/** 探索通道的全部事件类型，与 explore.py 的 `EXPLORE_EVENT_TYPES` 一致。 */
export const EXPLORE_EVENT_TYPES = [
  'explore.started',
  'explore.progress',
  'explore.question',
  'explore.finished',
  'explore.failed',
] as const

export type ExploreEventType = (typeof EXPLORE_EVENT_TYPES)[number]

export interface ExploreStartedEvent extends EventBase {
  type: 'explore.started'
  profile: ProfileView
  /** 本次计划检查的候选列数（含义不明的编码列）。 */
  candidates: number
}

export interface ExploreProgressEvent extends EventBase {
  type: 'explore.progress'
  done: number
  total: number
  /** 当前正在检查的表（管理员视角，可见）。 */
  current_table: string | null
  /** 一句话说明正在做什么。 */
  note: string | null
}

/** 一个含义不明的列 —— 管理员据此判断是"同意"还是"修正"。 */
export interface ExploreQuestionEvent extends EventBase {
  type: 'explore.question'
  question_id: string
  table: string
  column: string
  question: string
  /** agent 的推测（可能是错的）。 */
  agent_guess: string
  /** 用来说服自己的样本值。 */
  samples: string[]
  /** 该列在表中的样例上下文：列名 + 若干行的相关取值。 */
  context_columns: string[]
  context_rows: string[][]
  /** 历史提问去重命中时携带已有答案，而不是重复提问。 */
  existing_answer: string | null
}

export interface ExploreFinishedEvent extends EventBase {
  type: 'explore.finished'
  candidates_found: number
  questions_asked: number
  /** 大于 0 时**不是**"完成"，而是"等待管理员回答"。 */
  pending_count: number
  elapsed_ms: number
}

export interface ExploreFailedEvent extends EventBase {
  type: 'explore.failed'
  code: ErrorCode
  message: string
  error_detail: string | null
}

/** `type` → 事件的映射。新增后端事件时这里缺一条，使用处就会编译失败。 */
export interface ExploreEventMap {
  'explore.started': ExploreStartedEvent
  'explore.progress': ExploreProgressEvent
  'explore.question': ExploreQuestionEvent
  'explore.finished': ExploreFinishedEvent
  'explore.failed': ExploreFailedEvent
}

export type ExploreEvent = ExploreEventMap[ExploreEventType]

/** 按 `type` 取事件类型：`ExploreOf<'explore.failed'>` = `ExploreFailedEvent`。 */
export type ExploreOf<T extends ExploreEventType> = ExploreEventMap[T]

/** 运行时判断一个未知的 SSE 载荷是不是探索通道的事件。 */
export function isExploreEventType(value: unknown): value is ExploreEventType {
  return typeof value === 'string' && (EXPLORE_EVENT_TYPES as readonly string[]).includes(value)
}
