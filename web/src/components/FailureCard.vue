<script setup lang="ts">
import DisclosureBlock from './DisclosureBlock.vue'
import Icon from './Icon.vue'
import type { RunFailure } from '../core/run.ts'

/**
 * `run.failed` 的展示：友好文案 + 可重试时的"重试"。
 *
 * `error_detail`（原始报错）永远在折叠里，且后端默认根本不发。
 * 用户主动停止（`failure.stopped`）不是错误：中性配色，按钮叫"重新回答"。
 */
defineProps<{
  failure: RunFailure
  canRetry: boolean
}>()

defineEmits<{ retry: [] }>()
</script>

<template>
  <div class="failure" :class="{ stopped: failure.stopped }" role="status">
    <div class="failure-row">
      <span class="failure-icon" aria-hidden="true">
        <Icon :name="failure.stopped ? 'stop' : 'alert'" :size="failure.stopped ? 13 : 15" />
      </span>
      <div class="failure-text">
        <span class="failure-title">{{ failure.stopped ? '已停止回答' : '本次回答没有完成' }}</span>
        <span class="failure-message">
          {{ failure.stopped ? '已完成的步骤保留在上方，需要时可以重新回答。' : failure.message }}
        </span>
      </div>
      <button v-if="canRetry && failure.retryable" type="button" class="btn retry" @click="$emit('retry')">
        <Icon name="retry" :size="13" /> {{ failure.stopped ? '重新回答' : '重试' }}
      </button>
    </div>
    <DisclosureBlock
      v-if="failure.errorDetail"
      class="detail"
      label="查看错误详情"
      tone="error"
      :text="failure.errorDetail"
    />
  </div>
</template>

<style scoped>
.failure {
  border: 1px solid var(--line-red);
  background: var(--tint-red);
  border-radius: var(--radius-md);
  padding: 12px 14px;
}

.failure-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.failure-icon {
  color: var(--accent-red);
  display: inline-flex;
  margin-top: 2px;
}

.failure-text {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.failure-title {
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--accent-red);
}

.failure-message {
  font-size: var(--text-sm);
  color: var(--text-primary);
}

.retry {
  flex: none;
}

.detail {
  margin-left: 25px;
}

.failure.stopped {
  border-color: var(--border);
  background: var(--bg-elevated);
}

.failure.stopped .failure-icon {
  color: var(--text-muted);
}

.failure.stopped .failure-title {
  color: var(--text-primary);
}

.failure.stopped .failure-message {
  color: var(--text-muted);
}
</style>
