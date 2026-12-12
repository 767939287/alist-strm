<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Moon, Sunny } from '@element-plus/icons-vue'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'
import { errorMessage } from '../api'

const router = useRouter()
const auth = useAuthStore()
const theme = useThemeStore()

const form = reactive({ username: '', password: '', confirm: '', token: '' })
const loading = ref(false)

async function submit() {
  if (!form.username.trim()) {
    ElMessage.warning('请输入用户名')
    return
  }
  if (form.password.length < 6) {
    ElMessage.warning('密码至少 6 位')
    return
  }
  if (form.password !== form.confirm) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }
  if (!form.token.trim()) {
    ElMessage.warning('请填写初始化令牌（见启动日志）')
    return
  }
  loading.value = true
  try {
    await auth.setup(form.username.trim(), form.password, form.token.trim())
    ElMessage.success('初始化完成')
    router.push('/tasks')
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
        <h1>初始化管理员</h1>
        <p>首次使用，请创建管理员账号</p>
      </div>
      <div class="login-body">
        <el-form @submit.prevent="submit">
          <el-form-item>
            <el-input v-model="form.username" placeholder="用户名" size="large" autofocus />
          </el-form-item>
          <el-form-item>
            <el-input v-model="form.password" type="password" placeholder="密码（至少 6 位）" size="large" show-password />
          </el-form-item>
          <el-form-item>
            <el-input
              v-model="form.confirm"
              type="password"
              placeholder="确认密码"
              size="large"
              show-password
              @keyup.enter="submit"
            />
          </el-form-item>
          <el-form-item>
            <el-input v-model="form.token" placeholder="初始化令牌（见启动日志）" size="large" show-password />
            <div class="login-hint">首次启动时日志会打印「首次初始化令牌」，也可通过环境变量 AS_SETUP_TOKEN 指定。</div>
          </el-form-item>
          <el-button type="primary" size="large" :loading="loading" @click="submit">创建并登录</el-button>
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

.login-hint {
  margin-top: 6px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}
</style>
