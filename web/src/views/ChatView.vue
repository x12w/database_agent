<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import DatabaseManagerModal from '../components/DatabaseManagerModal.vue'
import Icon from '../components/Icon.vue'
import RunView from '../components/RunView.vue'
import SessionSidebar from '../components/SessionSidebar.vue'
import TableFilterModal from '../components/TableFilterModal.vue'
import TopBar from '../components/TopBar.vue'
import { useTicker } from '../composables/useTicker.ts'
import { formatDuration, runElapsedMs } from '../core/run.ts'
import { currentFocus } from '../core/timeline.ts'
import { chatStore, loadTableFilter } from '../stores/chat.ts'
import { databasesStore } from '../stores/databases.ts'

const MAX_LENGTH = 4000
const SIDEBAR_KEY = 'dbchat.sidebar.v1'
/** 离底部多近算"在看最新"：在这个范围内，新内容到来时自动跟随滚动。 */
const FOLLOW_THRESHOLD_PX = 96

const state = chatStore.state
const turns = chatStore.activeTurns
const dbState = databasesStore.state

const draft = ref('')
const scroller = ref<HTMLElement | null>(null)
const content = ref<HTMLElement | null>(null)
const input = ref<HTMLTextAreaElement | null>(null)
const showFilter = ref(false)
const showManager = ref(false)
const notice = ref<string | null>(null)
const following = ref(true)
const sidebarOpen = ref(readSidebarPref())

/** 只在有运行中的步骤时走动，空闲页面不做无谓重渲染。 */
const now = useTicker(() => state.streaming)

const suggestions = computed(() => dbState.suggestions.slice(0, 4))
const canSend = computed(() => draft.value.trim().length > 0 && !state.streaming)
const filterCount = computed(() => state.tableFilter?.length ?? 0)

/** 正在跑的那一轮（输入框上方的实时状态条用）。 */
const liveTurn = computed(() => {
  if (!state.streaming) return null
  const last = turns.value[turns.value.length - 1]
  return last && last.run.status === 'running' ? last : null
})
const liveFocus = computed(() => (liveTurn.value ? currentFocus(liveTurn.value.run, now.value) : null))
const liveElapsed = computed(() =>
  liveTurn.value ? formatDuration(runElapsedMs(liveTurn.value.run, now.value)) : '',
)

const currentDb = computed(() => databasesStore.current.value)
const tableCount = computed(() => dbState.status?.table_count ?? dbState.status?.tables?.length ?? null)

function readSidebarPref(): boolean {
  try {
    const stored = localStorage.getItem(SIDEBAR_KEY)
    if (stored !== null) return stored === '1'
  } catch {
    /* 忽略 */
  }
  return typeof window === 'undefined' || window.innerWidth > 860
}

function toggleSidebar(): void {
  sidebarOpen.value = !sidebarOpen.value
  try {
    localStorage.setItem(SIDEBAR_KEY, sidebarOpen.value ? '1' : '0')
  } catch {
    /* 忽略 */
  }
}

// ---- 滚动跟随 --------------------------------------------------------------

let resizeObserver: ResizeObserver | null = null

function distanceFromBottom(): number {
  const el = scroller.value
  if (!el) return 0
  return el.scrollHeight - el.scrollTop - el.clientHeight
}

function onScroll(): void {
  following.value = distanceFromBottom() < FOLLOW_THRESHOLD_PX
}

async function scrollToBottom(smooth = false): Promise<void> {
  await nextTick()
  const el = scroller.value
  if (!el) return
  el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  following.value = true
}

onMounted(async () => {
  if (dbState.profiles.length === 0) await databasesStore.load()
  if (dbState.currentId && state.dbId !== dbState.currentId) {
    chatStore.state.dbId = dbState.currentId
    chatStore.state.tableFilter = loadTableFilter(dbState.currentId)
  }
  // 内容高度一变（新步骤、流式回答、图表加载）就看要不要跟随到底部。
  if (typeof ResizeObserver !== 'undefined' && content.value) {
    resizeObserver = new ResizeObserver(() => {
      if (following.value) void scrollToBottom()
    })
    resizeObserver.observe(content.value)
  }
  await scrollToBottom()
  input.value?.focus()
})

onBeforeUnmount(() => resizeObserver?.disconnect())

watch(
  () => chatStore.activeSession.value.id,
  () => void scrollToBottom(),
)

