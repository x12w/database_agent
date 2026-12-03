<script setup lang="ts">
import { nextTick, ref } from 'vue'
import type { Artifact } from '../core/run.ts'

/** `artifact.created` → 图表。`url` 由后端直接给出，前端只负责展示。 */
defineProps<{ artifacts: Artifact[] }>()
const preview = ref<Artifact | null>(null)
const dialog = ref<HTMLDialogElement | null>(null)

async function enlarge(artifact: Artifact) {
  preview.value = artifact
  await nextTick()
  dialog.value?.showModal()
}
</script>

<template>
  <div v-if="artifacts.length" class="artifacts">
    <figure v-for="artifact in artifacts" :key="artifact.id" class="artifact">
      <button v-if="artifact.kind === 'chart'" class="enlarge" type="button" aria-label="放大图表" @click="enlarge(artifact)">
        <img :src="artifact.url" :alt="artifact.title || '图表'" class="artifact-image" />
      </button>
      <a v-else :href="artifact.url" class="artifact-link" target="_blank" rel="noopener noreferrer">
        {{ artifact.title || '下载结果' }}
      </a>
      <figcaption v-if="artifact.title">{{ artifact.title }}</figcaption>
    </figure>
    <dialog ref="dialog" aria-label="图表预览" @close="preview = null" @click.self="dialog?.close()">
      <template v-if="preview">
        <header><strong>{{ preview.title || '图表预览' }}</strong>
          <button type="button" class="btn" autofocus @click="dialog?.close()">关闭</button>
        </header>
        <img :src="preview.url" :alt="preview.title || '图表'" @click="dialog?.close()" />
      </template>
    </dialog>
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

.enlarge { display: block; max-width: 100%; padding: 0; border: 0; background: transparent; }
dialog { max-width: 96vw; max-height: 96vh; margin: auto; padding: 16px; border: 1px solid var(--border); border-radius: 12px; color: inherit; background: var(--bg-surface); }
dialog::backdrop { background: rgb(5 12 21 / 78%); }
dialog header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
dialog img { display: block; max-width: 90vw; max-height: 78vh; cursor: zoom-out; }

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
