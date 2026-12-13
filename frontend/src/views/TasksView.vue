<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { CircleClose, Delete, Document, Edit, MoreFilled, Plus, VideoPlay } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'
import LogDrawer from '../components/LogDrawer.vue'
import PathPicker from '../components/PathPicker.vue'
import RunsDialog from '../components/RunsDialog.vue'
import TaskPluginsDialog from '../components/TaskPluginsDialog.vue'
import TaskToolsDialog from '../components/TaskToolsDialog.vue'

interface TaskRow {
  id: number
  name: string
  storage_id: number
  storage_name: string | null
  remote_path: string
  local_name: string
  cron: string
  enabled: boolean
  mode: string
  mtime_check: boolean
  keep_nfo: boolean
  refresh_before_scan: boolean
  ignore_dirs: string
  copy_enabled: boolean
  delay_min: number
  delay_max: number
  plugin: Record<string, unknown>
  next_run_at: string | null
  last_run_status: string | null
  last_run_at: string | null
}

interface StorageRow {
  id: number
  name: string
  driver: string
}

const tasks = ref<TaskRow[]>([])
const storages = ref<StorageRow[]>([])
const strmRoot = ref('/strm')
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)
const logOpen = ref(false)
const logTaskId = ref<number | null>(null)
const logTaskName = ref('')
const toolsOpen = ref(false)
const toolsTaskId = ref<number | null>(null)
const toolsTaskName = ref('')
const pickerOpen = ref(false)
const runsOpen = ref(false)
const pluginsOpen = ref(false)
const runsTaskId = ref<number | null>(null)
const runsTaskName = ref('')
const logRunId = ref<number | null>(null)
const keyword = ref('')
const selectedRows = ref<TaskRow[]>([])
const previousStatus = new Map<number, string>()
let pollTimer: number | undefined
const route = useRoute()

const form = reactive({
  name: '',
  local_name: '',
  enabled: true,
  plugin: {} as Record<string, unknown>,
  storage_id: undefined as number | undefined,
  remote_path: '',
  cron: '',
  mode: 'incremental' as string,
  mtime_check: false,
  keep_nfo: false,
  refresh_before_scan: false,
  ignore_dirs: '',
  copy_enabled: true,
  delay_min: 0,
  delay_max: 0,
})

const dialogTitle = computed(() => (editingId.value ? '编辑任务' : '添加任务'))
const filteredTasks = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  if (!key) return tasks.value
  return tasks.value.filter(
    (row) =>
      row.name.toLowerCase().includes(key) ||
      (row.local_name || '').toLowerCase().includes(key) ||
      row.remote_path.toLowerCase().includes(key) ||
      (row.storage_name || '').toLowerCase().includes(key),
  )
})
const strmPreview = computed(() => {
  const base = strmRoot.value.replace(/\/+$/, '')
  const folder = form.local_name.trim() || form.name.trim() || '任务名'
  // Absolute paths are used as-is; relative ones hang off the STRM root.
  if (/^([A-Za-z]:[\\/]|[\\/])/.test(folder)) return folder
  return `${base}/${folder}`
})

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const [taskResponse, storageResponse, settingsResponse] = await Promise.all([
      api.get('/tasks'),
      api.get('/storages'),
      api.get('/settings'),
    ])
    const incoming: TaskRow[] = taskResponse.data
    for (const row of incoming) {
      const previous = previousStatus.get(row.id)
      if (
        previous &&
        (previous === 'running' || previous === 'pending') &&
        row.last_run_status &&
        row.last_run_status !== 'running' &&
        row.last_run_status !== 'pending'
      ) {
        ElNotification({
          title: `任务「${row.name}」${statusText(row.last_run_status)}`,
          message: row.last_run_status === 'success' ? '生成完成' : '请到日志查看原因',
          type: row.last_run_status === 'success' ? 'success' : 'error',
          duration: 5000,
        })
      }
      previousStatus.set(row.id, row.last_run_status || '')
    }
    tasks.value = incoming
    storages.value = storageResponse.data
    if (settingsResponse.data?.strm_root) strmRoot.value = settingsResponse.data.strm_root
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    if (!silent) loading.value = false
  }
}

