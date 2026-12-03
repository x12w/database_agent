<script setup lang="ts">
import { computed, ref } from 'vue'

import DisclosureBlock from './DisclosureBlock.vue'
import Icon from './Icon.vue'
import QuestionCard from './QuestionCard.vue'
import ThoughtBlock from './ThoughtBlock.vue'
import { stepIcon, stepTone } from './icons.ts'
import { displayLabel, formatDuration, stepElapsedMs, type RunState } from '../core/run.ts'
import type { TimelineNode } from '../core/timeline.ts'

/**
 * 时间线上的一个节点（递归）：阶段 ⊃ 子步骤 ⊃ 动作。
 *
 * 一行固定三栏：节点图标 · 文案（标签 / 轮次 / 目标 / 一句话结果）· 耗时。
 * 行下面可以展开"正文"（思考过程、SQL/报错折叠块、提问卡片），
 * 子节点挂在左侧引导线上。
 *
 * 默认展开规则：进行中的节点展开（看得见它正在想什么）；结束的子步骤收起，
 * 只留一句话结论 —— 想看细节再点开。阶段永远展示它的子步骤。
 */
const props = defineProps<{
  node: TimelineNode
  run: RunState
  now: number
}>()

const step = computed(() => props.node.step)
const children = computed(() => props.node.children)

const override = ref<boolean | null>(null)

/** 图表统一展示在回答区（`RunView`），时间线里只用一句话结果说明"生成了图表"。 */
const hasBody = computed(
  () =>
    step.value.thought.length > 0 ||
    step.value.question !== null ||
    step.value.disclosures.length > 0,
)

/** 子步骤收起时连同子节点一起收；阶段的子节点总是可见。 */
const collapsibleChildren = computed(() => step.value.kind === 'phase' && children.value.length > 0)
const canToggle = computed(() => hasBody.value || collapsibleChildren.value)

const open = computed(() => {
  if (override.value !== null) return override.value
  const s = step.value
  if (s.kind === 'question') return true
  if (s.status === 'running') return true
  if (s.status === 'failed') return true
  return false
})

const showChildren = computed(() => !collapsibleChildren.value || open.value)

const elapsed = computed(() => stepElapsedMs(step.value, props.run, props.now))

/** 进行中显示事件自带的 detail；结束后显示一句话结果。 */
const lineText = computed(() => {
  const s = step.value
  if (s.kind === 'retry') return s.detail ?? ''
  if (s.status === 'running') return s.kind === 'phase' ? '' : s.detail ?? ''
  if (s.summary) return s.summary
  if (s.rowCount !== null) return `返回 ${s.rowCount} 行`
  if (s.status === 'stopped' && s.kind !== 'stage') return '已停止'
  return ''
})

/** 子步骤的"第 N 轮"是一个小标签，不和结论挤在一起。 */
const roundTag = computed(() => (step.value.kind === 'phase' ? step.value.detail : null))

const icon = computed(() => stepIcon(step.value))
const tone = computed(() => stepTone(step.value))

function toggle(): void {
  if (!canToggle.value) return
  override.value = !open.value
}
</script>

<template>
  <div
    class="node"
    :class="[`kind-${step.kind}`, `status-${step.status}`, { open }]"
    :data-tone="tone"
  >
    <component
      :is="canToggle ? 'button' : 'div'"
      :type="canToggle ? 'button' : undefined"
      class="row"
      :class="{ clickable: canToggle }"
      :aria-expanded="canToggle ? open : undefined"
      @click="toggle"
    >
      <span class="pin" aria-hidden="true">
        <span v-if="step.status === 'running' && step.kind !== 'question'" class="spinner" />
        <Icon v-else :name="icon" :size="step.kind === 'stage' ? 14 : 13" />
      </span>

      <span class="text">
        <span class="label">{{ step.kind === 'retry' ? `↻ ${step.label}` : displayLabel(step) }}</span>
        <span v-if="roundTag" class="tag" :class="{ round: /^第 \d+ 轮$/.test(roundTag) }">{{ roundTag }}</span>
        <span v-if="step.target && step.kind !== 'question'" class="target mono">{{ step.target }}</span>
        <span v-if="step.status === 'warn'" class="state warn">
          <Icon name="alert" :size="11" :stroke-width="2.2" />
        </span>
        <span v-else-if="step.status === 'failed'" class="state fail">
          <Icon name="x" :size="11" :stroke-width="2.6" />
        </span>
        <span v-if="lineText" class="line">{{ lineText }}</span>
      </span>

      <span class="meta">
        <span v-if="!open && step.thought" class="badge" title="有思考过程，点开查看">思考</span>
        <span v-if="!open && collapsibleChildren" class="badge" :title="`包含 ${children.length} 个动作`">
          {{ children.length }} 项
        </span>
        <span v-if="elapsed > 0 && step.kind !== 'retry'" class="duration mono">{{ formatDuration(elapsed) }}</span>
        <Icon v-if="canToggle" class="chev" name="chevron-right" :size="12" />
      </span>
    </component>

    <div v-if="hasBody && open" class="body">
      <QuestionCard v-if="step.question" :question="step.question" />
      <ThoughtBlock v-if="step.thought" :text="step.thought" :streaming="step.status === 'running'" />
      <DisclosureBlock
        v-for="disclosure in step.disclosures"
        :key="disclosure.id"
        :label="disclosure.label"
        :text="disclosure.text"
        :tone="disclosure.id === 'error' ? 'error' : 'sql'"
      />
    </div>

    <div v-if="children.length && showChildren" class="children">
      <TimelineItem v-for="child in children" :key="child.step.id" :node="child" :run="run" :now="now" />
    </div>
  </div>
