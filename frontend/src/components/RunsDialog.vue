<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Document, Download } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface RunRow {
  id: number
  status: string
  started_at: string | null
  finished_at: string | null
  stats: Record<string, any>
  error: string | null
}

const props = defineProps<{
  modelValue: boolean
  taskId: number | null
  taskName: string
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'view-log', runId: number): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const runs = ref<RunRow[]>([])
const loading = ref(false)

async function load() {
  if (!props.taskId) return
  loading.value = true
  try {
    const { data } = await api.get(`/tasks/${props.taskId}/runs`)
    runs.value = data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function statusText(status: string) {
  const map: Record<string, string> = {
    running: '运行中',
    pending: '排队中',
    success: '成功',
    failed: '失败',
    canceled: '已取消',
  }
  return map[status] || status
}

function statusType(status: string): 'success' | 'warning' | 'danger' | 'info' | 'primary' {
  if (status === 'success') return 'success'
  if (status === 'running' || status === 'pending') return 'primary'
  if (status === 'failed') return 'danger'
  if (status === 'canceled') return 'warning'
  return 'info'
}

function duration(run: RunRow) {
  if (!run.started_at) return '-'
  const start = new Date(run.started_at + (run.started_at.endsWith('Z') ? '' : 'Z'))
  const end = run.finished_at ? new Date(run.finished_at + (run.finished_at.endsWith('Z') ? '' : 'Z')) : new Date()
  const seconds = Math.max(0, Math.round((end.getTime() - start.getTime()) / 1000))
  if (seconds < 60) return `${seconds}s`
  return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

function summary(run: RunRow) {
  const stats = run.stats || {}
  return `新建 ${stats.strm_created ?? 0} / 跳过 ${stats.strm_unchanged ?? 0} / 删除 ${stats.deleted ?? 0} / 复制 ${stats.copied ?? 0}`
}

function download(run: RunRow) {
  window.open(`/api/tasks/${props.taskId}/logs/download?run_id=${run.id}`, '_blank')
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) load()
  },
)
</script>

<template>
  <el-dialog v-model="visible" :title="`运行历史${taskName ? ' - ' + taskName : ''}`" width="820px" destroy-on-close>
    <el-table v-loading="loading" :data="runs" max-height="440">
      <el-table-column prop="id" label="#" width="60" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" effect="plain" :type="statusType(row.status)">{{ statusText(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="开始时间" width="170">
        <template #default="{ row }">{{ row.started_at || '-' }}</template>
      </el-table-column>
      <el-table-column label="耗时" width="90">
        <template #default="{ row }">{{ duration(row) }}</template>
      </el-table-column>
      <el-table-column label="统计" min-width="250">
        <template #default="{ row }">{{ summary(row) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="160" align="center">
        <template #default="{ row }">
          <el-button size="small" plain type="primary" @click="emit('view-log', row.id)">
            <el-icon style="margin-right: 4px"><Document /></el-icon>
            日志
          </el-button>
          <el-button size="small" plain @click="download(row)">
            <el-icon><Download /></el-icon>
          </el-button>
        </template>
      </el-table-column>
      <template #empty>
        <div class="empty">还没有运行记录</div>
      </template>
    </el-table>

    <div v-if="runs.some((run) => run.error)" class="errors">
      <div v-for="run in runs.filter((item) => item.error)" :key="run.id" class="error-line">
        #{{ run.id }}: {{ run.error }}
      </div>
    </div>
  </el-dialog>
</template>

<style scoped>
.empty {
  padding: 24px 0;
  color: var(--muted);
  text-align: center;
}

.errors {
  margin-top: 10px;
  color: var(--danger);
  font-size: 12px;
  line-height: 1.7;
}
</style>