// ---- 输入 ------------------------------------------------------------------

async function submit(): Promise<void> {
  const text = draft.value.trim()
  if (!text || state.streaming) return
  draft.value = ''
  autoGrow()
  following.value = true
  const pending = chatStore.send(text)
  await scrollToBottom()
  await pending
}

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void submit()
  }
}

function autoGrow(): void {
  const el = input.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = `${Math.min(el.scrollHeight, 180)}px`
}

async function useSuggestion(text: string): Promise<void> {
  draft.value = text
  await submit()
}

function retry(turnId: string): void {
  following.value = true
  void chatStore.retry(turnId)
}

// ---- 数据库 ----------------------------------------------------------------

/** 切换数据库：连接状态跟着换，会话重置（旧行为）。 */
async function onDbSelect(id: string): Promise<void> {
  const next = id || null
  await databasesStore.select(next)
  chatStore.setDb(next)
}

/** 管理面板里改完配置后重新读一遍列表。 */
async function onManagerChanged(): Promise<void> {
  await databasesStore.load()
  if (dbState.currentId !== state.dbId) chatStore.setDb(dbState.currentId)
}

async function rebuild(): Promise<void> {
  try {
    notice.value = await databasesStore.rebuild(chatStore.activeSession.value.id)
  } catch (error) {
    notice.value = error instanceof Error ? error.message : '重建失败'
  }
}

function onFilterSaved(message: string): void {
  notice.value = message
}

const filterSessionId = computed(() => chatStore.activeSession.value.id)
</script>

