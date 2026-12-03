/**
 * 图标路径表（24×24 网格、描边风格），由 `Icon.vue` 渲染。
 *
 * 手写的简单几何，不依赖图标字体或 CDN。
 */

import type { Step } from '../core/run.ts'
import type { ActivityKind, Phase, Stage } from '../types/events.ts'

export const ICON_PATHS = {
  database:
    '<ellipse cx="12" cy="6" rx="7.5" ry="3"/><path d="M4.5 6v6c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3V6"/><path d="M4.5 12v6c0 1.66 3.36 3 7.5 3s7.5-1.34 7.5-3v-6"/>',
  table: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M3.5 9.5h17M9.5 9.5v10"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
  book: '<path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15H7.5A2.5 2.5 0 0 0 5 20.5z"/><path d="M5 20.5A2.5 2.5 0 0 0 7.5 23H19v-5"/>',
  calc: '<rect x="5" y="3" width="14" height="18" rx="2.5"/><path d="M8.5 7.5h7M8.5 12h1M12 12h0M14.5 12h1M8.5 16h1M12 16h0M14.5 16h1"/>',
  chart: '<path d="M4 20h16"/><path d="M7 16.5v-5M12 16.5V7M17 16.5v-8"/>',
  ask: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 1 1 3.4 2.4c-.6.3-1 .8-1 1.5v.6"/><path d="M12 17v.2"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
  route:
    '<circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M8.2 18H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.8"/>',
  code: '<path d="M8.5 8l-4 4 4 4M15.5 8l4 4-4 4M13.5 5l-3 14"/>',
  clipboard:
    '<rect x="5.5" y="4.5" width="13" height="16.5" rx="2"/><path d="M9 4.5V3h6v1.5"/><path d="M9 13l2.2 2.2L15.5 11"/>',
  signpost: '<path d="M12 3v18"/><path d="M5 5.5h10l2.5 2.5-2.5 2.5H5z"/><path d="M19 12.5H9L6.5 15 9 17.5h10z"/>',
  layers: '<path d="M12 3.5l8.5 4.5-8.5 4.5L3.5 8z"/><path d="M3.5 12.5l8.5 4.5 8.5-4.5"/>',
  radar: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12l6.3-6.3"/>',
  retry: '<path d="M19.5 11.5a7.5 7.5 0 1 1-2.2-5.3"/><path d="M19.5 4.5v4.5H15"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  x: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  alert: '<path d="M12 4l9 15.5H3z"/><path d="M12 10v4M12 16.8v.2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3 2"/>',
  'chevron-right': '<path d="M9.5 6l6 6-6 6"/>',
  'chevron-down': '<path d="M6 9.5l6 6 6-6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  trash: '<path d="M4.5 7h15M10 11v6M14 11v6"/><path d="M6.5 7l1 13h9l1-13M9.5 7V4h5v3"/>',
  sliders:
    '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="17" cy="18" r="2"/>',
  filter: '<path d="M4 5h16l-6 7.5V19l-4 1.5v-8z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
  moon: '<path d="M19.5 14.5A7.5 7.5 0 1 1 9.5 4.5a6 6 0 0 0 10 10z"/>',
  send: '<path d="M12 19V5.5M6.5 11L12 5.5 17.5 11"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" stroke="none"/>',
  copy: '<rect x="8.5" y="8.5" width="11.5" height="11.5" rx="2"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5"/>',
  panel: '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/>',
  message:
    '<path d="M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v9.5a1.5 1.5 0 0 1-1.5 1.5h-7.5L7 20.5V17H5a1.5 1.5 0 0 1-1.5-1.5V6A1.5 1.5 0 0 1 5 4.5z"/>',
  sparkle: '<path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9L12 17.5l-1.9-5.1L5 10.5l5.1-1.9z"/><path d="M18.5 16v4M16.5 18h4"/>',
  bolt: '<path d="M13 3L5.5 13H11l-1 8 7.5-10H12z"/>',
  'arrow-down': '<path d="M12 5v13.5M6.5 13L12 18.5 17.5 13"/>',
  refresh: '<path d="M4.5 12a7.5 7.5 0 0 1 12.9-5.2L19.5 9"/><path d="M19.5 4v5h-5"/><path d="M19.5 12a7.5 7.5 0 0 1-12.9 5.2L4.5 15"/><path d="M4.5 20v-5h5"/>',
  user: '<circle cx="12" cy="8.5" r="3.8"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
  'book-open':
    '<path d="M3 5.5h6a3 3 0 0 1 3 3V20a2.5 2.5 0 0 0-2.5-2.5H3z"/><path d="M21 5.5h-6a3 3 0 0 0-3 3V20a2.5 2.5 0 0 1 2.5-2.5H21z"/>',
  wait: '<circle cx="12" cy="12" r="9"/><path d="M8.5 12h.01M12 12h.01M15.5 12h.01"/>',
  dash: '<path d="M7 12h10"/>',
} as const

export type IconName = keyof typeof ICON_PATHS

// ---------------------------------------------------------------------------
// 步骤 → 图标 / 色调（视图约定，归约层不关心）
// ---------------------------------------------------------------------------


export const STAGE_ICONS: Record<Stage, IconName> = {
  understanding: 'compass',
  querying: 'database',
  computing: 'calc',
  visualizing: 'chart',
  answering: 'message',
}

const PHASE_ICONS: Record<Phase, IconName> = {
  load_schema: 'layers',
  explore: 'radar',
  classify: 'sparkle',
  plan: 'route',
  query: 'code',
  evaluate: 'clipboard',
  decide: 'signpost',
}

const ACTIVITY_ICONS: Record<ActivityKind, IconName> = {
  query: 'database',
  schema: 'table',
  search: 'search',
  docs: 'book',
  compute: 'calc',
  chart: 'chart',
  admin_ask: 'ask',
}

/** 动作的色调：一眼区分"查库"、"看结构"、"查资料"、"算/画"。 */
export type Tone = 'blue' | 'violet' | 'warm' | 'cool' | 'muted'

const ACTIVITY_TONES: Record<ActivityKind, Tone> = {
  query: 'blue',
  schema: 'violet',
  search: 'warm',
  docs: 'warm',
  compute: 'cool',
  chart: 'cool',
  admin_ask: 'warm',
}

export function stepIcon(step: Step): IconName {
  switch (step.kind) {
    case 'stage':
      return step.stage ? STAGE_ICONS[step.stage] : 'dash'
    case 'phase':
      return step.phase ? PHASE_ICONS[step.phase] : 'dash'
    case 'activity':
      return step.activityKind ? ACTIVITY_ICONS[step.activityKind] : 'dash'
    case 'retry':
      return 'retry'
    case 'question':
      return 'ask'
  }
}

export function stepTone(step: Step): Tone {
  if (step.kind === 'activity' && step.activityKind) return ACTIVITY_TONES[step.activityKind]
  return 'muted'
}
