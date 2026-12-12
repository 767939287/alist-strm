<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Promotion } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()
const activeTab = ref('strm')
const loading = ref(false)
const saving = ref(false)
const webhookPath = ref('')
const webhookUrl = computed(() =>
  webhookPath.value ? `${window.location.origin}${webhookPath.value}` : '',
)

const form = reactive({
  media_extensions: '',
  size_threshold_mb: 2,
  copy_extensions: '',
  max_copy_mb: 0,
  base_url: '',
  url_encode: true,
  sign_enabled: true,
  strm_root: '/strm',
  refresh_before_scan_default: false,
})

const previewBase = computed(() => {
  const base = form.base_url.trim() || window.location.origin
  return `${base}/s/myquark/path/movie/%E6%88%98%E7%8B%BC2.mp4?sign=...`
})

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/settings')
    for (const key of Object.keys(form) as (keyof typeof form)[]) {
      if (data[key] !== undefined) (form as any)[key] = data[key]
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

async function loadWebhook() {
  try {
    const { data } = await api.get('/webhook/info')
    webhookPath.value = data.path
  } catch {
    /* not logged in yet or endpoint unavailable */
  }
}

async function copyWebhook() {
  if (!webhookUrl.value) return
  try {
    await navigator.clipboard.writeText(webhookUrl.value)
    ElMessage.success('Webhook 地址已复制')
  } catch {
    ElMessage.error('复制失败，请手动选择')
  }
}

async function resetWebhook() {
  try {
    await ElMessageBox.confirm(
      '重置后所有已配置的 Webhook 都会失效，需要重新填写。确认重置？',
      '重置 Webhook',
      { type: 'warning', confirmButtonText: '重置', cancelButtonText: '取消' },
    )
    const { data } = await api.post('/webhook/reset')
    webhookPath.value = data.path
    ElMessage.success('Webhook token 已重置')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function save() {
  if (form.size_threshold_mb < 0) return ElMessage.warning('大小阈值必须是非负整数')
  saving.value = true
  try {
    await api.put('/settings', {
      media_extensions: form.media_extensions,
      size_threshold_mb: Number(form.size_threshold_mb),
      copy_extensions: form.copy_extensions,
      max_copy_mb: Number(form.max_copy_mb),
      base_url: form.base_url.trim(),
      url_encode: form.url_encode,
      sign_enabled: form.sign_enabled,
      strm_root: form.strm_root,
      refresh_before_scan_default: form.refresh_before_scan_default,
    })
    ElMessage.success('设置已保存')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  load()
  loadWebhook()
})
</script>

<template>
  <section class="surface-card" v-loading="loading">
    <div class="page-head">
      <h2 class="page-title">系统设置</h2>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="STRM 设置" name="strm">
        <div class="section-title">扫描设置</div>

        <el-form label-position="top" class="settings-form">
          <el-form-item label="媒体文件后缀">
            <el-input v-model="form.media_extensions" placeholder="mp4,mkv,avi,mov" />
            <div class="hint">多个后缀用逗号分隔，这些文件将生成 STRM</div>
          </el-form-item>

          <el-form-item label="媒体文件大小阈值">
            <div class="inline-row">
              <span class="inline-label">≥</span>
              <el-input-number v-model="form.size_threshold_mb" :min="0" :max="102400" controls-position="right" />
              <span class="inline-label">MB</span>
            </div>
            <div class="hint">大于此大小的媒体文件才会生成 STRM</div>
          </el-form-item>

          <el-form-item label="复制到本地的文件后缀">
            <el-input v-model="form.copy_extensions" placeholder="nfo,jpg,png,ass,srt" />
            <div class="hint">多个后缀用逗号分隔，这些文件将直接复制（下载）到生成目录</div>
          </el-form-item>

          <el-form-item label="复制文件大小上限">
            <div class="inline-row">
              <el-input-number v-model="form.max_copy_mb" :min="0" :max="102400" controls-position="right" />
              <span class="inline-label">MB（0 = 不限）</span>
            </div>
            <div class="hint">防止误把超大文件当元数据复制；仅影响 nfo/图片/字幕等副本</div>
          </el-form-item>
        </el-form>

        <div class="section-title">生成设置</div>

        <el-form label-position="top" class="settings-form">
          <el-form-item label="生成根目录">
            <el-input v-model="form.strm_root" disabled />
            <div class="hint">STRM 将生成至 {{ form.strm_root }}/任务名 目录</div>
          </el-form-item>

          <el-form-item label="基础地址">
            <el-input v-model="form.base_url" placeholder="http://192.168.1.10:5000" />
            <div class="hint">写入 STRM 文件的地址，用以访问直链解析服务，需被 Emby 访问到</div>
          </el-form-item>

          <el-form-item>
            <div class="switch-row">
              <el-switch v-model="form.url_encode" />
              <div>
                <div>对 STRM 进行 URL 编码</div>
                <div class="hint">增强非英文路径的兼容性，看到 %E5%A6%99 并非乱码</div>
              </div>
            </div>
          </el-form-item>

          <el-form-item>
            <div class="switch-row">
              <el-switch v-model="form.sign_enabled" />
              <div>
                <div>启用签名</div>
                <div class="hint">对解析服务的直链签名，防止路径被猜解</div>
              </div>
            </div>
          </el-form-item>

          <el-form-item>
            <div class="switch-row">
              <el-switch v-model="form.refresh_before_scan_default" />
              <div>
                <div>默认生成前刷新目录</div>
                <div class="hint">新任务默认值；仍可在单个任务里覆盖</div>
              </div>
            </div>
          </el-form-item>

          <el-form-item label="生成预览">
            <div class="preview-box">{{ previewBase }}</div>
          </el-form-item>
        </el-form>

        <div class="footer-actions">
          <el-button type="primary" :loading="saving" @click="save">保存设置</el-button>
        </div>
      </el-tab-pane>

      <el-tab-pane label="Webhook" name="webhook">
        <div class="info-banner">
          把下面的地址填给 QAS / CloudSaver / Emby 通知；地址内含 token，请勿泄露。
        </div>

        <el-form label-position="top" class="settings-form">
          <el-form-item label="Webhook 地址">
            <el-input :model-value="webhookUrl" readonly placeholder="登录后显示">
              <template #append>
                <el-button @click="copyWebhook">复制</el-button>
              </template>
            </el-input>
          </el-form-item>
        </el-form>

        <div class="footer-actions">
          <el-button type="warning" plain @click="resetWebhook">重置 token</el-button>
        </div>

        <div class="hint" style="margin-top: 16px; line-height: 1.9">
          触发任务：<code>{"task": "tv"}</code> 或 QAS/CloudSaver 的 <code>{"strmtask": "tv,movie"}</code>。<br />
          Emby 删除同步：通知事件勾选「媒体库 - 媒体删除」；本应用只删除自己输出目录内的 .strm，
          不会删除网盘远端文件。
        </div>
      </el-tab-pane>

      <el-tab-pane label="关于" name="about">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="应用">alist-strm</el-descriptions-item>
          <el-descriptions-item label="版本">v{{ auth.version }}</el-descriptions-item>
          <el-descriptions-item label="许可证">AGPL-3.0</el-descriptions-item>
          <el-descriptions-item label="仓库">
            <a href="https://github.com/767939287/alist-strm" target="_blank" rel="noreferrer">
              github.com/767939287/alist-strm
            </a>
          </el-descriptions-item>
        </el-descriptions>
        <div class="footer-actions">
          <el-button plain>
            <el-icon style="margin-right: 6px"><Promotion /></el-icon>
            检查更新（M5 提供）
          </el-button>
        </div>
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.section-title {
  margin: 8px 0 16px;
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 600;
}

.settings-form {
  max-width: 720px;
}

.inline-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.inline-label {
  color: var(--muted);
}

.switch-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  line-height: 1.6;
}

.switch-row .el-switch {
  margin-top: 2px;
}

.preview-box {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--preview-bg);
  color: var(--preview-text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  word-break: break-all;
}

.footer-actions {
  margin-top: 8px;
}
</style>
