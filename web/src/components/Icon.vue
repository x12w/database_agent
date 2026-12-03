<script setup lang="ts">
import { computed } from 'vue'

import { ICON_PATHS, type IconName } from './icons.ts'

/**
 * 内联 SVG 图标（24×24 网格、描边风格）。
 *
 * 不引图标字体或 CDN：机器可能离线。路径都是手写的简单几何，
 * 颜色跟随 `currentColor`，尺寸由 `size` 决定。路径表在 `icons.ts`
 * （是常量，不是外部输入，所以这里的 v-html 是安全的）。
 */
const props = withDefaults(
  defineProps<{
    name: IconName
    size?: number
    strokeWidth?: number
  }>(),
  { size: 16, strokeWidth: 1.8 },
)

const body = computed(() => ICON_PATHS[props.name] ?? '')
</script>

<template>
  <svg
    class="icon"
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    :stroke-width="strokeWidth"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
    v-html="body"
  />
</template>

<style scoped>
.icon {
  flex: none;
  display: inline-block;
  vertical-align: middle;
}
</style>
