import { ref, type Ref } from 'vue'

/**
 * 深色 / 浅色主题。
 *
 * 默认深色（旧实现刻意选择的终端质感）；用户切换后记在 localStorage。
 * `applyStoredTheme()` 在挂载前调用，避免首屏先闪一下默认主题。
 */
export type Theme = 'dark' | 'light'

const KEY = 'dbchat.theme.v1'

function readStored(): Theme {
  try {
    return localStorage.getItem(KEY) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

const theme: Ref<Theme> = ref('dark')

function apply(value: Theme): void {
  theme.value = value
  if (typeof document !== 'undefined') document.documentElement.dataset.theme = value
}

export function applyStoredTheme(): void {
  apply(readStored())
}

export function useTheme(): { theme: Ref<Theme>; toggle: () => void } {
  function toggle(): void {
    const next: Theme = theme.value === 'dark' ? 'light' : 'dark'
    apply(next)
    try {
      localStorage.setItem(KEY, next)
    } catch {
      /* 隐私模式写不进去也不影响本次切换 */
    }
  }
  return { theme, toggle }
}
