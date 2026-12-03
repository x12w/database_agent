/**
 * 从 `RunState` 派生的视图模型：阶段进度条、步骤树、"此刻在做什么"。
 *
 * 与 `run.ts` 一样不 import Vue，纯函数、可直接在 Node 里测试。
 * 归约（事件 → 状态）在 `run.ts`，这里只做"状态 → 怎么展示"。
 */

import { STAGE_LABELS, type Stage } from '../types/events.ts'
import {
  countSteps,
  displayLabel,
  formatDuration,
  runElapsedMs,
  stepElapsedMs,
  type RunState,
  type Step,
} from './run.ts'

// ---------------------------------------------------------------------------
// 阶段进度
// ---------------------------------------------------------------------------

/**
 * `skipped`：运行已结束而这个阶段没有发生（如不需要计算/绘图）。
 * `stopped`：用户停止时它正在进行。
 */
export type StageChipStatus = 'pending' | 'running' | 'ok' | 'warn' | 'failed' | 'stopped' | 'skipped'

export interface StageChip {
  stage: Stage
  label: string
  status: StageChipStatus
  /** 1 起的序号。 */
  index: number
  elapsedMs: number | null
  retried: boolean
}

/**
 * 计划中的每个阶段各一格。
 *
 * 计划来自 `run.started.stages`；没有计划时（旧存档）退回到实际出现过的阶段。
 */
export function stageProgress(run: RunState): StageChip[] {
  const planned: { stage: Stage; label: string }[] =
    run.plannedStages.length > 0
      ? run.plannedStages
      : run.steps
          .filter((s) => s.kind === 'stage' && s.stage)
          .map((s) => ({ stage: s.stage as Stage, label: s.label }))

  return planned.map((item, i) => {
    const index = run.stageIndex[item.stage]
    const step = index === undefined ? null : run.steps[index] ?? null
    let status: StageChipStatus
    if (step) status = step.status
    else status = run.status === 'running' ? 'pending' : 'skipped'
    return {
      stage: item.stage,
      label: item.label || STAGE_LABELS[item.stage],
      status,
      index: i + 1,
      elapsedMs: step?.elapsedMs ?? null,
      retried: Boolean(step?.retryNote),
    }
  })
}

// ---------------------------------------------------------------------------
// 步骤树
// ---------------------------------------------------------------------------

export interface TimelineNode {
  step: Step
  children: TimelineNode[]
}

/** 按 `parentId` 把扁平步骤列表组装成树；顺序保持事件到达的先后。 */
export function buildTimeline(run: RunState): TimelineNode[] {
  const nodes = new Map<string, TimelineNode>()
  const roots: TimelineNode[] = []
  for (const step of run.steps) {
    const node: TimelineNode = { step, children: [] }
    nodes.set(step.id, node)
    const parent = step.parentId ? nodes.get(step.parentId) : undefined
    if (parent) parent.children.push(node)
    else roots.push(node)
  }
  return roots
}

// ---------------------------------------------------------------------------
// 此刻在做什么
// ---------------------------------------------------------------------------

export type FocusTone =
  | 'working'
  | 'waiting'
  | 'answering'
  | 'done'
  | 'partial'
  | 'failed'
  | 'stopped'

export interface Focus {
  tone: FocusTone
  /** 一句话：agent 此刻在做的事（运行中）或结果（结束后）。 */
  title: string
  /** 所在位置的面包屑，如 `["查询数据", "第 2 轮"]`。 */
  trail: string[]
  /** 正在执行的具体动作，如 `正在查询数据 · employee`。 */
  action: string | null
  /** 当前动作（或子步骤）已经持续的时间。 */
  actionElapsedMs: number
  /** 最新的思考片段（尾部），没有则为空串。 */
  thought: string
  /** 正在进行的阶段序号（1 起），不在任何阶段里时为 null。 */
  stageIndex: number | null
  stageTotal: number
  /** 驱动 focus 的步骤（便于视图定位/高亮）。 */
  step: Step | null
}

const THOUGHT_TAIL = 160

function ancestors(run: RunState, step: Step): Step[] {
  const byId = new Map(run.steps.map((s) => [s.id, s]))
  const chain: Step[] = []
  let cursor: Step | undefined = step
  while (cursor) {
    chain.unshift(cursor)
    cursor = cursor.parentId ? byId.get(cursor.parentId) : undefined
  }
  return chain
}

