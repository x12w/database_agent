<script setup lang="ts">
import { computed, ref } from 'vue'

import AgentProcess from './AgentProcess.vue'
import ArtifactGallery from './ArtifactGallery.vue'
import FailureCard from './FailureCard.vue'
import Icon from './Icon.vue'
import MarkdownBlock from './MarkdownBlock.vue'
import { formatDuration, runElapsedMs, type RunState } from '../core/run.ts'

/**
 * 一次提问的完整呈现：用户消息 → agent 执行过程 → 回答（+ 图表 / 失败 / 备注）→ 操作栏。
 *
 * 流式中的回答走插值（转义），只有结束后才交给 markdown 渲染器 ——
 * 旧实现把模型输出直接 `innerHTML +=` 进 DOM，那是 XSS。
 */
const props = defineProps<{
  text: string
  run: RunState
  now: number
  canRetry: boolean
}>()

defineEmits<{ retry: [] }>()

const finished = computed(() => props.run.status !== 'running')


/** 回答下方的统计：耗时 · 查询次数 · 行数 · 图表数。 */
const stats = computed(() => {
  if (!finished.value || props.run.status === 'failed') return []
  const out: { icon: 'clock' | 'database' | 'table' | 'chart'; text: string }[] = [
    { icon: 'clock', text: formatDuration(runElapsedMs(props.run, props.now)) },
  ]
  const { queries, rows, charts } = props.run.stats
  if (queries > 0) out.push({ icon: 'database', text: `${queries} 次查询` })
  if (rows > 0) out.push({ icon: 'table', text: `${rows} 行数据` })
  if (charts > 0) out.push({ icon: 'chart', text: `${charts} 张图表` })
  return out
})

const profileLabel = computed(() => {
  const profile = props.run.profile
  if (!profile) return null
  return profile.dialect_label ? `${profile.name} · ${profile.dialect_label}` : profile.name
})

const copied = ref(false)
async function copyAnswer(): Promise<void> {
  try {
    await navigator.clipboard.writeText(props.run.answer)
    copied.value = true
    setTimeout(() => (copied.value = false), 1600)
  } catch {
    copied.value = false
  }
}
</script>

<template>
  <article class="turn">
    <div class="user">
      <p class="user-text">{{ text }}</p>
      <span class="avatar user-avatar" aria-hidden="true"><Icon name="user" :size="15" /></span>
    </div>

    <div class="agent">
      <span class="avatar agent-avatar" :class="{ live: !finished }" aria-hidden="true">
        <Icon name="database" :size="15" />
      </span>

      <div class="agent-body">
        <div class="agent-meta">
          <span class="agent-name">数问DataMind</span>
          <span v-if="profileLabel" class="agent-db">{{ profileLabel }}</span>
          <span v-if="run.status === 'partial'" class="pill warn">部分完成</span>
        </div>

        <AgentProcess :run="run" :now="now" />

        <div v-if="run.answerStarted || run.answer" class="answer">
          <!-- 流式中：插值转义，逐字增长 -->
          <p v-if="!finished" class="answer-stream">{{ run.answer }}<span class="caret" /></p>
          <!-- 结束后：整段 markdown 渲染（已经过 sanitize） -->
          <MarkdownBlock v-else-if="run.answer" :text="run.answer" />
        </div>

        <!-- 图表一生成就出现在这里，不藏在可折叠的执行过程里 -->
        <ArtifactGallery v-if="run.artifacts.length" :artifacts="run.artifacts" />

        <ul v-if="run.caveats.length" class="caveats">
          <li v-for="caveat in run.caveats" :key="caveat">
            <Icon name="alert" :size="13" />
            <span>{{ caveat }}</span>
          </li>
        </ul>

        <FailureCard
          v-if="run.failure"
          :failure="run.failure"
          :can-retry="canRetry"
          @retry="$emit('retry')"
        />

        <footer v-if="finished && run.status !== 'failed'" class="foot">
          <span class="stats">
            <span class="done-mark">{{ run.status === 'partial' ? '部分完成' : '完成' }}</span>
            <span v-for="item in stats" :key="item.text" class="stat mono">
              <Icon :name="item.icon" :size="12" />{{ item.text }}
            </span>
          </span>
          <span class="actions">
            <button
              v-if="run.answer"
              type="button"
              class="icon-btn sm"
              :title="copied ? '已复制' : '复制回答'"
              @click="copyAnswer"
            >
              <Icon :name="copied ? 'check' : 'copy'" :size="14" />
            </button>
            <button
              v-if="canRetry"
              type="button"
              class="icon-btn sm"
              title="重新回答这个问题"
              @click="$emit('retry')"
            >
              <Icon name="retry" :size="14" />
            </button>
          </span>
        </footer>
      </div>
    </div>
  </article>
</template>

<style scoped>
.turn {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 22px 0 26px;
}

.turn + .turn {
  border-top: 1px solid var(--border);
}

.avatar {
  flex: none;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

/* ---- 用户消息：右侧气泡 ---- */
.user {
  display: flex;
  justify-content: flex-end;
  align-items: flex-start;
  gap: 10px;
}

.user-avatar {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

.user-text {
  max-width: min(80%, 640px);
  padding: 10px 14px;
  border-radius: var(--radius-lg) 4px var(--radius-lg) var(--radius-lg);
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

/* ---- agent ---- */
.agent {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.agent-avatar {
  color: var(--accent-cool);
  background: var(--tint-cool);
  border: 1px solid var(--line-cool);
}

.agent-avatar.live {
  animation: halo 1.8s ease-out infinite;
}

.agent-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.agent-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 30px;
  font-size: var(--text-xs);
}

.agent-name {
  font-weight: 600;
  font-size: var(--text-sm);
  color: var(--text-primary);
}

.agent-db {
  color: var(--text-muted);
}

.pill {
  font-size: 11px;
  border-radius: 999px;
  padding: 0 8px;
  line-height: 1.7;
}

.pill.warn {
  color: var(--accent-warm);
  background: var(--tint-warm);
}

.answer {
  padding: 2px 2px 0;
}

.answer-stream {
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--text-primary);
  line-height: 1.75;
}

.caret {
  display: inline-block;
  width: 7px;
  height: 1em;
  margin-left: 2px;
  vertical-align: text-bottom;
  background: var(--accent-cool);
  border-radius: 1px;
  animation: blink 1.1s steps(2, start) infinite;
}

.caveats {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  background: var(--tint-warm);
  font-size: var(--text-xs);
  color: var(--accent-warm-dim);
}

.caveats li {
  display: flex;
  gap: 6px;
  align-items: flex-start;
}

.caveats .icon {
  margin-top: 2px;
}

/* ---- 操作栏 ---- */
.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-top: 2px;
}

.stats {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  font-size: var(--text-xs);
  color: var(--text-dim);
}

.done-mark {
  color: var(--accent-green);
}

.stat {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.actions {
  display: inline-flex;
  gap: 2px;
}

@media (max-width: 720px) {
  .avatar {
    display: none;
  }

  .user-text {
    max-width: 100%;
  }
}
</style>
