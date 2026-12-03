<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import Icon from './Icon.vue'
import StageStepper from './StageStepper.vue'
import TimelineItem from './TimelineItem.vue'
import { stepIcon } from './icons.ts'
import {
  countRetries,
  countSteps,
  formatDuration,
  runElapsedMs,
  runSummaryLine,
  type RunState,
} from '../core/run.ts'
import { buildTimeline, currentFocus, stageProgress } from '../core/timeline.ts'

/**
 * agent 执行过程卡片 —— 回答"它此刻在做什么、做到哪了、之前做了什么"。
 *
 *  ┌ 此刻：当前子步骤（大字）+ 所在位置 + 正在执行的动作 + 最新思考 + 计时
 *  ├ 进度：计划中的阶段，做完 / 进行中 / 未开始 / 跳过
 *  └ 过程：阶段 ⊃ 子步骤 ⊃ 动作 的时间线（可折叠）
 *
 * 结束后整张卡片收成一行 `已完成 N 步 · 12.4s`（附阶段小圆点），随时可展开。
 */
const props = defineProps<{
  run: RunState
  now: number
}>()

const running = computed(() => props.run.status === 'running')
/** 真正的失败（不含用户主动停止）：展开时间线，让人看到停在哪一步。 */
const failed = computed(() => props.run.status === 'failed' && !props.run.failure?.stopped)

const headIcon = computed(() => {
  if (focus.value.tone === 'stopped') return 'stop'
  if (failed.value) return 'x'
  return focus.value.tone === 'partial' ? 'alert' : 'check'
})

const focus = computed(() => currentFocus(props.run, props.now))
const chips = computed(() => stageProgress(props.run))
const tree = computed(() => buildTimeline(props.run))
const summary = computed(() => runSummaryLine(props.run, props.now))
const retries = computed(() => countRetries(props.run))
const steps = computed(() => countSteps(props.run))
const elapsed = computed(() => formatDuration(runElapsedMs(props.run, props.now)))
const focusIcon = computed(() => (focus.value.step ? stepIcon(focus.value.step) : 'sparkle'))

/** 时间线默认：运行中展开；回答开始流出或运行结束后收起；失败时展开看出错位置。 */
const override = ref<boolean | null>(null)
const expanded = computed(() => {
  if (override.value !== null) return override.value
  if (failed.value) return true
  return running.value && !props.run.answerStarted
})

// 状态翻转（开始回答 / 结束）时，把用户的手动开合交还给默认规则。
watch(
  () => [props.run.answerStarted, props.run.status] as const,
  () => {
    override.value = null
  },
)

function toggle(): void {
  override.value = !expanded.value
}

const hasSteps = computed(() => props.run.steps.length > 0)
</script>

<template>
  <section class="process" :data-tone="focus.tone" :class="{ running }">
    <!-- ── 运行中：此刻在做什么 ───────────────────────────── -->
    <header v-if="running" class="focus" aria-live="polite">
      <span class="focus-icon" :data-tone="focus.tone">
        <Icon :name="focus.tone === 'waiting' ? 'ask' : focus.tone === 'answering' ? 'message' : focusIcon" :size="17" />
      </span>

      <div class="focus-main">
        <div class="focus-title-row">
          <span class="focus-kicker">{{ focus.tone === 'waiting' ? '等待中' : '正在' }}</span>
          <span class="focus-title">{{ focus.title.replace(/^正在/, '') }}</span>
          <span v-for="crumb in focus.trail" :key="crumb" class="crumb">{{ crumb }}</span>
        </div>
        <div v-if="focus.action" class="focus-action">
          <span class="spinner" />
          <span class="action-text">{{ focus.action }}</span>
          <span v-if="focus.actionElapsedMs > 0" class="mono action-time">{{ formatDuration(focus.actionElapsedMs) }}</span>
        </div>
        <p v-if="focus.thought" class="focus-thought">
          <Icon name="sparkle" :size="12" />
          <span>{{ focus.thought }}</span>
        </p>
      </div>

      <div class="focus-side">
        <span class="clock mono"><Icon name="clock" :size="13" />{{ elapsed }}</span>
        <span v-if="focus.stageIndex && focus.stageTotal" class="stage-pos">
          阶段 {{ focus.stageIndex }}/{{ focus.stageTotal }}
        </span>
      </div>
    </header>

    <StageStepper v-if="running && chips.length" class="stepper" :chips="chips" />

    <!-- ── 过程标题：运行中是小标题，结束后是整张卡片的折叠行 ── -->
    <button
      v-if="hasSteps"
      type="button"
      class="head"
      :class="{ summary: !running }"
      :aria-expanded="expanded"
      @click="toggle"
    >
      <span v-if="!running" class="head-status" :data-tone="focus.tone">
        <Icon :name="headIcon" :size="focus.tone === 'stopped' ? 10 : 12" :stroke-width="2.6" />
      </span>
      <span class="head-text">
        <template v-if="running">执行过程 · {{ steps }} 步</template>
        <template v-else>{{ summary }}</template>
      </span>
      <span v-if="retries > 0" class="head-retry" :title="`有 ${retries} 个阶段重试过`">
        <Icon name="retry" :size="12" /> 重试 {{ retries }}
      </span>
      <StageStepper v-if="!running && chips.length" class="mini" :chips="chips" compact />
      <span v-if="run.willLoadSchema && running" class="head-note">首次会先加载数据库结构，可能较慢</span>
      <span class="head-spacer" />
      <span class="head-hint">{{ expanded ? '收起' : '展开' }}</span>
      <Icon class="head-chev" :class="{ open: expanded }" name="chevron-down" :size="14" />
    </button>

    <div v-if="expanded && hasSteps" class="timeline">
      <TimelineItem v-for="node in tree" :key="node.step.id" :node="node" :run="run" :now="now" />
    </div>
  </section>
