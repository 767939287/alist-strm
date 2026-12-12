<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { ArrowUp, Document, Folder, FolderOpened, Refresh, Search } from '@element-plus/icons-vue'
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
  size: number
  modified: number | null
}

const storages = ref<StorageRow[]>([])
const storageId = ref<number | undefined>(undefined)
const path = ref('/')
const entries = ref<Entry[]>([])
const loading = ref(false)
const keyword = ref('')

const filtered = computed(() => {
  const key = keyword.value.trim().toLowerCase()
  if (!key) return entries.value
  return entries.value.filter((entry) => entry.name.toLowerCase().includes(key))
})

const segments = computed(() => {
  const parts = path.value.split('/').filter(Boolean)
  return [{ name: '根目录', path: '/' }, ...parts.map((name, index) => ({ name, path: '/' + parts.slice(0, index + 1).join('/') }))]
})

async function loadStorages() {
  try {
    const { data } = await api.get('/storages')
    storages.value = data
    if (!storageId.value && data.length) storageId.value = data[0].id
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function browse(target = path.value, force = false) {
  if (!storageId.value) {
    ElMessage.warning('请先选择存储')
    return
  }
  loading.value = true
  try {
    const { data } = await api.get(`/storages/${storageId.value}/browse`, {
      params: { path: target, refresh: force },
    })
    path.value = data.path || target
    entries.value = data.entries || []
  } catch (error) {
    entries.value = []
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function enter(entry: Entry) {
  if (entry.is_dir) browse(entry.path)
}

function goUp() {
  if (path.value === '/') return
  const parent = path.value.replace(/\/[^/]+\/?$/, '') || '/'
  browse(parent)
}

function formatSize(size: number) {
  if (!size) return '-'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  let value = size
  let index = 0
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024
    index += 1
  }
  return `${value.toFixed(index ? 1 : 0)} ${units[index]}`
}

function formatTime(modified: number | null) {
  if (!modified) return '-'
  return new Date(modified * 1000).toLocaleString()
}

watch(storageId, () => {
  entries.value = []
  browse('/')
})

onMounted(async () => {
  await loadStorages()
  if (storageId.value) browse('/')
})
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <h2 class="page-title">存储浏览</h2>
      <div class="head-actions">
        <el-button :disabled="path === '/'" @click="goUp">
          <el-icon style="margin-right: 6px"><ArrowUp /></el-icon>
          上一级
        </el-button>
        <el-button type="primary" plain @click="browse(path, true)">
          <el-icon style="margin-right: 6px"><Refresh /></el-icon>
          强制刷新
        </el-button>
      </div>
    </div>

    <div class="toolbar">
      <el-select v-model="storageId" placeholder="选择存储" style="width: 180px">
        <el-option v-for="item in storages" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>

      <el-input v-model="path" class="path-input" placeholder="/" @keyup.enter="browse(path)">
        <template #prefix><el-icon><FolderOpened /></el-icon></template>
      </el-input>

      <el-button :loading="loading" @click="browse(path)">
        <el-icon style="margin-right: 6px"><Refresh /></el-icon>
        打开
      </el-button>

      <el-input v-model="keyword" placeholder="搜索当前目录..." clearable style="width: 200px">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
    </div>

    <div class="breadcrumb">
      <template v-for="(crumb, index) in segments" :key="crumb.path">
        <a class="crumb" @click="browse(crumb.path)">{{ crumb.name }}</a>
        <span v-if="index < segments.length - 1" class="crumb-sep">/</span>
      </template>
      <span class="count">{{ filtered.length }} 项</span>
    </div>

    <el-table v-loading="loading" :data="filtered" style="width: 100%" @row-dblclick="enter">
      <el-table-column label="名称" min-width="320">
        <template #default="{ row }">
          <div class="name-cell" :class="{ clickable: row.is_dir }" @click="enter(row)">
            <el-icon :color="row.is_dir ? '#e6a23c' : '#909399'">
              <Folder v-if="row.is_dir" />
              <Document v-else />
            </el-icon>
            <span>{{ row.name }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="160">
        <template #default="{ row }">{{ row.is_dir ? '-' : formatSize(row.size) }}</template>
      </el-table-column>
      <el-table-column label="修改时间" width="220">
        <template #default="{ row }">{{ formatTime(row.modified) }}</template>
      </el-table-column>

      <template #empty>
        <div class="empty-state">
          <el-icon :size="28"><FolderOpened /></el-icon>
          <p>{{ loading ? '读取中…' : '目录为空，或尚未选择存储' }}</p>
        </div>
      </template>
    </el-table>

    <div class="hint" style="margin-top: 12px">
      双击文件夹进入；「强制刷新」会让 OpenList 向网盘重新拉取列表，大目录注意风控。
    </div>
  </section>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.path-input {
  flex: 1;
  min-width: 240px;
}

.breadcrumb {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 14px 0 10px;
  color: var(--muted);
  font-size: 13px;
}

.crumb {
  cursor: pointer;
  color: var(--el-color-primary);
}

.crumb-sep {
  color: var(--border);
}

.count {
  margin-left: auto;
}

.name-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.name-cell.clickable {
  cursor: pointer;
}

.name-cell.clickable:hover span {
  color: var(--el-color-primary);
}

.empty-state {
  padding: 32px 0;
  color: var(--muted);
  text-align: center;
}

.empty-state p {
  margin: 8px 0 0;
}
</style>