function resetForm() {
  form.name = ''
  form.local_name = ''
  form.enabled = true
  form.plugin = {}
  form.storage_id = storages.value[0]?.id
  form.remote_path = '/'
  form.cron = ''
  form.mode = 'incremental'
  form.mtime_check = false
  form.keep_nfo = false
  form.refresh_before_scan = false
  form.ignore_dirs = ''
  form.copy_enabled = true
  form.delay_min = 0
  form.delay_max = 0
}

function openCreate() {
  if (!storages.value.length) {
    ElMessage.warning('请先在「存储管理」添加一个存储')
    return
  }
  editingId.value = null
  resetForm()
  dialogVisible.value = true
}

function openEdit(row: TaskRow) {
  editingId.value = row.id
  form.name = row.name
  form.local_name = row.local_name || ''
  form.enabled = row.enabled
  form.plugin = row.plugin || {}
  form.storage_id = row.storage_id
  form.remote_path = row.remote_path
  form.cron = row.cron
  form.mode = row.mode || 'incremental'
  form.mtime_check = row.mtime_check
  form.keep_nfo = row.keep_nfo
  form.refresh_before_scan = row.refresh_before_scan
  form.ignore_dirs = row.ignore_dirs || ''
  form.copy_enabled = row.copy_enabled !== false
  form.delay_min = row.delay_min
  form.delay_max = row.delay_max
  dialogVisible.value = true
}