</template>

<style scoped>
.process {
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  overflow: hidden;
}

.process.running {
  border-color: var(--line-cool);
  box-shadow: var(--shadow);
}

.process[data-tone='waiting'] {
  border-color: var(--line-warm);
}

/* ---- 此刻 ---- */
.focus {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: 12px;
  padding: 14px 16px 12px;
  background: linear-gradient(180deg, var(--tint-cool), transparent 140%);
}

.process[data-tone='waiting'] .focus {
  background: linear-gradient(180deg, var(--tint-warm), transparent 140%);
}

.focus-icon {
  width: 36px;
  height: 36px;
  border-radius: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-cool);
  background: var(--bg-elevated);
  border: 1px solid var(--line-cool);
  animation: halo 1.8s ease-out infinite;
}

.focus-icon[data-tone='waiting'] {
  color: var(--accent-warm);
  border-color: var(--line-warm);
  animation: none;
}

.focus-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.focus-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  column-gap: 8px;
  row-gap: 2px;
}

.focus-kicker {
  font-size: var(--text-xs);
  color: var(--accent-cool);
  font-weight: 600;
  letter-spacing: 0.04em;
}

.process[data-tone='waiting'] .focus-kicker {
  color: var(--accent-warm);
}

.focus-title {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
}

.crumb {
  font-size: var(--text-xs);
  color: var(--text-muted);
  padding: 0 7px;
  border-radius: 999px;
  border: 1px solid var(--border-light);
  line-height: 1.7;
}

.focus-action {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
  min-width: 0;
}

.action-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.action-time {
  font-size: var(--text-xs);
  color: var(--accent-cool);
}

.focus-thought {
  display: flex;
  gap: 6px;
  align-items: flex-start;
  font-size: var(--text-xs);
  line-height: 1.6;
  color: var(--text-muted);
  font-style: italic;
}

.focus-thought .icon {
  margin-top: 3px;
  color: var(--accent-violet);
}

.focus-thought span {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.focus-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.clock {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.stage-pos {
  font-size: var(--text-xs);
  color: var(--text-dim);
  white-space: nowrap;
}

.stepper {
  padding: 10px 16px 12px;
  border-top: 1px solid var(--border);
}

/* ---- 过程标题 ---- */
.head {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  text-align: left;
  padding: 9px 16px;
  color: var(--text-muted);
  font-size: var(--text-sm);
  border-top: 1px solid var(--border);
  transition: var(--transition);
}

.head.summary {
  border-top: none;
  color: var(--text-secondary);
}

.head:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}

.head-status {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-green);
  background: var(--tint-green);
  flex: none;
}

.head-status[data-tone='failed'] {
  color: var(--accent-red);
  background: var(--tint-red);
}

.head-status[data-tone='stopped'] {
  color: var(--text-muted);
  background: var(--bg-hover);
}

.head-status[data-tone='partial'] {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

.head-text {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.head-retry {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: var(--text-xs);
  color: var(--accent-warm);
  white-space: nowrap;
}

.head-note {
  font-size: var(--text-xs);
  color: var(--text-dim);
}

.head-spacer {
  flex: 1;
}

.head-hint {
  font-size: var(--text-xs);
  color: var(--text-dim);
}

.head-chev {
  color: var(--text-dim);
  transition: transform 140ms ease;
}

.head-chev.open {
  transform: rotate(180deg);
}

.timeline {
  padding: 6px 14px 12px 12px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 1px;
}

@media (max-width: 720px) {
  .focus {
    grid-template-columns: auto minmax(0, 1fr);
  }

  .focus-side {
    grid-column: 1 / -1;
    flex-direction: row;
    justify-content: space-between;
  }

  .mini,
  .head-note,
  .head-hint {
    display: none;
  }
}
</style>