</template>

<style scoped>
.node {
  position: relative;
  animation: rise-in 200ms ease-out;
}

.row {
  display: grid;
  grid-template-columns: 22px minmax(0, 1fr) auto;
  align-items: start;
  gap: 8px;
  width: 100%;
  text-align: left;
  padding: 4px 6px 4px 0;
  border-radius: var(--radius-sm);
  cursor: default;
}

.row.clickable {
  cursor: pointer;
}

.row.clickable:hover {
  background: var(--bg-hover);
}

/* ---- 节点图标 ---- */
.pin {
  position: relative;
  z-index: 1;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
}

.kind-stage > .row .pin {
  border-color: var(--border-strong);
  color: var(--text-secondary);
}

.kind-activity > .row .pin,
.kind-retry > .row .pin {
  width: 20px;
  height: 20px;
  margin: 1px;
  border-color: transparent;
  background: var(--bg-hover);
}

.node[data-tone='blue'] > .row .pin {
  color: var(--accent-blue);
  background: var(--tint-blue);
}

.node[data-tone='violet'] > .row .pin {
  color: var(--accent-violet);
  background: var(--tint-violet);
}

.node[data-tone='warm'] > .row .pin {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

.node[data-tone='cool'] > .row .pin {
  color: var(--accent-cool);
  background: var(--tint-cool);
}

.status-running > .row .pin {
  border-color: var(--line-cool);
  background: var(--tint-cool);
  animation: halo 1.8s ease-out infinite;
}

.kind-stage.status-ok > .row .pin {
  border-color: var(--line-green);
  color: var(--accent-green);
}

.status-failed > .row .pin {
  border-color: var(--line-red);
  color: var(--accent-red);
  background: var(--tint-red);
}

.status-warn > .row .pin {
  border-color: var(--line-warm);
}

/* 用户停止：中性灰、虚线，不和真正的失败混在一起 */
.node.status-stopped > .row .pin {
  border-style: dashed;
  border-color: var(--border-strong);
  color: var(--text-dim);
  background: transparent;
}

.status-stopped > .row .label {
  color: var(--text-muted);
}

.kind-retry > .row .pin,
.kind-question > .row .pin {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

/* ---- 文案 ---- */
.text {
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  column-gap: 8px;
  row-gap: 2px;
  min-height: 22px;
  font-size: var(--text-sm);
  line-height: 1.5;
}

.label {
  color: var(--text-secondary);
}

.kind-stage > .row .label {
  color: var(--text-primary);
  font-weight: 600;
}

.kind-phase > .row .label {
  color: var(--text-primary);
  font-weight: 500;
}

.status-running > .row .label {
  color: var(--text-primary);
}

.kind-activity.status-ok > .row .label {
  color: var(--text-muted);
}

.status-failed > .row .label {
  color: var(--accent-red);
}

.kind-retry > .row .label {
  color: var(--accent-warm);
  font-weight: 500;
}

.tag {
  font-size: 11px;
  padding: 0 6px;
  border-radius: 999px;
  color: var(--text-muted);
  background: var(--bg-hover);
  line-height: 1.6;
}

.tag.round {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

.target {
  font-size: var(--text-xs);
  color: var(--text-secondary);
  background: var(--bg-hover);
  border-radius: 4px;
  padding: 0 6px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.state {
  display: inline-flex;
}

.state.warn {
  color: var(--accent-warm);
}

.state.fail {
  color: var(--accent-red);
}

.line {
  font-size: var(--text-xs);
  color: var(--text-muted);
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 100%;
}

.status-warn > .row .line {
  color: var(--accent-warm-dim);
}

.kind-retry > .row .line {
  white-space: normal;
}

.open > .row .line {
  white-space: normal;
}

/* ---- 右侧 ---- */
.meta {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-height: 22px;
}

.badge {
  font-size: 10.5px;
  color: var(--text-dim);
  border: 1px solid var(--border);
  border-radius: 999px;
  padding: 0 6px;
  line-height: 1.6;
  white-space: nowrap;
}

.duration {
  font-size: var(--text-xs);
  color: var(--text-dim);
  white-space: nowrap;
}

.status-running > .row .duration {
  color: var(--accent-cool);
}

.chev {
  color: var(--text-dim);
  transition: transform 140ms ease;
}

.open > .row .chev {
  transform: rotate(90deg);
}

/* ---- 正文与子节点 ---- */
.body {
  margin: 2px 6px 8px 30px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.children {
  position: relative;
  margin-left: 10.5px;
  padding-left: 12px;
  border-left: 1px solid var(--border);
}

.status-running > .children {
  border-left-color: var(--line-cool);
}
</style>