async function save() {
  if (!form.name.trim()) return ElMessage.warning('请输入任务名称')
  if (!form.storage_id) return ElMessage.warning('请选择存储')
  if (!form.remote_path.trim()) return ElMessage.warning('请输入扫描路径')
  if (form.delay_min > form.delay_max) return ElMessage.warning('请求间隔的最小值不能大于最大值')

  const payload = {
    name: form.name.trim(),
    storage_id: form.storage_id,
    remote_path: form.remote_path.trim(),
    local_name: form.local_name.trim(),
    cron: form.cron.trim(),
    enabled: form.enabled,
    mode: form.mode,
    mtime_check: form.mtime_check,
    keep_nfo: form.keep_nfo,
    refresh_before_scan: form.refresh_before_scan,
    ignore_dirs: form.ignore_dirs.trim(),
    copy_enabled: form.copy_enabled,
    delay_min: Number(form.delay_min),
    delay_max: Number(form.delay_max),
    plugin: form.plugin,
  }

  saving.value = true
  try {
    if (editingId.value) {
      await api.put(`/tasks/${editingId.value}`, payload)
      ElMessage.success('任务已更新')
    } else {
      await api.post('/tasks', payload)
      ElMessage.success('任务已创建')
    }
    dialogVisible.value = false
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

async function runTask(row: TaskRow) {
  try {
    await api.post(`/tasks/${row.id}/run`)
    ElMessage.success(`任务「${row.name}」已开始运行`)
    await load()
  } catch (error) {
    ElMessage.warning(errorMessage(error))
  }
}

async function cancelTask(row: TaskRow) {
  try {
    await api.post(`/tasks/${row.id}/cancel`)
    ElMessage.success('已取消运行')
    await load()
  } catch (error) {
    ElMessage.warning(errorMessage(error))
  }
}

async function runAll() {
  const targets = tasks.value.filter((row) => !isRunning(row))
  if (!targets.length) {
    ElMessage.info('没有可运行的任务')
    return
  }
  let started = 0
  for (const row of targets) {
    try {
      await api.post(`/tasks/${row.id}/run`)
      started += 1
    } catch (error) {
      ElMessage.warning(`${row.name}: ${errorMessage(error)}`)
    }
  }
  if (started) ElMessage.success(`已启动 ${started} 个任务`)
  await load()
}

function openLog(row: TaskRow) {
  logTaskId.value = row.id
  logTaskName.value = row.name
  logRunId.value = null
  logOpen.value = true
}

function openTools(row: TaskRow) {
  toolsTaskId.value = row.id
  toolsTaskName.value = row.name
  toolsOpen.value = true
}

function openPicker() {
  pickerOpen.value = true
}

function onPathSelected(payload: { storageId: number; path: string }) {
  form.storage_id = payload.storageId
  form.remote_path = payload.path
}

function openRuns(row: TaskRow) {
  runsTaskId.value = row.id
  runsTaskName.value = row.name
  runsOpen.value = true
}

function viewRunLog(runId: number) {
  logRunId.value = runId
  logTaskId.value = runsTaskId.value
  logTaskName.value = runsTaskName.value
  logOpen.value = true
  runsOpen.value = false
}

async function cloneTask(row: TaskRow) {
  try {
    await api.post(`/tasks/${row.id}/clone`)
    ElMessage.success('任务已克隆（名称与输出目录自动加副本后缀）')
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function onSelectionChange(rows: TaskRow[]) {
  selectedRows.value = rows
}

async function batchSetEnabled(enabled: boolean) {
  if (!selectedRows.value.length) return
  for (const row of selectedRows.value) {
    try {
      await api.post(`/tasks/${row.id}/enabled`, { enabled })
    } catch (error) {
      ElMessage.warning(`${row.name}: ${errorMessage(error)}`)
    }
  }
  ElMessage.success(enabled ? '已批量启用' : '已批量停用')
  await load()
}

async function batchDelete() {
  if (!selectedRows.value.length) return
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedRows.value.length} 个任务？`, '批量删除', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
    for (const row of selectedRows.value) {
      await api.delete(`/tasks/${row.id}`)
    }
    ElMessage.success('已删除')
    await load()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function setTaskEnabled(row: TaskRow, enabled: boolean) {
  try {
    await api.post(`/tasks/${row.id}/enabled`, { enabled })
    row.enabled = enabled
    ElMessage.success(enabled ? '任务已启用' : '任务已停用')
  } catch (error) {
    ElMessage.error(errorMessage(error))
    await load()
  }
}

function isRunning(row: TaskRow) {
  return row.last_run_status === 'running' || row.last_run_status === 'pending'
}

function statusText(status: string | null) {
  const map: Record<string, string> = {
    running: '运行中',
    pending: '排队中',
    success: '成功',
    failed: '失败',
    canceled: '已取消',
  }
  return status ? map[status] || status : '未运行'
}

function statusType(status: string | null): 'success' | 'warning' | 'danger' | 'info' | 'primary' {
  if (status === 'success') return 'success'
  if (status === 'running' || status === 'pending') return 'primary'
  if (status === 'failed') return 'danger'
  if (status === 'canceled') return 'warning'
  return 'info'
}

async function removeTask(row: TaskRow) {
  try {
    await ElMessageBox.confirm(`确认删除任务「${row.name}」吗？`, '删除任务', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
    await api.delete(`/tasks/${row.id}`)
    ElMessage.success('任务已删除')
    await load()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

function cronText(cron: string) {
  return cron?.trim() ? cron : '未设置'
}

function parseServerDate(value: string) {
  // SQLite stores naive UTC strings; make the timezone explicit.
  const normalized = /Z$|[+-]\d\d:\d\d$/.test(value) ? value : `${value}Z`
  return new Date(normalized)
}

function fullNextRun(value: string | null) {
  if (!value) return '未设置'
  return parseServerDate(value).toLocaleString()
}

function nextRunText(value: string | null) {
  if (!value) return '未设置'
  const date = parseServerDate(value)
  const pad = (part: number) => String(part).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

onMounted(async () => {
  await load()
  const storageQuery = Number(route.query.storage)
  const pathQuery = typeof route.query.path === 'string' ? route.query.path : ''
  if (storageQuery && pathQuery) {
    editingId.value = null
    resetForm()
    form.storage_id = storageQuery
    form.remote_path = pathQuery
    dialogVisible.value = true
  }
  pollTimer = window.setInterval(() => {
    if (!saving.value && !dialogVisible.value) load(true)
  }, 3000)
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') load(true)
  })
})

onBeforeUnmount(() => {
  if (pollTimer) window.clearInterval(pollTimer)
})
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <h2 class="page-title">任务管理</h2>
      <div class="head-actions">
        <el-input v-model="keyword" placeholder="搜索任务/路径..." clearable style="width: 200px" />
        <template v-if="selectedRows.length">
          <el-button @click="batchSetEnabled(true)">批量启用</el-button>
          <el-button @click="batchSetEnabled(false)">批量停用</el-button>
          <el-button type="danger" plain @click="batchDelete">批量删除</el-button>
        </template>
        <el-button type="primary" plain :disabled="!tasks.length" @click="runAll">
          <el-icon style="margin-right: 6px"><VideoPlay /></el-icon>
          运行所有
        </el-button>
        <el-button type="primary" @click="openCreate">
          <el-icon style="margin-right: 6px"><Plus /></el-icon>
          添加任务
        </el-button>
      </div>
    </div>

    <el-table
      v-loading="loading"
      :data="filteredTasks"
      style="width: 100%"
      @selection-change="onSelectionChange"
    >
      <el-table-column type="selection" width="42" />
      <el-table-column prop="name" label="任务名" min-width="150">
        <template #default="{ row }">
          <div class="task-name">{{ row.name }}</div>
          <div class="task-sub" :title="row.local_name">{{ row.local_name || row.name }}</div>
        </template>
      </el-table-column>
      <el-table-column prop="storage_name" label="存储" min-width="100" />
      <el-table-column prop="remote_path" label="扫描路径" min-width="180" show-overflow-tooltip />
      <el-table-column label="定时" width="110">
        <template #default="{ row }">
          <span :class="{ muted: !row.cron }">{{ cronText(row.cron) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="下次运行" width="140">
        <template #default="{ row }">
          <span class="muted" :title="fullNextRun(row.next_run_at)">{{ nextRunText(row.next_run_at) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="启用" width="70">
        <template #default="{ row }">
          <el-switch
            size="small"
            :model-value="row.enabled"
            @change="(value) => setTaskEnabled(row, Boolean(value))"
          />
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" effect="plain" :type="statusType(row.last_run_status)">
            {{ statusText(row.last_run_status) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="230" align="center">
        <template #default="{ row }">
          <el-button circle plain type="primary" size="small" title="运行" :disabled="isRunning(row)" @click="runTask(row)">
            <el-icon><VideoPlay /></el-icon>
          </el-button>
          <el-button
            v-if="isRunning(row)"
            circle
            plain
            type="warning"
            size="small"
            title="取消"
            @click="cancelTask(row)"
          >
            <el-icon><CircleClose /></el-icon>
          </el-button>
          <el-button circle plain size="small" title="编辑" @click="openEdit(row)">
            <el-icon><Edit /></el-icon>
          </el-button>
          <el-button circle plain type="success" size="small" title="日志" @click="openLog(row)">
            <el-icon><Document /></el-icon>
          </el-button>
          <el-dropdown trigger="click" @command="(command: string) => command === 'history' ? openRuns(row) : command === 'tools' ? openTools(row) : command === 'clone' ? cloneTask(row) : removeTask(row)">
            <el-button circle plain type="info" size="small" title="更多">
              <el-icon><MoreFilled /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="history">运行历史</el-dropdown-item>
                <el-dropdown-item command="tools">任务工具</el-dropdown-item>
                <el-dropdown-item command="clone">克隆任务</el-dropdown-item>
                <el-dropdown-item command="delete" divided>删除任务</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </template>
      </el-table-column>

      <template #empty>
        <div class="empty-state">
          <p>还没有任务</p>
          <el-button type="primary" plain @click="openCreate">添加第一个任务</el-button>
        </div>
      </template>
    </el-table>
  </section>

  <el-dialog v-model="dialogVisible" :title="dialogTitle" width="640px" destroy-on-close>
    <div class="info-banner">STRM 将保存在：{{ strmPreview }}</div>

    <el-form label-position="top">
      <el-form-item label="任务名称">
        <el-input v-model="form.name" placeholder="唯一值，例如 movie / tv" maxlength="64" />
        <div class="hint">仅作为任务标识，不决定输出目录</div>
      </el-form-item>

      <el-form-item>
        <div class="switch-row">
          <el-switch v-model="form.enabled" />
          <div>
            <div>启用任务</div>
            <div class="hint">停用后不再按 Crontab 自动运行，仍可手动运行</div>
          </div>
        </div>
      </el-form-item>

      <el-form-item label="输出目录（本地）">
        <el-input
          v-model="form.local_name"
          placeholder="例如 /volume1/media/strm/电影 或 电影/4K；留空则使用任务名称"
          maxlength="255"
        />
        <div class="hint">相对路径会挂到生成根目录下；绝对路径按填写值直接使用（仅拦截 ..、控制字符与非法字符）</div>
      </el-form-item>

      <el-form-item label="使用存储">
        <el-select v-model="form.storage_id" placeholder="选择存储" style="width: 100%">
          <el-option v-for="item in storages" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>

      <el-form-item label="扫描路径">
        <div class="path-row">
          <el-input v-model="form.remote_path" placeholder="存储中媒体文件的路径，例如 /115open/MP4" />
          <el-button @click="openPicker">浏览</el-button>
        </div>
        <div class="hint">路径不需要带 /dav 前缀；建议用「浏览」选目录</div>
      </el-form-item>

      <el-form-item label="执行时间（Crontab）">
        <el-input v-model="form.cron" placeholder="分 时 日 月 周，例如 0 3 * * *；留空则不定时执行" />
        <div class="hint">例如 0 3 * * * 表示每天凌晨 3 点；留空则只能手动运行</div>
      </el-form-item>

      <el-form-item>
        <div class="switch-row">
          <el-switch v-model="form.mtime_check" />
          <div>
            <div>目录时间检查</div>
            <div class="hint">仅当远程目录修改时间大于本地目录时才扫描子目录，可显著提升重复扫描速度</div>
          </div>
        </div>
      </el-form-item>

      <el-form-item label="生成模式">
        <el-select v-model="form.mode" style="width: 100%">
          <el-option label="增量：保留已有文件，内容变化才更新" value="incremental" />
          <el-option label="仅新增：已有文件完全不碰，只补缺失" value="append" />
          <el-option label="同步：跟随远端，删除远端已不存在的 STRM" value="sync" />
        </el-select>
        <div class="hint">
          已有文件建议选「仅新增」；它会跳过所有已存在的 .strm 和刮削文件，只生成缺失的
        </div>
      </el-form-item>

      <el-form-item v-if="form.mode === 'sync'">
        <div class="switch-row">
          <el-switch v-model="form.keep_nfo" />
          <div>
            <div>保留本地刮削的文件</div>
            <div class="hint">按常见命名规则判断，避免清理 Emby 写入的 nfo/图片/字幕</div>
          </div>
        </div>
      </el-form-item>

      <el-form-item>
        <div class="switch-row">
          <el-switch v-model="form.refresh_before_scan" />
          <div>
            <div>生成前刷新 OpenList 目录</div>
            <div class="hint">开启后遍历到的每个目录都会强制刷新；目录多时耗时与风控风险上升</div>
          </div>
        </div>
      </el-form-item>

      <el-form-item label="忽略的目录/文件">
        <el-input v-model="form.ignore_dirs" placeholder="逗号分隔，支持通配符，例如 广告*,预告,花絮" />
        <div class="hint">按名称匹配（不区分大小写），命中的目录或文件直接跳过</div>
      </el-form-item>

      <el-form-item>
        <div class="switch-row">
          <el-switch v-model="form.copy_enabled" />
          <div>
            <div>复制刮削文件到本地</div>
            <div class="hint">关闭后只生成 STRM，不下载 nfo/jpg/字幕等副本</div>
          </div>
        </div>
      </el-form-item>

      <el-form-item label="请求间隔（秒）">
        <div class="delay-row">
          <el-input-number v-model="form.delay_min" :min="0" :max="600" controls-position="right" />
          <span class="delay-sep">~</span>
          <el-input-number v-model="form.delay_max" :min="0" :max="600" controls-position="right" />
        </div>
        <div class="hint">
          0 = 不限速（最快，生成 STRM 推荐）；大于 0 时在列目录、下载复制文件后随机等待，用于降低网盘风控概率
        </div>
      </el-form-item>


    </el-form>

    <template #footer>
      <el-button @click="pluginsOpen = true">任务插件</el-button>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>

  <LogDrawer v-model="logOpen" :task-id="logTaskId" :task-name="logTaskName" :run-id="logRunId" />
  <TaskToolsDialog v-model="toolsOpen" :task-id="toolsTaskId" :task-name="toolsTaskName" />
  <PathPicker
    v-model="pickerOpen"
    :storage-id="form.storage_id"
    :initial-path="form.remote_path"
    @select="onPathSelected"
  />
  <TaskPluginsDialog v-model="pluginsOpen" :value="form.plugin" @save="form.plugin = $event" />
  <RunsDialog
    v-model="runsOpen"
    :task-id="runsTaskId"
    :task-name="runsTaskName"
    @view-log="viewRunLog"
  />
</template>

<style scoped>
.path-row {
  display: flex;
  width: 100%;
  gap: 8px;
}

.task-name {
  font-weight: 500;
  line-height: 1.5;
}

.task-sub {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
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

.delay-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.delay-sep {
  color: var(--muted);
}

.empty-state {
  padding: 32px 0;
  color: var(--muted);
  text-align: center;
}

.empty-state p {
  margin: 0 0 12px;
}
</style>
