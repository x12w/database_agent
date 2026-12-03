/**
 * 事件 → 步骤流 的归约逻辑。
 *
 * 这个文件**不 import 任何 Vue**：它是一个纯函数式的 reducer，Node 的
 * 内置测试运行器可以直接跑（`node --test test/`）。视图层只负责渲染
 * 这里产出的 `RunState`，以及 `core/timeline.ts` 从它派生出的视图模型。
 *
 * 归约的产出只有两样东西：
 *  1. `steps` —— 按时间顺序排列的步骤（阶段 / 子步骤 / 动作 / 重试 / 提问），
 *     每一步通过 `parentId` 挂在它的容器下：阶段 ⊃ 子步骤 ⊃ 动作。
 *     列表本身是扁平的（好序列化、好测试），树形结构由 `parentId` 派生；
 *  2. 回答与其附属产物（图表、失败信息、待确认问题）。
 *
 * 纪律：只有 ChatEvent 的字段能进入这里。原始 SQL、驱动报文、工具名、
 * 分类枚举都不在契约里，因此也不可能被渲染出来。
 */

import {
  ACTIVITY_LABELS,
  PHASE_LABELS,
  STAGE_LABELS,
  assertNever,
  type ActivityKind,
  type ArtifactCreatedEvent,
  type ChatEvent,
  type ErrorCode,
  type Phase,
  type ProfileView,
  type QuestionAskedEvent,
  type RunStats,
  type Stage,
  type StageView,
} from '../types/events.ts'

export type StepKind = 'stage' | 'phase' | 'activity' | 'retry' | 'question'
/**
 * `warn`：子步骤没有达到预期但运行在继续（如"结果还不够"、"计划没形成"）。
 * 它与 `failed` 区分开：红色只留给真正的失败，否则一次正常的重试也会满屏飘红。
 *
 * `stopped`：用户主动停止时还没做完的步骤 —— 不是出错，按中性灰色展示。
 */
export type StepStatus = 'running' | 'ok' | 'warn' | 'failed' | 'stopped'

/** 默认收起、只有用户主动展开才可见的内容（SQL / 原始报错）。 */
export interface StepDisclosure {
  id: 'sql' | 'error'
  label: string
  text: string
}

export interface Step {
  id: string
  kind: StepKind
  status: StepStatus
  /** 用户可见文案：来自事件的 `label`，缺失时回落到中文标签表。 */
  label: string
  /** 目标对象名称（表名等），绝不是 SQL。 */
  target: string | null
  /** 所属容器（阶段 / 子步骤）的 `id`；顶层为 null。 */
  parentId: string | null
  /** 缩进层级：阶段 0，子步骤 1，子步骤里的动作 2。 */
  depth: number
  /** 阶段行对应的阶段（只有 `kind === 'stage'` 时有值）。 */
  stage: Stage | null
  /** 动作类别（只有 `kind === 'activity'` 时有值），视图据此选图标。 */
  activityKind: ActivityKind | null
  /** 子步骤类别（只有 `kind === 'phase'` 时有值），视图据此选图标。 */
  phase: Phase | null
  startedAt: number
  finishedAt: number | null
  elapsedMs: number | null
  detail: string | null
  summary: string | null
  rowCount: number | null
  /** `stage.retried` 的安静提示，只出现在阶段行上。 */
  retryNote: string | null
  thought: string
  disclosures: StepDisclosure[]
  artifactIds: string[]
  question: QuestionAskedEvent | null
}

export interface Artifact {
  id: string
  kind: ArtifactCreatedEvent['kind']
  url: string
  title: string
}

export interface RunFailure {
  code: ErrorCode
  message: string
  retryable: boolean
  /** 原始细节：默认永不显示，只在用户展开时可见。 */
  errorDetail: string | null
  /** 用户主动停止（本地标记，后端不会发）。视图据此用中性色而不是报错红。 */
  stopped?: boolean
}

export type RunStatus = 'running' | 'ok' | 'partial' | 'failed'

export interface RunState {
  runId: string
  profile: ProfileView | null
  willLoadSchema: boolean
  plannedStages: StageView[]
  steps: Step[]
  answer: string
  /** 回答是否已经开始流出 —— 步骤列表据此自动折叠。 */
  answerStarted: boolean
  status: RunStatus
  elapsedMs: number | null
  stats: RunStats
  caveats: string[]
  artifacts: Artifact[]
  failure: RunFailure | null
  question: QuestionAskedEvent | null
  startedAt: number
  lastEventAt: number
  /** 本地收到最后一个事件的时刻，用于给运行中的定时器补上事件之间的空隙。 */
  localLastEventAt: number
  /** 尚无归属步骤的思考文本。 */
  pendingThought: string
  seq: number
  /** 内部索引：阶段 → steps 下标。序列化时丢弃。 */
  stageIndex: Record<string, number>
}

