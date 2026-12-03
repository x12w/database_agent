<script setup lang="ts">
import Icon from './Icon.vue'
import { STAGE_ICONS } from './icons.ts'
import { formatDuration } from '../core/run.ts'
import type { StageChip } from '../core/timeline.ts'

/**
 * 计划中的五个阶段，横向一排：做完的打勾、正在做的转圈、没轮到的暗着、
 * 结束时没发生的标"跳过"。用户一眼就知道"进行到哪了、还剩什么"。
 *
 * `compact` 用在折叠后的标题行里：只剩小圆点，文案放进 title。
 */
withDefaults(defineProps<{ chips: StageChip[]; compact?: boolean }>(), { compact: false })

const STATUS_TEXT: Record<StageChip['status'], string> = {
  pending: '未开始',
  running: '进行中',
  ok: '已完成',
  warn: '有提醒',
  failed: '失败',
  stopped: '已停止',
  skipped: '已跳过（本次不需要）',
}

function title(chip: StageChip): string {
  const parts = [`${chip.index}. ${chip.label}`, STATUS_TEXT[chip.status]]
  if (chip.elapsedMs) parts.push(formatDuration(chip.elapsedMs))
  if (chip.retried) parts.push('有重试')
  return parts.join(' · ')
}
</script>

<template>
  <ol v-if="chips.length" class="stepper" :class="{ compact }" aria-label="阶段进度">
    <li
      v-for="chip in chips"
      :key="chip.stage"
      class="stage-item"
      :data-status="chip.status"
      :title="title(chip)"
      :aria-current="chip.status === 'running' ? 'step' : undefined"
    >
      <span class="dot">
        <span v-if="chip.status === 'running'" class="spinner" />
        <Icon v-else-if="chip.status === 'ok'" name="check" :size="compact ? 9 : 12" :stroke-width="2.6" />
        <Icon v-else-if="chip.status === 'failed'" name="x" :size="compact ? 9 : 12" :stroke-width="2.6" />
        <Icon v-else-if="chip.status === 'warn'" name="alert" :size="compact ? 9 : 12" :stroke-width="2.2" />
        <Icon v-else-if="chip.status === 'stopped'" name="stop" :size="compact ? 7 : 9" />
        <Icon v-else-if="!compact" :name="STAGE_ICONS[chip.stage]" :size="12" />
      </span>
      <span v-if="!compact" class="text">
        <span class="label">{{ chip.label }}</span>
        <span class="sub mono">
          <template v-if="chip.status === 'skipped'">跳过</template>
          <template v-else-if="chip.status === 'stopped'">已停止</template>
          <template v-else-if="chip.status === 'pending'">待开始</template>
          <template v-else-if="chip.elapsedMs">{{ formatDuration(chip.elapsedMs) }}</template>
          <template v-else-if="chip.status === 'running'">进行中</template>
        </span>
      </span>
      <span v-else class="sr-only">{{ title(chip) }}</span>
    </li>
  </ol>
</template>

<style scoped>
.stepper {
  list-style: none;
  display: flex;
  align-items: flex-start;
  gap: 0;
  min-width: 0;
}

.stage-item {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding-right: 10px;
}

/* 阶段之间的连接线 */
.stage-item:not(:last-child)::after {
  content: '';
  flex: 1;
  min-width: 8px;
  height: 1px;
  background: var(--border-light);
  margin-left: 2px;
}

.stage-item[data-status='ok']:not(:last-child)::after {
  background: var(--line-green);
}

.dot {
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1.5px solid var(--border-light);
  color: var(--text-dim);
  background: var(--bg-elevated);
  transition: var(--transition);
}

.stage-item[data-status='running'] .dot {
  border-color: var(--accent-cool);
  background: var(--tint-cool);
  animation: halo 1.8s ease-out infinite;
}

.stage-item[data-status='ok'] .dot {
  border-color: transparent;
  background: var(--tint-green);
  color: var(--accent-green);
}

.stage-item[data-status='warn'] .dot {
  border-color: transparent;
  background: var(--tint-warm);
  color: var(--accent-warm);
}

.stage-item[data-status='failed'] .dot {
  border-color: transparent;
  background: var(--tint-red);
  color: var(--accent-red);
}

.stage-item[data-status='stopped'] .dot {
  border-color: var(--border-strong);
  color: var(--text-muted);
}

.stage-item[data-status='skipped'] .dot {
  border-style: dashed;
  background: transparent;
  opacity: 0.6;
}

.text {
  display: flex;
  flex-direction: column;
  min-width: 0;
  line-height: 1.3;
}

.label {
  font-size: var(--text-sm);
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.stage-item[data-status='running'] .label {
  color: var(--text-primary);
  font-weight: 600;
}

.stage-item[data-status='ok'] .label {
  color: var(--text-secondary);
}

.stage-item[data-status='failed'] .label {
  color: var(--accent-red);
}

.stage-item[data-status='skipped'] .label {
  color: var(--text-dim);
  text-decoration: line-through;
  text-decoration-color: var(--border-strong);
}

.sub {
  font-size: 11px;
  color: var(--text-dim);
}

.stage-item[data-status='running'] .sub {
  color: var(--accent-cool);
}

.spinner {
  width: 11px;
  height: 11px;
}

/* ---- 紧凑：折叠标题里的小圆点 ---- */
.compact {
  flex: none;
  gap: 4px;
  align-items: center;
}

.compact .stage-item {
  flex: none;
  padding: 0;
  gap: 4px;
}

.compact .stage-item:not(:last-child)::after {
  width: 8px;
  flex: none;
  margin: 0;
}

.compact .dot {
  width: 14px;
  height: 14px;
  border-width: 1px;
  animation: none;
}

.compact .spinner {
  width: 8px;
  height: 8px;
}

@media (max-width: 720px) {
  .stepper:not(.compact) .stage-item:not([data-status='running']) .text {
    display: none;
  }
}
</style>
