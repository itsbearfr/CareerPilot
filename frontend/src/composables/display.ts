import { ref, watch } from 'vue'
import type { Theme } from '@/types/demo'
export const themes: Theme[] = ['dark', 'light', 'system']
function read(key: string) {
  try {
    return localStorage.getItem('aurora:' + key)
  } catch {
    return null
  }
}
function persist(key: string, value: string) {
  try {
    localStorage.setItem('aurora:' + key, value)
  } catch {
    /* Display preferences remain in memory. */
  }
}
const choice = read('theme') as Theme
const theme = ref<Theme>(themes.includes(choice) ? choice : 'dark')
const collapsed = ref(read('collapsed') === 'true')
watch(
  theme,
  (value) => {
    document.documentElement.dataset.theme = value
    persist('theme', value)
  },
  { immediate: true, flush: 'sync' },
)
watch(collapsed, (value) => persist('collapsed', String(value)))
export function useDisplay() {
  return { theme, collapsed }
}