const EMPTY_STATS: RunStats = { queries: 0, rows: 0, charts: 0 }

export function createRun(runId = ''): RunState {
  return {
    runId,
    profile: null,
    willLoadSchema: false,
    plannedStages: [],
    steps: [],
    answer: '',
    answerStarted: false,
    status: 'running',
    elapsedMs: null,
    stats: { ...EMPTY_STATS },
    caveats: [],
    artifacts: [],
    failure: null,
    question: null,
    startedAt: 0,
    lastEventAt: 0,
    localLastEventAt: 0,
    pendingThought: '',
    seq: 0,
    stageIndex: {},
  }
}

function stageLabel(stage: Stage, fallback: string | null = null): string {
  return fallback || STAGE_LABELS[stage] || ''
}

function activityLabel(kind: ActivityKind, fallback: string | null = null): string {
  return fallback || ACTIVITY_LABELS[kind] || ''
}

function phaseLabel(phase: Phase, fallback: string | null = null): string {
  return fallback || PHASE_LABELS[phase] || ''
}

/** 一行空白步骤；各事件只覆盖自己关心的字段。 */
function blankStep(id: string, kind: StepKind, at: number, parent: Step | null): Step {
  return {
    id,
    kind,
    status: 'running',
    label: '',
    target: null,
    parentId: parent?.id ?? null,
    depth: parent ? parent.depth + 1 : 0,
    stage: null,
    activityKind: null,
    phase: null,
    startedAt: at,
    finishedAt: null,
    elapsedMs: null,
    detail: null,
    summary: null,
    rowCount: null,
    retryNote: null,
    thought: '',
    disclosures: [],
    artifactIds: [],
    question: null,
  }
}

/** 最近开始、仍在进行的步骤（不含提问卡片与重试标记）—— 思考文本挂在它上面。 */
function activeStep(run: RunState): Step | null {
  for (let i = run.steps.length - 1; i >= 0; i -= 1) {
    const step = run.steps[i]
    if (step && step.status === 'running' && step.kind !== 'question' && step.kind !== 'retry') {
      return step
    }
  }
  return null
}

/** 新步骤的容器：最内层仍在进行的子步骤或阶段。 */
function activeContainer(run: RunState): Step | null {
  for (let i = run.steps.length - 1; i >= 0; i -= 1) {
    const step = run.steps[i]
    if (step && step.status === 'running' && (step.kind === 'phase' || step.kind === 'stage')) {
      return step
    }
  }
  return null
}

function stageStep(run: RunState, stage: Stage): Step | null {
  const index = run.stageIndex[stage]
  return index === undefined ? null : run.steps[index] ?? null
}

function nextId(run: RunState, prefix: string): string {
  return `${prefix}-${run.seq}-${run.steps.length}`
}

function elapsedFrom(step: Step, at: number): number {
  return Math.max(0, Math.round((at - step.startedAt) * 1000))
}

function finish(step: Step, status: StepStatus, at: number, elapsedMs: number | null = null): void {
  step.status = status
  step.finishedAt = at
  step.elapsedMs = elapsedMs ?? elapsedFrom(step, at)
}

/** 容器结束时收尾它里面还在转的行，避免出现"阶段已完成、动作仍在转"。 */
function closeDescendants(run: RunState, parentId: string, status: StepStatus, at: number): void {
  const inside = new Set([parentId])
  for (const step of run.steps) {
    if (!step.parentId || !inside.has(step.parentId)) continue
    inside.add(step.id)
    if (step.status === 'running') finish(step, status, at)
  }
}

/** 收尾：运行结束时不能留下永远转圈的行。 */
function finalizeOpenSteps(run: RunState, status: StepStatus, at: number): void {
  for (const step of run.steps) {
    if (step.status === 'running') finish(step, status, at)
  }
}

/**
 * 流结束却没有收到 `run.finished` / `run.failed` 时的本地收尾 ——
 * 否则步骤行会永远转圈。
 *
 * `byUser`：用户点了停止（或切走、删除了会话）。这不是错误：没做完的步骤标成
 * `stopped`，失败卡片也换成中性的"已停止"。其余情况（连接提前断开、长时间
 * 没有进展）按可重试的失败处理。
 */
