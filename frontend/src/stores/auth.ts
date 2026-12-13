import { defineStore } from 'pinia'
import { api } from '../api'

interface AuthState {
  initialized: boolean
  authenticated: boolean
  username: string
  loaded: boolean
  version: string
}

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    initialized: false,
    authenticated: false,
    username: '',
    loaded: false,
    version: '0.3.0',
  }),
  actions: {
    async refreshStatus() {
      const { data } = await api.get('/auth/status')
      this.initialized = data.initialized
      this.authenticated = data.authenticated
      this.username = data.username || ''
      this.loaded = true
    },
    async fetchVersion() {
      try {
        const { data } = await api.get('/version')
        this.version = data.version
      } catch {
        /* version endpoint is optional for the shell */
      }
    },
    async login(username: string, password: string) {
      const { data } = await api.post('/auth/login', { username, password })
      this.authenticated = true
      this.username = data.username
      this.loaded = true
    },
    async setup(username: string, password: string, setupToken: string) {
      const { data } = await api.post('/auth/setup', {
        username,
        password,
        setup_token: setupToken,
      })
      this.authenticated = true
      this.initialized = true
      this.username = data.username
      this.loaded = true
    },
    async logout() {
      await api.post('/auth/logout')
      this.authenticated = false
      this.username = ''
    },
  },
})
