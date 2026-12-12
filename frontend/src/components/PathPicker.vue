<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowUp, Folder, FolderOpened } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface StorageRow {
  id: number
  name: string
  driver: string
}

interface Entry {
  name: string
  path: string
  is_dir: boolean
}

const props = defineProps<{
  modelValue: boolean
  storageId?: number
  initialPath?: string
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'select', payload: { storageId: number; path: string }): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const storages = ref<StorageRow[]>([])
const storageId = ref<number | undefined>(props.storageId)
const path = ref(props.initialPath || '/')
const entries = ref<Entry[]>([])
const loading = ref(false)

async function loadStorages() {
  const { data } = await api.get('/storages')
  storages.value = data
  if (!storageId.value && data.length) storageId.value = data[0].id
}

async function browse(target = path.value) {
  if (!storageId.value) return
  loading.value = true
  try {
    const { data } = await api.get(`/storages/${storageId.value}/browse`, {
      params: { path: target, limit: 1000 },
    })
    path.value = data.path || target
    entries.value = (data.entries || []).filter((entry: Entry) => entry.is_dir)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function enter(entry: Entry) {
  browse(entry.path)
}

function goUp() {
  if (path.value === '/') return
  browse(path.value.replace(/\/[^/]+\/?$/, '') || '/')
}

function confirm() {
  if (!storageId.value) return
  emit('select', { storageId: storageId.value, path: path.value || '/' })
  visible.value = false
}

watch(
  () => props.modelValue,
  async (open) => {
    if (!open) return
    try {
      await loadStorages()
      await browse(props.initialPath || path.value || '/')
    } catch (error) {
      ElMessage.error(errorMessage(error))
    }
  },
)

watch(storageId, () => browse('/'))
</script>

<template>
  <el-dialog v-model="visible" title="选择目录" width="720px" top="8vh" destroy-on-close>
    <div class="picker-toolbar">
      <el-select v-model="storageId" style="width: 170px">
        <el-option v-for="item in storages" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-input v-model="path" style="flex: 1" @keyup.enter="browse(path)" />
      <el-button :disabled="path === '/'" @click="goUp">
        <el-icon><ArrowUp /></el-icon>
      </el-button>
      <el-button @click="browse(path)">打开</el-button>
    </div>

    <el-table v-loading="loading" :data="entries" height="380" @row-dblclick="enter">
      <el-table-column label="目录" min-width="300">
        <template #default="{ row }">
          <div class="dir-cell" @click="enter(row)">
            <el-icon color="#e6a23c"><Folder /></el-icon>
            <span>{{ row.name }}</span>
          </div>
        </template>
      </el-table-column>
      <template #empty>
        <div class="empty"><el-icon :size="26"><FolderOpened /></el-icon><p>没有子目录</p></div>
      </template>
    </el-table>

    <template #footer>
      <span class="current-path">当前：{{ path }}</span>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" @click="confirm">选择当前目录</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.picker-toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.dir-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

.dir-cell:hover span {
  color: var(--el-color-primary);
}

.empty {
  padding: 24px 0;
  color: var(--muted);
  text-align: center;
}

.current-path {
  float: left;
  color: var(--muted);
  font-size: 12px;
  line-height: 32px;
}
</style>