export function endRunLocally(
  run: RunState,
  opts: { byUser: boolean; message: string },
  nowMs: number = Date.now(),
): void {
  if (run.status !== 'running') return
  const elapsedMs = runElapsedMs(run, nowMs)
  const gapSec = run.localLastEventAt ? Math.max(0, nowMs - run.localLastEventAt) / 1000 : 0
  const at = (run.lastEventAt || run.startedAt) + gapSec

  run.status = 'failed'
  run.elapsedMs = elapsedMs
  run.failure = run.failure ?? {
    code: 'internal',
    message: opts.message,
    retryable: true,
    errorDetail: null,
    ...(opts.byUser ? { stopped: true } : {}),
  }
  finalizeOpenSteps(run, run.failure.stopped ? 'stopped' : 'failed', at)
  run.question = null
  run.localLastEventAt = 0
}

function attachThought(run: RunState, text: string): void {
  const step = activeStep(run)
  if (step) {
    step.thought += text
    return
  }
  run.pendingThought += text
}

function takePendingThought(run: RunState): string {
  const text = run.pendingThought
  run.pendingThought = ''
  return text
}

function findStep(run: RunState, id: string): Step | null {
  for (let i = run.steps.length - 1; i >= 0; i -= 1) {
    const step = run.steps[i]
    if (step && step.id === id) return step
  }
  return null
}

/**
 * 应用一个事件。就地修改 `run`（Vue 的 reactive 依赖就地修改做依赖追踪，
 * 测试里也就地断言）。
 *
 * `nowMs` 由调用方注入，便于测试与回放。
 */
