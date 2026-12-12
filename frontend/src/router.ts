import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'
import { useAuthStore } from './stores/auth'
import AppLayout from './layouts/AppLayout.vue'
import LoginView from './views/LoginView.vue'
import SetupView from './views/SetupView.vue'
import TasksView from './views/TasksView.vue'
import StoragesView from './views/StoragesView.vue'
import BrowserView from './views/BrowserView.vue'
import PluginsView from './views/PluginsView.vue'
import SystemLogsView from './views/SystemLogsView.vue'
import SettingsView from './views/SettingsView.vue'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: LoginView, meta: { public: true } },
  { path: '/setup', name: 'setup', component: SetupView, meta: { public: true } },
  {
    path: '/',
    component: AppLayout,
    redirect: '/tasks',
    children: [
      { path: 'tasks', name: 'tasks', component: TasksView },
      { path: 'storages', name: 'storages', component: StoragesView },
      { path: 'browser', name: 'browser', component: BrowserView },
      { path: 'logs', name: 'logs', component: SystemLogsView },
      { path: 'plugins', name: 'plugins', component: PluginsView },
      { path: 'settings', name: 'settings', component: SettingsView },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/tasks' },
]

export const router = createRouter({
  history: createWebHashHistory(),
  routes,
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.loaded) {
    try {
      await auth.refreshStatus()
    } catch {
      /* backend unavailable: fall through to login */
    }
  }

  if (to.meta.public) {
    if (auth.authenticated && (to.name === 'login' || to.name === 'setup')) {
      return '/tasks'
    }
    return true
  }
  if (!auth.initialized) return '/setup'
  if (!auth.authenticated) return { path: '/login', query: { redirect: to.fullPath } }
  return true
})