/** 最近开始、仍在进行的工作步骤（阶段 / 子步骤 / 动作）。 */
function deepestRunning(run: RunState): Step | null {
  for (let i = run.steps.length - 1; i >= 0; i -= 1) {
    const step = run.steps[i]
    if (!step || step.status !== 'running') continue
    if (step.kind === 'stage' || step.kind === 'phase' || step.kind === 'activity') return step
  }
  return null
}

function tail(text: string): string {
  const oneLine = text.replace(/\s+/g, ' ').trim()
  return oneLine.length > THOUGHT_TAIL ? `…${oneLine.slice(-THOUGHT_TAIL)}` : oneLine
}

function stagePosition(run: RunState, chain: Step[]): number | null {
  const stage = chain.find((s) => s.kind === 'stage')?.stage
  if (!stage) return null
  const index = run.plannedStages.findIndex((s) => s.stage === stage)
  return index === -1 ? null : index + 1
}

export function currentFocus(run: RunState, nowMs: number = Date.now()): Focus {
  const stageTotal = run.plannedStages.length
  const base: Focus = {
    tone: 'working',
    title: '',
    trail: [],
    action: null,
    actionElapsedMs: 0,
    thought: '',
    stageIndex: null,
    stageTotal,
    step: null,
  }

  if (run.status === 'failed' && run.failure?.stopped) {
    const stoppedStage = run.steps.find((s) => s.kind === 'stage' && s.status === 'stopped')
    return {
      ...base,
      tone: 'stopped',
      title: '已停止回答',
      trail: stoppedStage ? [`停在「${stoppedStage.label}」`] : [],
    }
  }
  if (run.status === 'failed') {
    const failedStage = run.steps.find((s) => s.kind === 'stage' && s.status === 'failed')
    return {
      ...base,
      tone: 'failed',
      title: run.failure?.message ?? '本次回答没有完成',
      trail: failedStage ? [`中断于「${failedStage.label}」`] : [],
    }
  }
  if (run.status !== 'running') {
    const stages = run.steps.filter((s) => s.kind === 'stage').length
    const parts = [`${countSteps(run)} 步`, formatDuration(runElapsedMs(run, nowMs))]
    if (stages > 0) parts.unshift(`${stages} 个阶段`)
    return {
      ...base,
      tone: run.status === 'partial' ? 'partial' : 'done',
      title: run.status === 'partial' ? '部分完成' : '已完成',
      trail: parts,
    }
  }

  if (run.question) {
    return {
      ...base,
      tone: 'waiting',
      title: '等待确认一列的取值含义',
      trail: [run.question.label],
      action: `${run.question.table}.${run.question.column}`,
    }
  }

  const step = deepestRunning(run)
  if (!step) {
    if (run.answerStarted) return { ...base, tone: 'answering', title: '正在撰写回答' }
    return {
      ...base,
      title: run.steps.length === 0 ? '正在准备' : '正在思考下一步',
      thought: tail(run.pendingThought),
    }
  }

  const chain = ancestors(run, step)
  const container = [...chain].reverse().find((s) => s.kind === 'phase' || s.kind === 'stage') ?? step
  const activity = step.kind === 'activity' ? step : null
  const trail: string[] = []
  for (const item of chain) {
    if (item === container || item === activity) continue
    trail.push(item.label)
  }
  if (container.detail && container.kind === 'phase') trail.push(container.detail)

  const answering = container.kind === 'stage' && container.stage === 'answering' && run.answerStarted
  const thoughtSource = [...chain].reverse().find((s) => s.thought.length > 0)

  return {
    ...base,
    tone: answering ? 'answering' : 'working',
    title: answering ? '正在撰写回答' : container.label,
    trail: answering ? [container.label] : trail,
    action: activity ? [displayLabel(activity), activity.target].filter(Boolean).join(' · ') : null,
    actionElapsedMs: stepElapsedMs(activity ?? container, run, nowMs),
    thought: thoughtSource ? tail(thoughtSource.thought) : '',
    stageIndex: stagePosition(run, chain),
    stageTotal,
    step,
  }
}
