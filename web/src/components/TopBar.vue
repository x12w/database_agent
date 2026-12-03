<script setup lang="ts">
import { computed } from 'vue'

import Icon from './Icon.vue'
import { useTheme } from '../composables/useTheme.ts'
import { navigate } from '../router.ts'
import { chatStore } from '../stores/chat.ts'
import { databasesStore } from '../stores/databases.ts'

/**
 * 顶栏：左边是"在查哪个库、连没连上"，右边是操作。
 *
 * 操作按使用频率分两组：库相关（筛选表 / 管理连接 / 重建缓存）用图标按钮，
 * 页面跳转（知识管理 / 设置）用文字按钮。图标按钮都有 title 提示。
 */
const emit = defineEmits<{
  newChat: []
  openFilter: []
  openManager: []
  rebuild: []
  select: [id: string]
  toggleSidebar: []
}>()

const state = databasesStore.state
const { theme, toggle: toggleTheme } = useTheme()

const options = computed(() =>
  state.profiles.map((p) => ({
    id: p.id,
    label: p.name ? `${p.name}（${p.database}）` : p.database,
  })),
)

const filterCount = computed(() => chatStore.state.tableFilter?.length ?? 0)
const llmLimited = computed(() => state.health?.llm_available === false)

function onSelect(event: Event): void {
  // 切换数据库由上层处理（要同时重置会话与表筛选）。
  emit('select', (event.target as HTMLSelectElement).value)
}
</script>

<template>
  <header class="topbar">
    <div class="left">
      <button type="button" class="icon-btn" title="显示 / 隐藏会话列表" @click="$emit('toggleSidebar')">
        <Icon name="panel" :size="17" />
      </button>
      <div class="brand">
        <span class="logo"><Icon name="database" :size="16" /></span>
        <h1>数问DataMind<span class="sub">智能查询助手</span></h1>
      </div>

      <span class="divider" aria-hidden="true" />

      <label class="db-pill" :data-tone="state.statusTone" :title="state.statusLabel">
        <span class="status-dot" :data-tone="state.statusTone" />
        <span class="sr-only">当前数据库</span>
        <select class="db-select" :value="state.currentId ?? ''" :disabled="state.loading" @change="onSelect">
          <option v-if="state.profiles.length === 0" value="">无可用数据库</option>
          <option v-for="option in options" :key="option.id" :value="option.id">{{ option.label }}</option>
        </select>
        <Icon class="caret" name="chevron-down" :size="13" />
      </label>
      <button
        type="button"
        class="status"
        :title="`${state.statusLabel}（点击刷新连接）`"
        @click="databasesStore.refreshConnection()"
      >
        <span class="status-label">{{ state.busyLabel ?? state.statusLabel }}</span>
        <Icon name="refresh" :size="12" />
      </button>
    </div>

    <div class="right">
      <span class="mode-badge" :data-mode="llmLimited ? 'limited' : 'llm'" :title="llmLimited ? '未配置模型：只能回答结构类问题' : '已连接模型服务'">
        <Icon :name="llmLimited ? 'alert' : 'bolt'" :size="12" />
        {{ databasesStore.llmMode }}
      </span>

      <div class="group">
        <button type="button" class="icon-btn" :class="{ on: filterCount > 0 }" title="筛选参与查询的表" @click="$emit('openFilter')">
          <Icon name="filter" :size="16" />
          <span v-if="filterCount > 0" class="count">{{ filterCount }}</span>
        </button>
        <button type="button" class="icon-btn" title="管理数据库连接" @click="$emit('openManager')">
          <Icon name="database" :size="16" />
        </button>
        <button type="button" class="icon-btn" title="重建数据库结构缓存" @click="$emit('rebuild')">
          <Icon name="layers" :size="16" />
        </button>
      </div>

      <span class="divider" aria-hidden="true" />

      <button type="button" class="nav-btn" @click="navigate('/admin')">
        <Icon name="book-open" :size="15" /><span>知识管理</span>
      </button>
      <button type="button" class="nav-btn" @click="navigate('/settings')">
        <Icon name="sliders" :size="15" /><span>设置</span>
      </button>
      <button
        type="button"
        class="icon-btn"
        :title="theme === 'dark' ? '切换到浅色主题' : '切换到深色主题'"
        @click="toggleTheme"
      >
        <Icon :name="theme === 'dark' ? 'sun' : 'moon'" :size="16" />
      </button>
    </div>
  </header>
