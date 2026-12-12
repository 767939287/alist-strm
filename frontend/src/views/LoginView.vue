<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Moon, Sunny } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { api, errorMessage } from '../api'
import { useThemeStore } from '../stores/theme'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const theme = useThemeStore()

const form = reactive({ username: '', password: '' })
const loading = ref(false)
const forgotOpen = ref(false)
const forgot = reactive({ username: '', password: '', confirm: '', token: '' })
const forgotLoading = ref(false)

onMounted(async () => {
  try {
    await auth.refreshStatus()
    if (!auth.initialized) router.replace('/setup')
  } catch {
    ElMessage.error('无法连接后端服务')
  }
})

async function submitForgot() {
  if (!forgot.username.trim()) return ElMessage.warning('请输入用户名')
  if (forgot.password.length < 6) return ElMessage.warning('新密码至少 6 位')
  if (forgot.password !== forgot.confirm) return ElMessage.warning('两次输入的密码不一致')
  if (!forgot.token.trim()) return ElMessage.warning('请填写初始化令牌（见启动日志）')
  forgotLoading.value = true
  try {
    await api.post('/auth/forgot-password', {
      username: forgot.username.trim(),
      new_password: forgot.password,
      setup_token: forgot.token.trim(),
    })
    ElMessage.success('密码已重置，请用新密码登录')
    form.username = forgot.username.trim()
    form.password = ''
    forgotOpen.value = false
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    forgotLoading.value = false
  }
}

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
          <div style="text-align: center; margin-top: 12px">
            <el-link type="primary" @click="forgotOpen = true">忘记密码？</el-link>
          </div>
        </el-form>
      </div>
    </div>

    <el-dialog v-model="forgotOpen" title="重置密码" width="420px">
      <el-form label-position="top">
        <el-form-item label="用户名">
          <el-input v-model="forgot.username" placeholder="要重置的账号" />
        </el-form-item>
        <el-form-item label="新密码">
          <el-input v-model="forgot.password" type="password" placeholder="至少 6 位" show-password />
        </el-form-item>
        <el-form-item label="确认新密码">
          <el-input v-model="forgot.confirm" type="password" show-password />
        </el-form-item>
        <el-form-item label="初始化令牌">
          <el-input v-model="forgot.token" placeholder="启动日志里的「首次初始化令牌」" show-password />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="forgotOpen = false">取消</el-button>
        <el-button type="primary" :loading="forgotLoading" @click="submitForgot">重置密码</el-button>
      </template>
    </el-dialog>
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
