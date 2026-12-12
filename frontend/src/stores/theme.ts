import { defineStore } from 'pinia'

export type ThemeMode = 'light' | 'dark' | 'system'

const STORAGE_KEY = 'alist-strm-theme'

function systemPrefersDark(): boolean {
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
}

export const useThemeStore = defineStore('theme', {
  state: () => ({
    mode: ((localStorage.getItem(STORAGE_KEY) as ThemeMode) || 'system'),
    systemDark: systemPrefersDark(),
  }),
  getters: {
    isDark(state): boolean {
      return state.mode === 'dark' || (state.mode === 'system' && state.systemDark)
    },
  },
  actions: {
    apply() {
      const dark = this.isDark
      document.documentElement.classList.toggle('dark', dark)
      document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
      localStorage.setItem(STORAGE_KEY, this.mode)
    },
    setMode(mode: ThemeMode) {
      this.mode = mode
      this.apply()
    },
    toggle() {
      this.setMode(this.isDark ? 'light' : 'dark')
    },
    init() {
      this.apply()
      window.matchMedia?.('(prefers-color-scheme: dark)').addEventListener?.('change', (event) => {
        this.systemDark = event.matches
        if (this.mode === 'system') this.apply()
      })
    },
  },
})