<template>
  <div class="app-shell">
    <TopBar
      @new-chat="chatStore.newChat()"
      @open-filter="showFilter = true"
      @open-manager="showManager = true"
      @rebuild="rebuild"
      @select="onDbSelect"
      @toggle-sidebar="toggleSidebar"
    />

    <div class="body">
      <SessionSidebar v-if="sidebarOpen" class="sidebar" />
      <div v-if="sidebarOpen" class="scrim" @click="toggleSidebar" />

      <main class="chat">
        <div ref="scroller" class="messages" @scroll.passive="onScroll">
          <div ref="content" class="column">
            <!-- ── 欢迎页 ─────────────────────────────────────── -->
            <section v-if="turns.length === 0" class="welcome">
              <span class="hero-icon"><Icon name="database" :size="26" /></span>
              <h2>用自然语言提问，我来查库回答</h2>
              <p class="lead">
                我会把每一步都摆出来：正在理解问题、制定计划、查了哪些表、结果够不够、
                花了多久 —— 你随时知道我在做什么。
              </p>

              <div v-if="currentDb" class="db-card">
                <span class="status-dot" :data-tone="dbState.statusTone" />
                <span class="db-name">{{ currentDb.name || currentDb.database }}</span>
                <span class="db-meta">
                  {{ dbState.statusLabel }}
                  <template v-if="filterCount"> · 已筛选 {{ filterCount }} 张表</template>
                </span>
              </div>
              <div v-else class="db-card warn">
                <Icon name="alert" :size="15" />
                <span>还没有选择数据库。</span>
                <button type="button" class="btn" @click="showManager = true">
                  <Icon name="plus" :size="13" /> 添加数据库
                </button>
              </div>

              <div class="examples">
                <span class="examples-title">可以这样问</span>
                <div class="example-grid">
                  <button
                    v-for="suggestion in suggestions"
                    :key="suggestion"
                    type="button"
                    class="example"
                    :disabled="state.streaming"
                    @click="useSuggestion(suggestion)"
                  >
                    <Icon name="message" :size="14" />
                    <span>{{ suggestion }}</span>
                    <Icon class="go" name="chevron-right" :size="14" />
                  </button>
                </div>
              </div>

              <ol class="how">
                <li><Icon name="compass" :size="14" /><span><b>理解问题</b>读取结构、分析意图</span></li>
                <li><Icon name="route" :size="14" /><span><b>查询数据</b>制定计划、写 SQL、检查结果</span></li>
                <li><Icon name="chart" :size="14" /><span><b>计算 / 绘图</b>按需进行</span></li>
                <li><Icon name="message" :size="14" /><span><b>组织回答</b>用自然语言说清楚</span></li>
              </ol>
            </section>

            <RunView
              v-for="turn in turns"
              :key="turn.id"
              :text="turn.text"
              :run="turn.run"
              :now="now"
              :can-retry="!state.streaming"
              @retry="retry(turn.id)"
            />
          </div>
        </div>

        <div class="dock">
          <div class="column">
            <button
              v-if="!following && turns.length > 0"
              type="button"
              class="jump"
              @click="scrollToBottom(true)"
            >
              <Icon name="arrow-down" :size="14" />
              {{ state.streaming ? '跟随最新进展' : '回到最新' }}
            </button>

            <p v-if="notice" class="notice" role="status">
              <Icon name="check" :size="14" />
              <span>{{ notice }}</span>
              <button type="button" class="icon-btn sm" title="关闭" @click="notice = null">
                <Icon name="x" :size="13" />
              </button>
            </p>

            <div class="composer" :class="{ busy: state.streaming }">
              <!-- 实时状态条：滚动到别处也能看到 agent 此刻在做什么 -->
              <button
                v-if="liveFocus"
                type="button"
                class="live"
                :data-tone="liveFocus.tone"
                title="跳到当前进展"
                @click="scrollToBottom(true)"
              >
                <span class="spinner" />
                <span class="live-title">{{ liveFocus.title }}</span>
                <span v-if="liveFocus.action" class="live-action">› {{ liveFocus.action }}</span>
                <span v-else-if="liveFocus.trail.length" class="live-action">· {{ liveFocus.trail.join(' · ') }}</span>
                <span class="live-time mono">{{ liveElapsed }}</span>
              </button>

              <textarea
                ref="input"
                v-model="draft"
                rows="1"
                :maxlength="MAX_LENGTH"
                :placeholder="state.streaming ? '等这一轮回答完成后再提问…' : '输入问题，例如：有哪些人缺考？'"
                @input="autoGrow"
                @keydown="onKeydown"
              />

              <div class="composer-foot">
                <button
                  type="button"
                  class="chip-btn"
                  :class="{ on: filterCount > 0 }"
                  title="选择参与查询的表"
                  @click="showFilter = true"
                >
                  <Icon name="filter" :size="12" />
                  {{ filterCount ? `已筛选 ${filterCount} 张表` : `全部表${tableCount ? `（${tableCount}）` : ''}` }}
                </button>
                <span v-if="state.lastError" class="error">{{ state.lastError }}</span>
                <span class="spacer" />
                <span class="hint">Enter 发送 · Shift + Enter 换行</span>
                <span v-if="draft.length > MAX_LENGTH * 0.8" class="count mono">{{ draft.length }} / {{ MAX_LENGTH }}</span>
                <button
                  v-if="state.streaming"
                  type="button"
                  class="round stop"
                  title="停止本次回答"
                  @click="chatStore.stop()"
                >
                  <Icon name="stop" :size="14" />
                </button>
                <button v-else type="button" class="round send" :disabled="!canSend" title="发送（Enter）" @click="submit">
                  <Icon name="send" :size="16" :stroke-width="2.2" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>

    <TableFilterModal
      v-if="showFilter"
      :db-id="dbState.currentId"
      :session-id="filterSessionId"
      @close="showFilter = false"
      @saved="onFilterSaved"
    />

    <DatabaseManagerModal v-if="showManager" @close="showManager = false" @changed="onManagerChanged" />
  </div>
</template>

<style scoped>
.app-shell {
  height: 100%;
  display: flex;
  flex-direction: column;
}

.body {
  position: relative;
  flex: 1;
  display: flex;
  min-height: 0;
}

.scrim {
  display: none;
}

.chat {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--bg-primary);
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 0 24px;
}

.column {
  width: 100%;
  max-width: var(--content-width);
  margin: 0 auto;
}

/* ---- 欢迎页 ---- */
.welcome {
  margin: 9vh auto 40px;
  max-width: 660px;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14px;
}

.hero-icon {
  width: 56px;
  height: 56px;
  border-radius: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-cool);
  background: var(--tint-cool);
  border: 1px solid var(--line-cool);
}

.welcome h2 {
  font-size: var(--text-2xl);
  font-weight: 650;
  letter-spacing: 0.01em;
}

.lead {
  font-size: var(--text-sm);
  color: var(--text-muted);
  line-height: 1.8;
  max-width: 520px;
}

.db-card {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 8px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-light);
  background: var(--bg-surface);
  font-size: var(--text-sm);
}

.db-card.warn {
  color: var(--accent-warm);
  border-color: var(--line-warm);
  background: var(--tint-warm);
}