export function applyEvent(run: RunState, ev: ChatEvent, nowMs: number = Date.now()): RunState {
  run.seq = ev.seq
  run.lastEventAt = ev.ts
  run.localLastEventAt = nowMs
  if (run.runId === '') run.runId = ev.run_id
  if (run.startedAt === 0) run.startedAt = ev.ts

  switch (ev.type) {
    case 'run.started': {
      run.runId = ev.run_id
      run.profile = ev.profile
      run.willLoadSchema = ev.will_load_schema
      run.plannedStages = ev.stages
      run.startedAt = ev.ts
      run.status = 'running'
      break
    }

    case 'stage.started': {
      // 同一个阶段再次开始 = 重试后的又一轮。复用同一行，避免刷出一堆卡片。
      const known = stageStep(run, ev.stage)
      if (known) {
        known.status = 'running'
        known.label = stageLabel(ev.stage, ev.label)
        known.detail = ev.detail
        known.summary = null
        known.finishedAt = null
        known.elapsedMs = null
        known.thought += takePendingThought(run)
        break
      }
      const step = blankStep(nextId(run, `stage:${ev.stage}`), 'stage', ev.ts, null)
      step.stage = ev.stage
      step.label = stageLabel(ev.stage, ev.label)
      step.detail = ev.detail
      step.thought = takePendingThought(run)
      run.stageIndex[ev.stage] = run.steps.length
      run.steps.push(step)
      break
    }

    case 'stage.finished': {
      const step = stageStep(run, ev.stage)
      if (step) {
        const status: StepStatus = ev.ok ? 'ok' : 'failed'
        closeDescendants(run, step.id, ev.ok ? 'ok' : 'failed', ev.ts)
        finish(step, status, ev.ts, ev.elapsed_ms || null)
        step.summary = ev.summary
        step.detail = null
      }
      break
    }

    case 'stage.retried': {
      // 安静的可见重试提示。`max_attempts` 是轮次上限，按契约不展示。
      const note = ev.reason ? `↻ ${ev.reason}` : '↻ 正在重试'
      const withAttempt = ev.attempt > 1 ? `${note}（第 ${ev.attempt} 次）` : note
      let step = stageStep(run, ev.stage)
      if (step) {
        step.retryNote = withAttempt
        step.status = 'running'
        step.finishedAt = null
        step.elapsedMs = null
      } else {
        // 极少见：重试事件先于阶段开始到达。补一行，保证提示不会丢。
        step = blankStep(nextId(run, `stage:${ev.stage}`), 'stage', ev.ts, null)
        step.stage = ev.stage
        step.label = stageLabel(ev.stage)
        step.retryNote = withAttempt
        run.stageIndex[ev.stage] = run.steps.length
        run.steps.push(step)
      }
      // 时间线里的"第 N 轮"分隔：让用户看出后面的步骤是新一轮。
      const marker = blankStep(nextId(run, 'retry'), 'retry', ev.ts, step)
      marker.status = 'ok'
      marker.label = ev.attempt > 1 ? `第 ${ev.attempt} 轮` : '重试'
      marker.detail = ev.reason || null
      marker.finishedAt = ev.ts
      marker.elapsedMs = 0
      run.steps.push(marker)
      break
    }

    case 'phase.started': {
      // 子步骤之间不重叠；万一上一段没收尾（丢帧），这里替它收掉。
      for (const open of run.steps) {
        if (open.kind === 'phase' && open.status === 'running') {
          closeDescendants(run, open.id, 'ok', ev.ts)
          finish(open, 'ok', ev.ts)
        }
      }
      const owner = ev.stage ? stageStep(run, ev.stage) : null
      const parent = owner && owner.status === 'running' ? owner : null
      const step = blankStep(`phase:${ev.phase_id}`, 'phase', ev.ts, parent)
      step.phase = ev.phase
      step.label = phaseLabel(ev.phase, ev.label)
      step.detail = ev.detail
      step.thought = takePendingThought(run)
      run.steps.push(step)
      break
    }

    case 'phase.finished': {
      const step = findStep(run, `phase:${ev.phase_id}`)
      if (step) {
        closeDescendants(run, step.id, 'ok', ev.ts)
        finish(step, ev.ok ? 'ok' : 'warn', ev.ts, ev.elapsed_ms || null)
        step.summary = ev.summary || null
      }
      break
    }

    case 'activity.started': {
      const step = blankStep(`act:${ev.activity_id}`, 'activity', ev.ts, activeContainer(run))
      step.activityKind = ev.kind
      step.label = activityLabel(ev.kind, ev.label)
      step.target = ev.target
      step.thought = takePendingThought(run)
      run.steps.push(step)
      break
    }

    case 'activity.finished': {
      const step = findStep(run, `act:${ev.activity_id}`)
      if (step) {
        finish(step, ev.ok ? 'ok' : 'failed', ev.ts, ev.elapsed_ms)
        step.summary = ev.summary
        step.rowCount = ev.row_count
        step.artifactIds = [...ev.artifact_ids]
        if (ev.sql_preview) {
          step.disclosures.push({ id: 'sql', label: '查看 SQL', text: ev.sql_preview })
        }
        if (ev.error_detail) {
          step.disclosures.push({ id: 'error', label: '查看错误详情', text: ev.error_detail })
        }
      }
      break
    }

    case 'thought.delta': {
      attachThought(run, ev.text)
      break
    }

    case 'answer.delta': {
      run.answerStarted = true
      run.answer += ev.text
      break
    }

    case 'answer.reset': {
      run.answer = ''
      break
    }

    case 'artifact.created': {
      run.artifacts.push({
        id: ev.artifact_id,
        kind: ev.kind,
        url: ev.url,
        title: ev.title,
      })
      const step = activeStep(run)
      if (step && !step.artifactIds.includes(ev.artifact_id)) {
        step.artifactIds.push(ev.artifact_id)
      }
      break
    }

    case 'question.asked': {
      run.question = ev
      const step = blankStep(`ask:${ev.question_id}`, 'question', ev.ts, null)
      step.label = ev.label
      step.target = `${ev.table}.${ev.column}`
      step.question = ev
      run.steps.push(step)
      break
    }

    case 'run.finished': {
      run.status = ev.status
      run.elapsedMs = ev.elapsed_ms
      run.stats = ev.stats
      run.caveats = [...ev.caveats]
      if (ev.answer_markdown) run.answer = ev.answer_markdown
      const at = run.startedAt + ev.elapsed_ms / 1000 || ev.ts
      finalizeOpenSteps(run, 'ok', at)
      run.question = null
      break
    }

    case 'run.failed': {
      run.status = 'failed'
      run.failure = {
        code: ev.code,
        message: ev.message,
        retryable: ev.retryable,
        errorDetail: ev.error_detail,
      }
      run.elapsedMs =
        run.elapsedMs ??
        (run.startedAt ? Math.max(0, Math.round((ev.ts - run.startedAt) * 1000)) : 0)
      finalizeOpenSteps(run, 'failed', ev.ts)
      run.question = null
      break
    }

    default:
      // 后端新增事件而未在前端处理时，这里是编译错误（`ev` 无法收窄为 never）。
      return assertNever(ev)
  }

  return run
}

