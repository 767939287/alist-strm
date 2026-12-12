<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Download, Refresh } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface LogLine {
  line: string
  level: string
}

const lines = ref<LogLine[]>([])
const offset = ref(0)
const file = ref('app.log')
const logFiles = ref<Array<{ name: string; size: number; modified: number }>>([])
const auto = ref(true)
const level = ref('all')
const keyword = ref('')
const loading = ref(false)
const connected = ref(false)
const updatedAt = ref('')
const viewport = ref<HTMLElement | null>(null)
let timer: number | undefined

const filtered = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  return lines.value.filter((item) => {
    if (level.value !== 'all' && item.level !== level.value) return false
    if (key && !item.line.toLowerCase().includes(key)) return false
    return true
  })
})

function levelOf(line: string): string {
  if (line.includes(' - ERROR - ')) return 'error'
  if (line.includes(' - WARNING - ')) return 'warning'
  return 'info'
}

function scrollToBottom() {
  nextTick(() => {
    const element = viewport.value
    if (element) element.scrollTop = element.scrollHeight
  })
}

async function load(reset = false) {
  if (reset) {
    lines.value = []
    offset.value = 0
  }
  loading.value = true
  try {
    const { data } = await api.get('/system/logs', {
      params: { after: offset.value, limit: 500, file: file.value },
    })
    offset.value = data.offset || 0
    const incoming = (data.lines || []).map((line: string) => ({ line, level: levelOf(line) }))
    if (reset) lines.value = incoming
    else if (incoming.length) lines.value.push(...incoming)
    if (lines.value.length > 5000) lines.value.splice(0, lines.value.length - 5000)
    connected.value = true
    updatedAt.value = new Date().toLocaleTimeString()
    scrollToBottom()
  } catch (error) {
    connected.value = false
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function download() {
  window.open(`/api/system/logs/download?file=${encodeURIComponent(file.value)}`, '_blank')
}

async function loadFiles() {
  try {
    const { data } = await api.get('/system/log-files')
    logFiles.value = data
  } catch {
    /* ignore */
  }
}

async function deleteFile() {
  if (file.value === 'app.log') {
    try {
      await ElMessageBox.confirm('清空当前 app.log 内容？', '清空日志', {
        type: 'warning',
        confirmButtonText: '清空',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
  } else {
    try {
      await ElMessageBox.confirm(`删除 ${file.value}？`, '删除日志文件', {
        type: 'warning',
        confirmButtonText: '删除',
        cancelButtonText: '取消',
      })
    } catch {
      return
    }
  }
  try {
    await api.delete(`/system/log-files/${encodeURIComponent(file.value)}`)
    ElMessage.success('已处理')
    await loadFiles()
    await load(true)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function clearView() {
  lines.value = []
}

function copyAll() {
  if (!filtered.value.length) {
    ElMessage.info('没有可复制的日志')
    return
  }
  navigator.clipboard
    ?.writeText(filtered.value.map((item) => item.line).join('\n'))
    .then(() => ElMessage.success('已复制当前日志'))
    .catch(() => ElMessage.error('复制失败'))
}

watch(file, () => load(true))

onMounted(async () => {
  await loadFiles()
  load(true)
  timer = window.setInterval(() => {
    if (auto.value && !loading.value) load(false)
  }, 2000)
})

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <h2 class="page-title">系统日志</h2>
      <div class="head-actions">
        <el-button :loading="loading" @click="load(true)">
          <el-icon style="margin-right: 6px"><Refresh /></el-icon>
          刷新
        </el-button>
        <el-button @click="download">
          <el-icon style="margin-right: 6px"><Download /></el-icon>
          下载
        </el-button>
        <el-button @click="clearView">
          <el-icon style="margin-right: 6px"><Delete /></el-icon>
          清空视图
        </el-button>
      </div>
    </div>

    <div class="toolbar">
      <span class="status-dot" :class="{ on: connected }"></span>
      <span class="status-text">{{ connected ? '已连接' : '未连接' }}</span>
      <span class="muted">最近更新 {{ updatedAt || '-' }} · 共 {{ filtered.length }} 行</span>

      <el-select v-model="file" size="small" style="width: 180px">
        <el-option v-for="item in logFiles" :key="item.name" :label="item.name" :value="item.name" />
      </el-select>

      <el-button size="small" @click="deleteFile">清空/删除文件</el-button>

      <el-select v-model="level" size="small" style="width: 110px">
        <el-option label="全部级别" value="all" />
        <el-option label="INFO" value="info" />
        <el-option label="WARNING" value="warning" />
        <el-option label="ERROR" value="error" />
      </el-select>

      <el-input v-model="keyword" size="small" placeholder="搜索日志..." clearable style="width: 220px" />

      <el-switch v-model="auto" size="small" active-text="自动刷新（2s）" />

      <div class="toolbar-right">
        <el-button size="small" @click="copyAll">复制</el-button>
      </div>
    </div>

    <div ref="viewport" class="syslog-view">
      <div v-for="(item, index) in filtered" :key="index" class="log-line" :class="item.level">
        {{ item.line }}
      </div>
      <div v-if="!filtered.length" class="log-empty">暂无日志</div>
    </div>
  </section>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.toolbar-right {
  margin-left: auto;
}

.status-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #adb5bd;
}

.status-dot.on {
  background: #2f9e44;
  box-shadow: 0 0 0 3px rgba(47, 158, 68, 0.15);
}

.status-text {
  color: var(--muted);
  font-size: 12px;
}

.syslog-view {
  height: 62vh;
  padding: 12px 14px;
  overflow-y: auto;
  border-radius: 8px;
  background: #0f1115;
  color: #d7e0ea;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-all;
}

.log-line.info {
  color: #c8d6e5;
}

.log-line.warning {
  color: #ffd43b;
}

.log-line.error {
  color: #ff8787;
}

.log-empty {
  color: #6b7684;
}
</style>
