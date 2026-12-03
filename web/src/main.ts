import { createApp } from 'vue'

import App from './App.vue'
import { applyStoredTheme } from './composables/useTheme.ts'
import './styles/theme.css'

applyStoredTheme()
createApp(App).mount('#app')
