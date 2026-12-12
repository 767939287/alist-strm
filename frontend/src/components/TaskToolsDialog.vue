<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Refresh } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface InvalidItem {
  file: string
  url: string
  status: number
  reason: string
}

const props = defineProps<{
  modelValue: boolean
  taskId: number | null
  taskName: string
}>()

const emit = defineEmits<{ (event: 'update:modelValue', value: boolean): void }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const activeTab = ref('validate')
const mode = ref('quick')
const validating = ref(false)
const result = ref<{ total: number; valid: number; invalid: InvalidItem[]; duration: number; root: string } | null>(null)
const selected = ref<InvalidItem[]>([])
const cleaning = ref(false)

const oldDomain = ref('')
const newDomain = ref('')
const dryRun = ref(false)
const replacing = ref(false)
const replaceResult = ref<{ scanned: number; changed: number; dry_run: boolean } | null>(null)

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    activeTab.value = 'validate'
    result.value = null
    selected.value = []
    replaceResult.value = null
    oldDomain.value = ''
    newDomain.value = ''
    dryRun.value = false
  },
)

async function startMaintenance(kind: 'overwrite' | 'clear') {
  if (!props.taskId) return
  if (kind === 'clear') {
    try {
      await ElMessageBox.confirm(
        '将删除该任务输出目录内的 STRM 与刮削副本，然后重新生成。确认继续？',
        '一键清除并重新生成',
        { type: 'warning', confirmButtonText: '继续', cancelButtonText: '取消' },
      )
    } catch {
      return
    }
  }
  try {
    await api.post(`/tasks/${props.taskId}/run`, {
      full_overwrite: kind === 'overwrite',
      clear_output: kind === 'clear',
    })
    ElMessage.success(kind === 'overwrite' ? '已启动全量覆写' : '已启动一键清除并重新生成')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function validate() {
  if (!props.taskId) return
  validating.value = true
  try {
    const { data } = await api.post(`/tasks/${props.taskId}/validate`, { mode: mode.value })
    result.value = data
    ElMessage.success(`校验完成：${data.valid}/${data.total} 有效，耗时 ${data.duration}s`)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    validating.value = false
  }
}

function onSelectionChange(rows: InvalidItem[]) {
  selected.value = rows
}

async function cleanup() {
  if (!props.taskId || !selected.value.length) {
    ElMessage.info('请先勾选要删除的失效文件')
    return
  }
  cleaning.value = true
  try {
    const { data } = await api.post(`/tasks/${props.taskId}/cleanup`, {
      files: selected.value.map((item) => item.file),
    })
    ElMessage.success(`已删除 ${data.deleted.length} 个文件`)
    result.value = null
    selected.value = []
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    cleaning.value = false
  }
}

async function replaceDomain() {
  if (!props.taskId) return
  if (!oldDomain.value.trim() || !newDomain.value.trim()) {
    ElMessage.warning('请填写旧地址和新地址')
    return
  }
  replacing.value = true
  try {
    const { data } = await api.post(`/tasks/${props.taskId}/replace-domain`, {
      old: oldDomain.value.trim(),
      new: newDomain.value.trim(),
      dry_run: dryRun.value,
    })
    replaceResult.value = data
    ElMessage.success(`${data.dry_run ? '预演' : '替换'}完成：${data.changed}/${data.scanned} 个文件`)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    replacing.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="`任务工具${taskName ? ' - ' + taskName : ''}`" width="820px" destroy-on-close>
    <div class="maintenance">
      <el-button type="warning" plain @click="startMaintenance('overwrite')">全量覆写</el-button>
      <el-button type="danger" plain @click="startMaintenance('clear')">一键清除并重新生成</el-button>
      <span class="hint">全量覆写会忽略已存在的 STRM 强制重写；一键清除会先删生成物再跑。</span>
    </div>

    <el-tabs v-model="activeTab">
      <el-tab-pane label="失效校验" name="validate">
        <div class="toolbar">
          <el-radio-group v-model="mode">
            <el-radio-button value="quick">快速（HEAD）</el-radio-button>
            <el-radio-button value="slow">慢速（GET 1KB）</el-radio-button>
          </el-radio-group>
          <el-button type="primary" :loading="validating" @click="validate">
            <el-icon style="margin-right: 6px"><Refresh /></el-icon>
            开始校验
          </el-button>
          <el-button type="danger" plain :disabled="!selected.length" :loading="cleaning" @click="cleanup">
            <el-icon style="margin-right: 6px"><Delete /></el-icon>
            删除选中（{{ selected.length }}）
          </el-button>
        </div>

        <div v-if="result" class="summary">
          共 {{ result.total }} 个 STRM，有效 {{ result.valid }}，失效 {{ result.invalid.length }}，耗时
          {{ result.duration }}s
          <div class="muted">目录：{{ result.root }}</div>
        </div>

        <el-table
          :data="result?.invalid || []"
          max-height="360"
          style="width: 100%; margin-top: 12px"
          @selection-change="onSelectionChange"
        >
          <el-table-column type="selection" width="46" />
          <el-table-column prop="file" label="STRM 文件" min-width="300" show-overflow-tooltip />
          <el-table-column prop="reason" label="原因" width="160" />
          <el-table-column prop="status" label="状态" width="80" />
          <template #empty>
            <div class="empty">{{ result ? '没有失效文件，干净喵～' : '点击「开始校验」扫描当前任务的输出目录' }}</div>
          </template>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="域名替换" name="replace">
        <div class="info-banner">
          批量替换该任务输出目录下所有 .strm 内的地址文本，例如换公网域名或端口；建议先勾选「预演」。
        </div>
        <el-form label-position="top">
          <el-form-item label="查找文本">
            <el-input v-model="oldDomain" placeholder="例如 http://192.168.1.10:5000 或 https://old.example.com" />
          </el-form-item>
          <el-form-item label="替换为">
            <el-input v-model="newDomain" placeholder="例如 https://new.example.com" />
          </el-form-item>
          <el-form-item>
            <el-switch v-model="dryRun" active-text="仅预演，不写文件" />
          </el-form-item>
          <el-button type="primary" :loading="replacing" @click="replaceDomain">执行替换</el-button>
        </el-form>
        <div v-if="replaceResult" class="summary">
          {{ replaceResult.dry_run ? '预演' : '完成' }}：扫描 {{ replaceResult.scanned }} 个，命中
          {{ replaceResult.changed }} 个。
        </div>
      </el-tab-pane>
    </el-tabs>
  </el-dialog>
</template>

<style scoped>
.maintenance {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.summary {
  margin-top: 14px;
  padding: 10px 14px;
  border-radius: 6px;
  background: var(--preview-bg);
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.empty {
  padding: 24px 0;
  color: var(--muted);
  text-align: center;
}
</style>
