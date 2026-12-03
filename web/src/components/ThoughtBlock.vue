<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

/**
 * 过程文本（`thought.delta`）的流式区块。
 *
 * - 流式中：暗淡斜体，只显示尾部（长文时不滚动页面，视觉上一直在"走"）；
 * - 结束后：折叠成一行预览，由父级步骤行控制展开。
 *
 * 文本一律走插值（`{{ }}`）—— 旧实现用 `innerHTML += text` 注入未转义的
 * 模型输出（app/static/app.js:684），这里从根上不会重现。
 */
const props = withDefaults(
  defineProps<{
    text: string
    streaming?: boolean
    collapsed?: boolean
    tailChars?: number
  }>(),
  { streaming: false, collapsed: false, tailChars: 320 },
)

const STREAMING_MAX_LINES = 4

const preview = computed(() => {
  const oneLine = props.text.replace(/\s+/g, ' ').trim()
  return oneLine.length > 80 ? `${oneLine.slice(0, 80)}…` : oneLine
})

/** 流式时只保留尾部若干字符，避免长文把视口顶跑。 */
const streamingTail = computed(() => {
  const text = props.text
  if (text.length <= props.tailChars) return text
  return `…${text.slice(-props.tailChars)}`
})

const streamingStyle = computed(() => ({ '--stream-max-lines': String(STREAMING_MAX_LINES) }))

/**
 * 顶部渐隐只在内容真的溢出时才加 —— 否则只有一两行时整段都落在渐隐区里，
 * 看起来像被划掉了。
 */
const streamEl = ref<HTMLElement | null>(null)
const innerEl = ref<HTMLElement | null>(null)
const overflowing = ref(false)

function measure(): void {
  const box = streamEl.value
  const inner = innerEl.value
  overflowing.value = !!box && !!inner && inner.offsetHeight > box.clientHeight + 1
}

let observer: ResizeObserver | null = null
onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(measure)
    if (streamEl.value) observer.observe(streamEl.value)
  }
})
onBeforeUnmount(() => observer?.disconnect())
watch(
  () => [props.text, props.streaming],
  () => nextTick(measure),
)
</script>

<template>
  <div v-if="text" class="thought" :class="{ streaming }">
    <div class="thought-head">
      <span class="thought-mark">思考过程</span>
      <span v-if="streaming" class="thought-live">实时</span>
    </div>
    <div
      v-if="streaming"
      ref="streamEl"
      class="thought-stream"
      :class="{ overflowing }"
      :style="streamingStyle"
    >
      <p ref="innerEl" class="stream-inner"><span class="thought-text">{{ streamingTail }}</span><span class="caret" aria-hidden="true" /></p>
    </div>
    <div v-else-if="collapsed" class="thought-preview">
      <span class="thought-text">{{ preview }}</span>
    </div>
    <pre v-else class="thought-full">{{ text }}</pre>
  </div>
</template>

<style scoped>
.thought {
  font-size: var(--text-sm);
  color: var(--text-muted);
  line-height: 1.7;
  border-left: 2px solid color-mix(in srgb, var(--accent-violet) 45%, transparent);
  background: color-mix(in srgb, var(--accent-violet) 5%, transparent);
  border-radius: 0 var(--radius-sm) var(--radius-sm) 0;
  padding: 6px 12px 8px;
}

.thought-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 2px;
}

.thought-mark {
  font-size: 11px;
  letter-spacing: 0.06em;
  color: var(--accent-violet);
}

.thought-live {
  font-size: 10px;
  color: var(--accent-cool);
  border: 1px solid var(--line-cool);
  border-radius: 999px;
  padding: 0 5px;
  line-height: 1.5;
}

.thought-stream {
  max-height: calc(var(--stream-max-lines) * 1.7em);
  overflow: hidden;
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
}

.thought-stream.overflowing {
  mask-image: linear-gradient(to bottom, transparent, #000 1.4em);
  -webkit-mask-image: linear-gradient(to bottom, transparent, #000 1.4em);
}

.stream-inner {
  flex: none;
}

.thought-full {
  font-family: inherit;
  white-space: pre-wrap;
  word-break: break-word;
  max-height: 22em;
  overflow: auto;
}

.thought-preview {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.caret {
  display: inline-block;
  width: 6px;
  height: 1em;
  margin-left: 3px;
  vertical-align: text-bottom;
  background: var(--accent-violet);
  opacity: 0.7;
  border-radius: 1px;
  animation: blink 1.1s steps(2, start) infinite;
}
</style>
