<script setup lang="ts">
import { computed, ref } from 'vue'

import Icon from './Icon.vue'
import { chatStore, type ChatSession } from '../stores/chat.ts'
import { databasesStore } from '../stores/databases.ts'

/**
 * 会话历史（本地持久化）。切换会话不会清空别的会话；
 * 切换数据库会按旧行为开一个新会话。
 *
 * 按时间分组（今天 / 昨天 / 7 天内 / 更早），支持按标题搜索；
 * 正在回答的会话带一个转圈，切走了也看得到它还在跑。
 */
const state = chatStore.state
const query = ref('')

const DAY = 24 * 60 * 60 * 1000

function startOfDay(ts: number): number {
  const d = new Date(ts)
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

function bucket(ts: number): string {
  const today = startOfDay(Date.now())
  if (ts >= today) return '今天'
  if (ts >= today - DAY) return '昨天'
  if (ts >= today - 7 * DAY) return '7 天内'
  return '更早'
}

const groups = computed(() => {
  const needle = query.value.trim().toLowerCase()
  const order = ['今天', '昨天', '7 天内', '更早']
  const map = new Map<string, ChatSession[]>()
  const sorted = [...state.sessions].sort((a, b) => b.updatedAt - a.updatedAt)
  for (const session of sorted) {
    if (needle && !session.title.toLowerCase().includes(needle)) continue
    const key = bucket(session.updatedAt)
    const list = map.get(key) ?? []
    list.push(session)
    map.set(key, list)
  }
  return order.filter((key) => map.has(key)).map((key) => ({ key, sessions: map.get(key)! }))
})

function fmt(ts: number): string {
  const d = new Date(ts)
  const time = `${d.getHours().toString().padStart(2, '0')}:${d.getMinutes().toString().padStart(2, '0')}`
  return bucket(ts) === '今天' ? time : `${d.getMonth() + 1}/${d.getDate()} ${time}`
}

function dbName(id: string | null): string | null {
  if (!id) return null
  const profile = databasesStore.state.profiles.find((p) => p.id === id)
  return profile ? profile.name || profile.database : null
}

function isLive(session: ChatSession): boolean {
  return state.streaming && session.id === state.activeSessionId
}
</script>

<template>
  <aside class="sidebar">
    <div class="sidebar-head">
      <button type="button" class="new-chat" @click="chatStore.newChat()">
        <Icon name="plus" :size="15" />
        新建会话
      </button>
      <label class="search">
        <Icon name="search" :size="14" />
        <span class="sr-only">搜索会话</span>
        <input v-model="query" type="search" placeholder="搜索会话" />
      </label>
    </div>

    <nav class="list" aria-label="会话历史">
      <section v-for="group in groups" :key="group.key" class="group">
        <h3 class="group-title">{{ group.key }}</h3>
        <ul>
          <li v-for="session in group.sessions" :key="session.id">
            <div class="row" :class="{ active: session.id === state.activeSessionId }">
              <button type="button" class="open" @click="chatStore.selectSession(session.id)">
                <span class="name">
                  <span v-if="isLive(session)" class="spinner" />
                  <span class="name-text">{{ session.title }}</span>
                </span>
                <span class="when">
                  <span class="mono">{{ fmt(session.updatedAt) }}</span>
                  <span v-if="session.turns.length"> · {{ session.turns.length }} 问</span>
                  <span v-if="dbName(session.dbId)" class="db"> · {{ dbName(session.dbId) }}</span>
                </span>
              </button>
              <button
                type="button"
                class="del"
                title="删除会话"
                @click.stop="chatStore.deleteSession(session.id)"
              >
                <Icon name="trash" :size="13" />
              </button>
            </div>
          </li>
        </ul>
      </section>
      <p v-if="groups.length === 0" class="empty">没有匹配的会话</p>
    </nav>
  </aside>
</template>

<style scoped>
.sidebar {
  width: 248px;
  flex: none;
  border-right: 1px solid var(--border);
  background: var(--bg-surface);
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.sidebar-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 10px 8px;
}

.new-chat {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  border-radius: var(--radius-md);
  border: 1px solid var(--line-cool);
  background: var(--tint-cool);
  color: var(--accent-cool);
  font-size: var(--text-sm);
  font-weight: 500;
  transition: var(--transition);
}

.new-chat:hover {
  background: color-mix(in srgb, var(--accent-cool) 20%, transparent);
}

.search {
  display: flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg-input);
  color: var(--text-dim);
}

.search:focus-within {
  border-color: var(--line-cool);
}

.search input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  padding: 0;
  font-size: var(--text-sm);
}

.search input:focus-visible {
  outline: none;
}

.list {
  flex: 1;
  overflow: auto;
  padding: 4px 8px 12px;
}

.group + .group {
  margin-top: 10px;
}

.group-title {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-dim);
  letter-spacing: 0.06em;
  padding: 4px 8px;
}

.group ul {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.row {
  display: flex;
  align-items: center;
  border-radius: var(--radius-sm);
  transition: var(--transition);
}

.row:hover {
  background: var(--bg-hover);
}

.row.active {
  background: var(--bg-elevated);
  box-shadow: inset 2px 0 0 var(--accent-cool), var(--shadow-sm);
}

.open {
  flex: 1;
  min-width: 0;
  text-align: left;
  padding: 7px 8px 7px 10px;
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.name-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.spinner {
  width: 10px;
  height: 10px;
}

.row.active .name {
  color: var(--text-primary);
  font-weight: 500;
}

.when {
  font-size: 11px;
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.del {
  flex: none;
  display: inline-flex;
  padding: 6px 8px;
  color: var(--text-dim);
  opacity: 0;
  transition: var(--transition);
}

.row:hover .del,
.del:focus-visible {
  opacity: 1;
}

.del:hover {
  color: var(--accent-red);
}

.empty {
  padding: 16px 8px;
  font-size: var(--text-xs);
  color: var(--text-dim);
  text-align: center;
}
</style>
