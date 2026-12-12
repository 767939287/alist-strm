<script setup lang="ts">
import { onMounted } from 'vue'
import { useRouter } from 'vue-router'
import {
  Coin,
  Document,
  FolderOpened,
  List,
  MagicStick,
  Moon,
  Setting,
  Sunny,
  SwitchButton,
} from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'

const router = useRouter()
const auth = useAuthStore()
const theme = useThemeStore()

const nav = [
  { to: '/tasks', label: '任务管理', icon: List },
  { to: '/storages', label: '存储管理', icon: Coin },
  { to: '/browser', label: '存储浏览', icon: FolderOpened },
  { to: '/logs', label: '系统日志', icon: Document },
  { to: '/settings', label: '系统设置', icon: Setting },
]

onMounted(() => {
  auth.fetchVersion()
})

async function logout() {
  await auth.logout()
  router.push('/login')
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <img src="/favicon.svg" alt="alist-strm" />
        <span>alist-strm</span>
      </div>

      <nav class="nav">
        <router-link
          v-for="item in nav"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          active-class="active"
        >
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </router-link>
      </nav>

      <div class="sidebar-bottom">
        <div class="license">开源版</div>
        <a class="brand-link" href="https://github.com/767939287/alist-strm" target="_blank" rel="noreferrer">
          alist-strm
        </a>
        <div class="version">v{{ auth.version }}</div>

        <el-button class="theme-toggle" text @click="theme.toggle()">
          <el-icon style="margin-right: 6px">
            <Moon v-if="!theme.isDark" />
            <Sunny v-else />
          </el-icon>
          {{ theme.isDark ? '切换亮色' : '切换暗色' }}
        </el-button>

        <el-button class="logout" plain @click="logout">
          <el-icon style="margin-right: 6px"><SwitchButton /></el-icon>
          退出
        </el-button>
      </div>
    </aside>

    <main class="main">
      <div class="page-container">
        <router-view />
      </div>
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  min-height: 100vh;
}

.sidebar {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  width: 280px;
  height: 100vh;
  flex: 0 0 280px;
  background: var(--surface);
  border-right: 1px solid var(--border);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 22px 20px;
  font-size: 18px;
  font-weight: 600;
}

.brand img {
  width: 26px;
  height: 26px;
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  border-radius: 6px;
  color: var(--nav-text);
  font-size: 16px;
}

.nav-item .el-icon {
  font-size: 17px;
}

.nav-item:hover {
  background: var(--nav-hover-bg);
}

.nav-item.active {
  background: var(--nav-active-bg);
  color: var(--nav-active-text);
  font-weight: 500;
}

.sidebar-bottom {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  margin-top: auto;
  padding: 18px;
}

.license {
  width: 100%;
  padding: 8px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--license-bg);
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.brand-link {
  color: var(--text-secondary);
  font-size: 13px;
}

.version {
  color: var(--muted);
  font-size: 12px;
}

.theme-toggle {
  width: 100%;
  color: var(--text-secondary);
}

.logout {
  width: 100%;
  color: var(--danger);
  border-color: var(--danger-border);
}
.main {
  flex: 1;
  min-width: 0;
}
</style>
