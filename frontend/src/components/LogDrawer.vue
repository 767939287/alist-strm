<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Delete, Download, VideoPause, VideoPlay } from '@element-plus/icons-vue'
import { api } from '../api'

interface LogLine {
  line: string
  level: string
}

const props = defineProps<{
  modelValue: boolean
  taskId: number | null
  taskName: string
  runId?: number | null
}>()

const emit = defineEmits<{ (event: 'update:modelValue', value: boolean): void }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const lines = ref<LogLine[]>([])
const buffer = ref<LogLine[]>([])
const paused = ref(false)
const autoScroll = ref(true)
const level = ref('all')
const keyword = ref('')
const connected = ref(false)
const viewport = ref<HTMLElement | null>(null)
let source: EventSource | null = null

const filtered = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  return lines.value.filter((item) => {
    if (level.value !== 'all' && item.level !== level.value) return false
    if (key && !item.line.toLowerCase().includes(key)) return false
    return true
  })
})

function levelOf(line: string, explicit?: string): string {
  if (explicit) return explicit
  if (line.includes(' - ERROR - ')) return 'error'
  if (line.includes(' - WARNING - ')) return 'warning'
  return 'info'
}

function push(line: string, explicit?: string) {
  lines.value.push({ line, level: levelOf(line, explicit) })
  if (lines.value.length > 5000) lines.value.splice(0, lines.value.length - 5000)
  if (autoScroll.value) scrollToBottom()
}

function scrollToBottom() {
  nextTick(() => {
    const element = viewport.value
    if (element) element.scrollTop = element.scrollHeight
  })
}

function stop() {
  if (source) {
    source.close()
    source = null
  }
  connected.value = false
}

async function start(taskId: number) {
  stop()
  lines.value = []
  buffer.value = []
  paused.value = false
  const runId = props.runId ?? undefined
  let offset = 0

  try {
    const { data } = await api.get(`/tasks/${taskId}/logs`, {
      params: { limit: 500, ...(runId ? { run_id: runId } : {}) },
    })
    lines.value = (data.lines || []).map((line: string) => ({ line, level: levelOf(line) }))
    offset = Number(data.offset || 0)
    scrollToBottom()
  } catch {
    /* a brand new task has no log yet */
  }

  const query = new URLSearchParams({ after: String(offset) })
  if (runId) query.set('run_id', String(runId))
  source = new EventSource(`/api/tasks/${taskId}/logs/stream?${query.toString()}`)
  connected.value = true
  source.addEventListener('log', (event) => {
    try {
      const payload = JSON.parse((event as MessageEvent).data)
      const item = { line: String(payload.line || ''), level: levelOf(String(payload.line || ''), payload.level) }
      if (paused.value) {
        buffer.value.push(item)
      } else {
        push(item.line, item.level)
      }
    } catch {
      /* ignore malformed event */
    }
  })
  source.onerror = () => {
    connected.value = false
  }
}

function togglePause() {
  paused.value = !paused.value
  if (!paused.value && buffer.value.length) {
    buffer.value.forEach((item) => push(item.line, item.level))
    buffer.value = []
  }
}

function clear() {
  lines.value = []
  buffer.value = []
}

function download() {
  if (!props.taskId) return
  const suffix = props.runId ? `?run_id=${props.runId}` : ''
  window.open(`/api/tasks/${props.taskId}/logs/download${suffix}`, '_blank')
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

watch(
  () => [props.modelValue, props.taskId, props.runId] as const,
  ([open, taskId]) => {
    if (open && taskId) start(taskId)
    else stop()
  },
  { immediate: true },
)

onBeforeUnmount(stop)
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="`任务日志${taskName ? ' - ' + taskName : ''}${runId ? ' #' + runId : ''}`"
    width="74%"
    top="6vh"
    class="log-dialog"
    destroy-on-close
  >
    <div class="log-toolbar">
      <span class="status-dot" :class="{ on: connected }"></span>
      <span class="status-text">{{ connected ? '实时连接' : '已断开' }}</span>

      <el-select v-model="level" size="small" style="width: 110px">
        <el-option label="全部级别" value="all" />
        <el-option label="INFO" value="info" />
        <el-option label="WARNING" value="warning" />
        <el-option label="ERROR" value="error" />
      </el-select>

      <el-input v-model="keyword" size="small" placeholder="搜索日志..." clearable style="width: 200px" />

      <el-switch v-model="autoScroll" size="small" active-text="自动滚动" />

      <div class="toolbar-right">
        <el-button size="small" @click="copyAll">复制</el-button>
        <el-button size="small" @click="download">
          <el-icon style="margin-right: 4px"><Download /></el-icon>
          下载
        </el-button>
        <el-button size="small" @click="clear">
          <el-icon style="margin-right: 4px"><Delete /></el-icon>
          清空
        </el-button>
        <el-button size="small" type="primary" plain @click="togglePause">
          <el-icon style="margin-right: 4px">
            <VideoPause v-if="!paused" />
            <VideoPlay v-else />
          </el-icon>
          {{ paused ? '继续' : '暂停' }}
        </el-button>
      </div>
    </div>

    <div ref="viewport" class="log-view">
      <div v-for="(item, index) in filtered" :key="index" class="log-line" :class="item.level">
        {{ item.line }}
      </div>
      <div v-if="!filtered.length" class="log-empty">暂无日志</div>
      <div v-if="paused && buffer.length" class="log-buffered">
        已暂停，{{ buffer.length }} 条新日志等待恢复
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.log-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 0 12px;
  border-bottom: 1px solid var(--border);
  flex-wrap: wrap;
}

.toolbar-right {
  display: flex;
  gap: 6px;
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

.log-view {
  height: 58vh;
  margin-top: 12px;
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

.log-buffered {
  margin-top: 8px;
  color: #ffd43b;
}
</style>