// ---------------------------------------------------------------------------
// 视图辅助（纯函数，测试直接断言）
// ---------------------------------------------------------------------------

export function isRunActive(run: RunState): boolean {
  return run.status === 'running'
}

/** 运行中显示的耗时；结束后用 `run.finished` 报的权威值。 */
export function runElapsedMs(run: RunState, nowMs: number = Date.now()): number {
  if (run.elapsedMs !== null && run.status !== 'running') return run.elapsedMs
  if (run.startedAt === 0) return 0
  const streamed = Math.max(0, (run.lastEventAt - run.startedAt) * 1000)
  const sinceLastEvent = run.localLastEventAt ? Math.max(0, nowMs - run.localLastEventAt) : 0
  return Math.round(streamed + sinceLastEvent)
}

/** 运行中步骤的实时耗时：事件时间差 + 距最后一个事件的墙钟时间。 */
export function stepElapsedMs(step: Step, run: RunState, nowMs: number = Date.now()): number {
  if (step.status !== 'running') return step.elapsedMs ?? 0
  if (step.finishedAt !== null) return step.elapsedMs ?? 0
  const streamed = Math.max(0, (run.lastEventAt - step.startedAt) * 1000)
  const sinceLastEvent = run.localLastEventAt ? Math.max(0, nowMs - run.localLastEventAt) : 0
  return Math.round(streamed + sinceLastEvent)
}

export function formatDuration(ms: number): string {
  if (!Number.isFinite(ms) || ms <= 0) return '0.0s'
  const seconds = ms / 1000
  if (seconds < 60) return `${seconds.toFixed(1)}s`
  const minutes = Math.floor(seconds / 60)
  const rest = Math.round(seconds - minutes * 60)
  return `${minutes}m${rest.toString().padStart(2, '0')}s`
}

/**
 * 行上显示的文案。动作标签是进行时（"正在查询数据"），结束后再说"正在"就是
 * 错的 —— 用户会以为它还没做完。结束的行去掉"正在"。
 */
export function displayLabel(step: Step): string {
  if (step.status === 'running') return step.label
  return step.label.replace(/^正在/, '')
}

/** 正在进行的步骤：标题栏用它显示当前在做什么。 */
export function currentStep(run: RunState): Step | null {
  return activeStep(run)
}

/** 实际做了的事：阶段、子步骤与动作（重试标记与提问卡片不算"步"）。 */
export function countSteps(run: RunState): number {
  return run.steps.filter((s) => s.kind !== 'question' && s.kind !== 'retry').length
}

export function countRetries(run: RunState): number {
  return run.steps.filter((s) => s.kind === 'stage' && s.retryNote !== null).length
}

/** 折叠后的标题行：`已完成 7 步 · 12.4s`。 */
export function runSummaryLine(run: RunState, nowMs: number = Date.now()): string {
  const n = countSteps(run)
  const elapsed = formatDuration(runElapsedMs(run, nowMs))
  if (run.status === 'running') return `进行中 ${n} 步 · ${elapsed}`
  if (run.status === 'failed') {
    return `${run.failure?.stopped ? '已停止' : '已中断'} · ${n} 步 · ${elapsed}`
  }
  return `已完成 ${n} 步 · ${elapsed}`
}

/**
 * 一个步骤**默认可见**的全部文本。
 *
 * 这是"不该暴露的信息不会显示"的可测试边界：SQL 预览与原始报错只存在于
 * `step.disclosures` 里，不会出现在此函数的返回值中，视图也只从
 * `disclosures` 渲染它们（且必须由用户主动展开）。
 */
export function visibleStepText(step: Step): string[] {
  const out: string[] = [displayLabel(step)]
  if (step.target) out.push(step.target)
  if (step.detail) out.push(step.detail)
  if (step.summary) out.push(step.summary)
  if (step.retryNote) out.push(step.retryNote)
  if (step.thought) out.push(step.thought)
  if (step.question) {
    out.push(step.question.label, step.question.table, step.question.column, ...step.question.samples)
  }
  return out
}

export function runVisibleText(run: RunState): string[] {
  const out: string[] = [run.answer, ...run.caveats]
  if (run.failure) out.push(run.failure.message)
  for (const step of run.steps) out.push(...visibleStepText(step))
  for (const artifact of run.artifacts) out.push(artifact.title)
  for (const stage of run.plannedStages) out.push(stage.label)
  return out
}

