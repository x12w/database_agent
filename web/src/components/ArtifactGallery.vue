<script setup lang="ts">
import type { Artifact } from '../core/run.ts'

/** `artifact.created` → 图表。`url` 由后端直接给出，前端只负责展示。 */
defineProps<{ artifacts: Artifact[] }>()
</script>

<template>
  <div v-if="artifacts.length" class="artifacts">
    <figure v-for="artifact in artifacts" :key="artifact.id" class="artifact">
      <a v-if="artifact.kind === 'chart'" :href="artifact.url" target="_blank" rel="noopener noreferrer">
        <img :src="artifact.url" :alt="artifact.title || '图表'" class="artifact-image" />
      </a>
      <a v-else :href="artifact.url" class="artifact-link" target="_blank" rel="noopener noreferrer">
        {{ artifact.title || '下载结果' }}
      </a>
      <figcaption v-if="artifact.title">{{ artifact.title }}</figcaption>
    </figure>
  </div>
</template>

<style scoped>
.artifacts {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.artifact {
  margin: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-surface);
  padding: 10px;
  max-width: 100%;
  box-shadow: var(--shadow-sm);
}

.artifact-image {
  display: block;
  width: 760px;
  max-width: 100%;
  cursor: zoom-in;
  border-radius: var(--radius-sm);
  background: #fff;
}

.artifact-link {
  color: var(--accent-cool);
  font-size: var(--text-sm);
}

figcaption {
  margin-top: 6px;
  font-size: var(--text-xs);
  color: var(--text-muted);
}
</style>