</template>

<style scoped>
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  height: 52px;
  padding: 0 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.left,
.right {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.logo {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--accent-cool);
  background: var(--tint-cool);
  border: 1px solid var(--line-cool);
}

h1 {
  font-size: var(--text-base);
  font-weight: 650;
  white-space: nowrap;
  letter-spacing: 0.01em;
}

.sub {
  margin-left: 8px;
  font-size: var(--text-xs);
  font-weight: 400;
  color: var(--text-muted);
}

.divider {
  width: 1px;
  height: 20px;
  background: var(--border);
  margin: 0 4px;
}

/* ---- 数据库选择 ---- */
.db-pill {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  height: 32px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  transition: var(--transition);
  min-width: 0;
}

.db-pill:hover {
  border-color: var(--border-strong);
}

.db-pill:focus-within {
  border-color: var(--line-cool);
}

.db-select {
  appearance: none;
  -webkit-appearance: none;
  border: none;
  background: transparent;
  padding: 0 16px 0 0;
  margin-right: -16px;
  max-width: 240px;
  font-size: var(--text-sm);
  font-weight: 500;
  color: var(--text-primary);
  cursor: pointer;
  text-overflow: ellipsis;
}

.db-select:focus-visible {
  outline: none;
}

.db-select option {
  background: var(--bg-elevated);
  color: var(--text-primary);
}

.caret {
  color: var(--text-dim);
  pointer-events: none;
}

.status {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 8px;
  border-radius: var(--radius-sm);
  font-size: var(--text-xs);
  color: var(--text-muted);
  min-width: 0;
}

.status .icon {
  opacity: 0;
  transition: var(--transition);
}

.status:hover {
  background: var(--bg-hover);
  color: var(--text-secondary);
}

.status:hover .icon {
  opacity: 1;
}

.status-label {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  max-width: 220px;
}

/* ---- 右侧 ---- */
.mode-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: var(--text-xs);
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--border-light);
  color: var(--text-muted);
  white-space: nowrap;
}

.mode-badge[data-mode='llm'] {
  color: var(--accent-cool);
  border-color: var(--line-cool);
  background: var(--tint-cool);
}

.mode-badge[data-mode='limited'] {
  color: var(--accent-warm);
  border-color: var(--line-warm);
  background: var(--tint-warm);
}

.group {
  display: flex;
  align-items: center;
  gap: 2px;
}

.icon-btn {
  position: relative;
}

.icon-btn.on {
  color: var(--accent-cool);
}

.count {
  position: absolute;
  top: 2px;
  right: 1px;
  min-width: 15px;
  height: 15px;
  padding: 0 3px;
  border-radius: 999px;
  font-size: 10px;
  line-height: 15px;
  text-align: center;
  color: var(--on-accent);
  background: var(--accent-cool);
}

.nav-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  font-size: var(--text-sm);
  color: var(--text-secondary);
  white-space: nowrap;
  transition: var(--transition);
}

.nav-btn:hover {
  color: var(--text-primary);
  background: var(--bg-hover);
}

@media (max-width: 1080px) {
  .brand .sub,
  .status {
    display: none;
  }
}

@media (max-width: 860px) {
  .mode-badge,
  .nav-btn span,
  .divider {
    display: none;
  }
}

@media (max-width: 560px) {
  .brand h1 {
    display: none;
  }

  .db-select {
    max-width: 130px;
  }
}
</style>