/** 运行结束后把步骤列表折叠成一行标题。 */
export function shouldCollapse(run: RunState): boolean {
  return run.answerStarted || run.status !== 'running'
}

// ---------------------------------------------------------------------------
// 持久化：会话历史写 localStorage，Map 形式的内部索引不落盘。
// ---------------------------------------------------------------------------

export interface StoredRun {
  runId: string
  steps: Step[]
  answer: string
  answerStarted: boolean
  status: RunStatus
  elapsedMs: number | null
  stats: RunStats
  caveats: string[]
  artifacts: Artifact[]
  failure: RunFailure | null
  question: QuestionAskedEvent | null
  willLoadSchema: boolean
  profile: ProfileView | null
  /** 旧版本存档没有这个字段。 */
  plannedStages?: StageView[]
}

export function serializeRun(run: RunState): StoredRun {
  return {
    runId: run.runId,
    steps: run.steps,
    answer: run.answer,
    answerStarted: run.answerStarted,
    status: run.status,
    elapsedMs: run.elapsedMs,
    stats: run.stats,
    caveats: run.caveats,
    artifacts: run.artifacts,
    failure: run.failure,
    question: run.question,
    willLoadSchema: run.willLoadSchema,
    profile: run.profile,
    plannedStages: run.plannedStages,
  }
}

/**
 * 旧存档里的步骤没有 `parentId` / `stage` 等字段：按缩进补回归属关系，
 * 让新版时间线也能正确地画出历史会话。
 */
function upgradeSteps(steps: Partial<Step>[]): Step[] {
  const lastAtDepth: (Step | undefined)[] = []
  return steps.map((raw) => {
    const depth = raw.depth ?? 0
    const parent = depth > 0 ? lastAtDepth[depth - 1] : undefined
    const kind = raw.kind ?? 'activity'
    const step: Step = {
      id: raw.id ?? `legacy-${Math.random().toString(36).slice(2, 8)}`,
      kind,
      status: raw.status === 'running' || raw.status === undefined ? 'ok' : raw.status,
      label: raw.label ?? '',
      target: raw.target ?? null,
      parentId: raw.parentId !== undefined ? raw.parentId : (parent?.id ?? null),
      depth,
      stage: raw.stage ?? (kind === 'stage' ? stageFromLabel(raw.label ?? '') : null),
      activityKind: raw.activityKind ?? (kind === 'activity' ? kindFromLabel(raw.label ?? '') : null),
      phase: raw.phase ?? null,
      startedAt: raw.startedAt ?? 0,
      finishedAt: raw.finishedAt ?? null,
      elapsedMs: raw.elapsedMs ?? null,
      detail: raw.detail ?? null,
      summary: raw.summary ?? null,
      rowCount: raw.rowCount ?? null,
      retryNote: raw.retryNote ?? null,
      thought: raw.thought ?? '',
      disclosures: raw.disclosures ?? [],
      artifactIds: raw.artifactIds ?? [],
      question: raw.question ?? null,
    }
    lastAtDepth[depth] = step
    lastAtDepth.length = depth + 1
    return step
  })
}

function stageFromLabel(label: string): Stage | null {
  const hit = (Object.entries(STAGE_LABELS) as [Stage, string][]).find(([, text]) => text === label)
  return hit ? hit[0] : null
}

function kindFromLabel(label: string): ActivityKind | null {
  const hit = (Object.entries(ACTIVITY_LABELS) as [ActivityKind, string][]).find(
    ([, text]) => text === label,
  )
  return hit ? hit[0] : null
}

export function hydrateRun(stored: StoredRun): RunState {
  const run = createRun(stored.runId)
  run.steps = upgradeSteps(stored.steps)
  run.steps.forEach((step, index) => {
    if (step.kind === 'stage' && step.stage) run.stageIndex[step.stage] = index
  })
  run.answer = stored.answer
  run.answerStarted = stored.answerStarted
  run.status = stored.status === 'running' ? 'ok' : stored.status
  run.elapsedMs = stored.elapsedMs
  run.stats = stored.stats
  run.caveats = stored.caveats
  run.artifacts = stored.artifacts
  run.failure = stored.failure
  run.question = stored.question
  run.willLoadSchema = stored.willLoadSchema
  run.profile = stored.profile
  run.plannedStages = stored.plannedStages ?? []
  return run
}