.db-name {
  font-weight: 600;
}

.db-meta {
  color: var(--text-muted);
  font-size: var(--text-xs);
}

.examples {
  width: 100%;
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.examples-title {
  font-size: var(--text-xs);
  color: var(--text-dim);
  letter-spacing: 0.06em;
}

.example-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 10px;
}

.example {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  text-align: left;
  transition: var(--transition);
}

.example .icon:first-child {
  color: var(--accent-cool);
}

.example span {
  flex: 1;
}

.example .go {
  color: var(--text-dim);
  transition: var(--transition);
}

.example:hover:not(:disabled) {
  border-color: var(--line-cool);
  color: var(--text-primary);
  background: var(--bg-elevated);
}

.example:hover:not(:disabled) .go {
  color: var(--accent-cool);
  transform: translateX(2px);
}

.how {
  list-style: none;
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8px 18px;
  margin-top: 16px;
  font-size: var(--text-xs);
  color: var(--text-dim);
}

.how li {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.how b {
  font-weight: 500;
  color: var(--text-muted);
  margin-right: 4px;
}

/* ---- 底部：输入区 ---- */
.dock {
  position: relative;
  padding: 0 24px 16px;
  background: linear-gradient(to bottom, transparent, var(--bg-primary) 18px);
}

.jump {
  position: absolute;
  left: 50%;
  top: -44px;
  transform: translateX(-50%);
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  box-shadow: var(--shadow);
  font-size: var(--text-xs);
  color: var(--text-secondary);
  z-index: 2;
}

.jump:hover {
  color: var(--text-primary);
  border-color: var(--line-cool);
}

.notice {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  padding: 6px 6px 6px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-elevated);
  font-size: var(--text-xs);
  color: var(--text-secondary);
}

.notice > .icon {
  color: var(--accent-green);
}

.notice span {
  flex: 1;
}

.composer {
  border: 1px solid var(--border-light);
  border-radius: var(--radius-xl);
  background: var(--bg-surface);
  box-shadow: var(--shadow);
  transition: var(--transition);
  overflow: hidden;
}

.composer:focus-within {
  border-color: var(--line-cool);
}

.live {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 14px;
  font-size: var(--text-xs);
  text-align: left;
  color: var(--text-secondary);
  background: var(--tint-cool);
  border-bottom: 1px solid var(--border);
}

.live[data-tone='waiting'] {
  background: var(--tint-warm);
}

.live-title {
  font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap;
}

.live-action {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--text-muted);
}

.live-time {
  margin-left: auto;
  color: var(--accent-cool);
}

textarea {
  display: block;
  width: 100%;
  resize: none;
  max-height: 180px;
  padding: 14px 16px 6px;
  border: none;
  background: transparent;
  line-height: 1.6;
  font-size: var(--text-base);
}

textarea:focus-visible {
  outline: none;
}

.composer-foot {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 8px 8px 12px;
  font-size: var(--text-xs);
  color: var(--text-dim);
}

.chip-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--border);
  color: var(--text-muted);
  font-size: var(--text-xs);
  transition: var(--transition);
}

.chip-btn:hover {
  color: var(--text-primary);
  border-color: var(--border-strong);
}

.chip-btn.on {
  color: var(--accent-cool);
  border-color: var(--line-cool);
  background: var(--tint-cool);
}

.spacer {
  flex: 1;
}

.error {
  color: var(--accent-red);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.round {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  transition: var(--transition);
}

.send {
  color: var(--on-accent);
  background: var(--accent-cool);
}

.send:hover:not(:disabled) {
  background: var(--accent-cool-dim);
}

.send:disabled {
  opacity: 1;
  color: var(--text-dim);
  background: var(--bg-hover);
}

.stop {
  color: var(--accent-red);
  background: var(--tint-red);
  border: 1px solid var(--line-red);
}

.stop:hover {
  background: color-mix(in srgb, var(--accent-red) 20%, transparent);
}

@media (max-width: 860px) {
  .sidebar {
    position: absolute;
    inset: 0 auto 0 0;
    z-index: 20;
    box-shadow: var(--shadow-lg);
  }

  .scrim {
    display: block;
    position: absolute;
    inset: 0;
    z-index: 19;
    background: var(--overlay);
  }

  .messages,
  .dock {
    padding-left: 14px;
    padding-right: 14px;
  }

  .hint {
    display: none;
  }
}
</style>
