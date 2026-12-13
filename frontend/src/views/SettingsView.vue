<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Promotion } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'
import { useAuthStore } from '../stores/auth'
import { useThemeStore } from '../stores/theme'

const auth = useAuthStore()
const theme = useThemeStore()
const activeTab = ref('strm')
const loading = ref(false)
const saving = ref(false)
const webhookPath = ref('')
const webhookEvents = ref<Array<{ id: number; created_at: string; payload: string; result: string }>>([])
const systemInfo = ref<Record<string, any>>({})
const backupText = ref('')
const backupReplace = ref(false)
const importing = ref(false)
const rotating = ref(false)
const pwdForm = reactive({ current: '', next: '', confirm: '' })
const pwdSaving = ref(false)
const checkingUpdate = ref(false)
const webhookUrl = computed(() =>
  webhookPath.value ? `${window.location.origin}${webhookPath.value}` : '',
)

const form = reactive({
  media_extensions: '',
  size_threshold_mb: 2,
  copy_extensions: '',
  max_copy_mb: 0,
  preserve_mtime: true,
  base_url: '',
  url_encode: true,
  sign_enabled: true,
  strm_root: '/strm',
  refresh_before_scan_default: false,
  task_log_max_lines: 1000,
  log_retention_days: 7,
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

async function loadWebhookEvents() {
  try {
    const { data } = await api.get('/webhook/events')
    webhookEvents.value = data
  } catch {
    /* ignore */
  }
}

async function loadSystemInfo() {
  try {
    const { data } = await api.get('/system/info')
    systemInfo.value = data
  } catch {
    /* ignore */
  }
}

function exportConfig() {
  window.open('/api/config/export', '_blank')
}

async function reloadConfig() {
  try {
    const { data } = await api.post('/config/reload')
    ElMessage.success(`已重新加载：存储 ${data.storages}，任务 ${data.tasks}，插件 ${data.plugins}`)
    await Promise.all([load(), loadWebhook(), loadWebhookEvents()])
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function importConfig() {
  if (!backupText.value.trim()) {
    ElMessage.warning('请先粘贴 YAML 内容')
    return
  }
  importing.value = true
  try {
    const { data } = await api.post('/config/import', {
      yaml: backupText.value,
      replace: backupReplace.value,
    })
    ElMessage.success(`导入完成：存储 ${data.storages}，任务 ${data.tasks}，插件 ${data.plugins}`)
    await Promise.all([load(), loadWebhook()])
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    importing.value = false
  }
}

async function rotateSign() {
  try {
    await ElMessageBox.confirm(
      '更换签名密钥后，已生成的云盘类 STRM 需要重新生成才能播放。确认轮换？',
      '轮换签名密钥',
      { type: 'warning', confirmButtonText: '轮换', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  rotating.value = true
  try {
    await api.post('/settings/sign-secret/rotate')
    ElMessage.success('签名密钥已轮换，请重新生成 STRM')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    rotating.value = false
  }
}

async function checkUpdate() {
  checkingUpdate.value = true
  try {
    const { data } = await api.get('/system/update-check')
    if (data.error) {
      ElMessage.error(data.error)
    } else if (!data.configured) {
      ElMessage.info(data.message || '未配置更新源')
    } else if (data.has_update) {
      await ElMessageBox.alert(
        `当前 ${data.current}，最新 ${data.latest}\n${data.changelog || ''}`,
        '发现新版本',
        { confirmButtonText: '知道了' },
      )
    } else {
      ElMessage.success(`已是最新版本（${data.current}）`)
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    checkingUpdate.value = false
  }
}

async function changePassword() {
  if (pwdForm.next.length < 6) return ElMessage.warning('新密码至少 6 位')
  if (pwdForm.next !== pwdForm.confirm) return ElMessage.warning('两次输入的新密码不一致')
  pwdSaving.value = true
  try {
    await api.post('/auth/change-password', {
      current_password: pwdForm.current,
      new_password: pwdForm.next,
    })
    ElMessage.success('密码已修改')
    pwdForm.current = ''
    pwdForm.next = ''
    pwdForm.confirm = ''
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    pwdSaving.value = false
  }
}

function setTheme(mode: string) {
  theme.setMode(mode as 'light' | 'dark' | 'system')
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
    await loadWebhookEvents()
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
      preserve_mtime: form.preserve_mtime,
      base_url: form.base_url.trim(),
      url_encode: form.url_encode,
      sign_enabled: form.sign_enabled,
      refresh_before_scan_default: form.refresh_before_scan_default,
      task_log_max_lines: Number(form.task_log_max_lines),
      log_retention_days: Number(form.log_retention_days),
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
  loadWebhookEvents()
  loadSystemInfo()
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

          <el-form-item>
            <div class="switch-row">
              <el-switch v-model="form.preserve_mtime" />
              <div>
                <div>保留远端修改时间</div>
                <div class="hint">生成的 .strm 与复制文件使用 OpenList/WebDAV 返回的 modified 作为本地 mtime，便于媒体库显示网盘时间</div>
              </div>
            </div>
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

        <el-table :data="webhookEvents" max-height="260" style="width: 100%; margin-top: 16px">
          <el-table-column prop="id" label="#" width="56" />
          <el-table-column prop="created_at" label="时间" width="170" />
          <el-table-column label="请求" min-width="260" show-overflow-tooltip>
            <template #default="{ row }">{{ row.payload }}</template>
          </el-table-column>
          <el-table-column label="结果" min-width="220" show-overflow-tooltip>
            <template #default="{ row }">{{ row.result }}</template>
          </el-table-column>
          <template #empty>
            <div class="empty">还没有 Webhook 记录</div>
          </template>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="日志" name="logs">
        <div class="section-title">日志清理</div>
        <el-form label-position="top" class="settings-form">
          <el-form-item label="任务日志最大行数">
            <el-input-number v-model="form.task_log_max_lines" :min="0" :max="100000" controls-position="right" />
            <div class="hint">每次任务结束只保留最后 N 行；0 = 不限制。默认 1000 行。</div>
          </el-form-item>
          <el-form-item label="日志保留天数">
            <el-input-number v-model="form.log_retention_days" :min="0" :max="3650" controls-position="right" />
            <div class="hint">启动时删除超过 N 天的任务日志和 app.log 轮转备份；0 = 不按天清理。默认 7 天。</div>
          </el-form-item>
        </el-form>
        <div class="footer-actions">
          <el-button type="primary" :loading="saving" @click="save">保存设置</el-button>
        </div>
      </el-tab-pane>

      <el-tab-pane label="备份/恢复" name="backup">
        <div class="info-banner">
          导出为 config.yaml（含存储凭据，请妥善保管）；导入会按名称合并，勾选「覆盖」会先清空任务/存储/插件。
        </div>
        <div class="footer-actions" style="display: flex; gap: 10px; align-items: center">
          <el-button type="primary" plain @click="exportConfig">下载 config.yaml</el-button>
          <el-button @click="reloadConfig">重新加载 config.yaml</el-button>
          <span class="hint">启动时会以 config.yaml 为准；改完文件点这里即可生效</span>
        </div>
        <el-form label-position="top" class="settings-form" style="margin-top: 16px">
          <el-form-item label="导入 YAML">
            <el-input v-model="backupText" type="textarea" :rows="10" spellcheck="false" placeholder="粘贴 config.yaml 内容" />
          </el-form-item>
          <el-form-item>
            <el-switch v-model="backupReplace" active-text="覆盖现有任务/存储/插件" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="importing" @click="importConfig">导入</el-button>
          </el-form-item>
        </el-form>
      </el-tab-pane>

      <el-tab-pane label="关于" name="about">
        <div class="section-title">运行信息</div>
        <el-descriptions :column="2" border>
          <el-descriptions-item label="应用">alist-strm</el-descriptions-item>
          <el-descriptions-item label="版本">v{{ auth.version }}</el-descriptions-item>
          <el-descriptions-item label="Python">{{ systemInfo.python || '-' }}</el-descriptions-item>
          <el-descriptions-item label="运行时长">{{ systemInfo.uptime_seconds ?? '-' }} 秒</el-descriptions-item>
          <el-descriptions-item label="数据库">{{ ((systemInfo.database_bytes || 0) / 1024).toFixed(1) }} KB</el-descriptions-item>
          <el-descriptions-item label="存储 / 任务 / 运行">{{ systemInfo.storages ?? 0 }} / {{ systemInfo.tasks ?? 0 }} / {{ systemInfo.runs ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="调度任务">{{ systemInfo.scheduler_jobs ?? 0 }}</el-descriptions-item>
          <el-descriptions-item label="并发上限">{{ systemInfo.max_concurrent_runs ?? 2 }}</el-descriptions-item>
          <el-descriptions-item label="时区">{{ systemInfo.timezone || '-' }}</el-descriptions-item>
          <el-descriptions-item label="许可证">AGPL-3.0</el-descriptions-item>
        </el-descriptions>

        <div class="section-title">外观</div>
        <el-radio-group :model-value="theme.mode" @change="setTheme">
          <el-radio-button value="light">亮色</el-radio-button>
          <el-radio-button value="dark">暗色</el-radio-button>
          <el-radio-button value="system">跟随系统</el-radio-button>
        </el-radio-group>

        <div class="section-title">安全</div>
        <div class="footer-actions">
          <el-button type="warning" plain :loading="rotating" @click="rotateSign">轮换签名密钥</el-button>
        </div>
        <el-form label-position="top" class="settings-form" style="margin-top: 12px">
          <el-form-item label="修改密码">
            <el-input v-model="pwdForm.current" type="password" placeholder="当前密码" show-password />
          </el-form-item>
          <el-form-item>
            <el-input v-model="pwdForm.next" type="password" placeholder="新密码（至少 6 位）" show-password />
          </el-form-item>
          <el-form-item>
            <el-input v-model="pwdForm.confirm" type="password" placeholder="确认新密码" show-password />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="pwdSaving" @click="changePassword">修改密码</el-button>
          </el-form-item>
        </el-form>

        <div class="footer-actions" style="display: flex; gap: 12px; align-items: center">
          <el-button :loading="checkingUpdate" @click="checkUpdate">检查更新</el-button>
          <a href="https://github.com/767939287/alist-strm" target="_blank" rel="noreferrer">GitHub 仓库</a>
        </div>
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.empty {
  padding: 20px 0;
  color: var(--muted);
  text-align: center;
}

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
