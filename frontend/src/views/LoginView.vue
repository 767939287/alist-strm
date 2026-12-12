<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Moon, Sunny } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { errorMessage } from '../api'
import { useThemeStore } from '../stores/theme'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const theme = useThemeStore()

const form = reactive({ username: '', password: '' })
const loading = ref(false)

onMounted(async () => {
  try {
    await auth.refreshStatus()
    if (!auth.initialized) router.replace('/setup')
  } catch {
    ElMessage.error('无法连接后端服务')
  }
})

async function submit() {
  if (!form.username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    await auth.login(form.username.trim(), form.password)
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/tasks'
    router.push(redirect)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-shell">
    <el-button class="theme-fab" circle text title="切换主题" @click="theme.toggle()">
      <el-icon>
        <Moon v-if="!theme.isDark" />
        <Sunny v-else />
      </el-icon>
    </el-button>

    <div class="login-card">
      <div class="login-header">
        <img src="/favicon.svg" alt="alist-strm" />
        <h1>alist-strm</h1>
        <p>STRM 生成与管理工具</p>
      </div>
      <div class="login-body">
        <el-form @submit.prevent="submit">
          <el-form-item>
            <el-input v-model="form.username" placeholder="用户名" size="large" autofocus />
          </el-form-item>
          <el-form-item>
            <el-input
              v-model="form.password"
              type="password"
              placeholder="密码"
              size="large"
              show-password
              @keyup.enter="submit"
            />
          </el-form-item>
          <el-button type="primary" size="large" :loading="loading" @click="submit">登录</el-button>
        </el-form>
      </div>
    </div>
  </div>
</template>

<style scoped>
.theme-fab {
  position: fixed;
  top: 16px;
  right: 16px;
  font-size: 18px;
  color: var(--text-secondary);
}
</style>
