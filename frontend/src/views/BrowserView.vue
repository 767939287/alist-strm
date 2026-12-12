<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowUp, Delete, Document, Download, Edit, Folder, FolderAdd, FolderOpened, Link, Plus, Refresh, Search } from '@element-plus/icons-vue'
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
const selected = ref<Entry | null>(null)
const selectedMany = ref<Entry[]>([])
const batchOpen = ref(false)
const renameMode = ref('regex')
const pattern = ref('')
const replacement = ref('')
const template = ref('{name}.{ext}')
const prefix = ref('S01E')
const suffix = ref('')
const start = ref(1)
const padding = ref(2)
const renaming = ref(false)
const page = ref(1)
const pageSize = ref(50)
const total = ref(0)
const router = useRouter()
const route = useRoute()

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
      params: {
        path: target,
        refresh: force,
        offset: (page.value - 1) * pageSize.value,
        limit: pageSize.value,
      },
    })
    path.value = data.path || target
    entries.value = data.entries || []
    total.value = data.total || 0
  } catch (error) {
    entries.value = []
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function enter(entry: Entry) {
  if (entry.is_dir) {
    page.value = 1
    browse(entry.path)
  }
}

function onSelectionChange(rows: Entry[]) {
  selectedMany.value = rows
  selected.value = rows[0] || null
}

async function batchRename() {
  if (!selectedMany.value.length) return ElMessage.warning('请先勾选要重命名的条目')
  renaming.value = true
  try {
    const payload: Record<string, any> = {
      paths: selectedMany.value.map((entry) => entry.path),
      mode: renameMode.value,
    }
    if (renameMode.value === 'regex') {
      payload.pattern = pattern.value
      payload.replacement = replacement.value
    } else if (renameMode.value === 'template') {
      payload.template = template.value
    } else {
      payload.prefix = prefix.value
      payload.suffix = suffix.value
      payload.start = Number(start.value)
      payload.padding = Number(padding.value)
    }
    const { data } = await api.post(`/storages/${storageId.value}/batch-rename`, payload)
    ElMessage.success(`已重命名 ${data.renamed.length} 项`)
    if (data.errors?.length) ElMessage.warning(data.errors.slice(0, 5).join('；'))
    batchOpen.value = false
    await browse(path.value)
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    renaming.value = false
  }
}

function joinPath(parent: string, name: string) {
  return `${parent.replace(/\/+$/, '')}/${name}`.replace(/\/+/g, '/')
}

async function mkdir() {
  try {
    const { value } = await ElMessageBox.prompt('新目录名称', '新建目录', {
      confirmButtonText: '创建',
      cancelButtonText: '取消',
    })
    if (!value) return
    await api.post(`/storages/${storageId.value}/mkdir`, { path: joinPath(path.value, value) })
    ElMessage.success('目录已创建')
    await browse(path.value)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function renameSelected() {
  if (!selected.value) return ElMessage.warning('请先选择一个文件或目录')
  try {
    const { value } = await ElMessageBox.prompt('新名称', '重命名', {
      inputValue: selected.value.name,
      confirmButtonText: '重命名',
      cancelButtonText: '取消',
    })
    if (!value || value === selected.value.name) return
    await api.post(`/storages/${storageId.value}/rename`, {
      path: selected.value.path,
      new_name: value,
    })
    ElMessage.success('已重命名')
    await browse(path.value)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function moveSelected() {
  if (!selected.value) return ElMessage.warning('请先选择一个文件或目录')
  try {
    const { value } = await ElMessageBox.prompt('目标目录路径', '移动', {
      inputValue: path.value,
      confirmButtonText: '移动',
      cancelButtonText: '取消',
    })
    if (!value) return
    await api.post(`/storages/${storageId.value}/move`, {
      path: selected.value.path,
      destination: value,
    })
    ElMessage.success('已移动')
    await browse(path.value)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function removeSelected() {
  if (!selected.value) return ElMessage.warning('请先选择一个文件或目录')
  try {
    await ElMessageBox.confirm(`确认删除「${selected.value.name}」？`, '删除', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
    await api.post(`/storages/${storageId.value}/remove`, { path: selected.value.path })
    ElMessage.success('已删除')
    await browse(path.value)
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

async function copyLink() {
  if (!selected.value) return ElMessage.warning('请先选择一个文件')
  try {
    const { data } = await api.get(`/storages/${storageId.value}/link`, {
      params: { path: selected.value.path },
    })
    await navigator.clipboard.writeText(data.url)
    ElMessage.success('直链已复制')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function previewSelected() {
  await downloadSelected()
}

async function downloadSelected() {
  if (!selected.value) return ElMessage.warning('请先选择一个文件')
  try {
    const { data } = await api.get(`/storages/${storageId.value}/link`, {
      params: { path: selected.value.path },
    })
    window.open(data.url, '_blank')
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

function createTaskHere() {
  if (!storageId.value) return
  router.push({ path: '/tasks', query: { storage: String(storageId.value), path: path.value } })
}

function goPage(value: number) {
  page.value = value
  browse(path.value)
}

function goUp() {
  if (path.value === '/') return
  const parent = path.value.replace(/\/[^/]+\/?$/, '') || '/'
  page.value = 1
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
  page.value = 1
  browse('/')
})

onMounted(async () => {
  const query = Number(route.query.storage)
  await loadStorages()
  if (query) storageId.value = query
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
        <el-button @click="mkdir">
          <el-icon style="margin-right: 6px"><FolderAdd /></el-icon>
          新建目录
        </el-button>
        <el-button :disabled="!selectedMany.length" @click="batchOpen = true">
          批量命名
        </el-button>
        <el-button :disabled="!selected" @click="renameSelected">
          <el-icon style="margin-right: 6px"><Edit /></el-icon>
          重命名
        </el-button>
        <el-button :disabled="!selected" @click="moveSelected">移动</el-button>
        <el-button type="danger" plain :disabled="!selected" @click="removeSelected">
          <el-icon style="margin-right: 6px"><Delete /></el-icon>
          删除
        </el-button>
        <el-button :disabled="!selected" @click="copyLink">
          <el-icon style="margin-right: 6px"><Link /></el-icon>
          复制直链
        </el-button>
        <el-button :disabled="!selected" @click="previewSelected">
          预览
        </el-button>
        <el-button :disabled="!selected" @click="downloadSelected">
          <el-icon style="margin-right: 6px"><Download /></el-icon>
          下载
        </el-button>
        <el-button type="primary" @click="createTaskHere">
          <el-icon style="margin-right: 6px"><Plus /></el-icon>
          从此处建任务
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

    <el-table
      v-loading="loading"
      :data="filtered"
      style="width: 100%"
      @row-dblclick="enter"
      @selection-change="onSelectionChange"
    >
      <el-table-column type="selection" width="42" />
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

    <el-dialog v-model="batchOpen" title="批量命名" width="560px">
      <el-form label-position="top">
        <el-form-item label="模式">
          <el-radio-group v-model="renameMode">
            <el-radio-button value="regex">正则替换</el-radio-button>
            <el-radio-button value="template">模板</el-radio-button>
            <el-radio-button value="sequence">顺序编号</el-radio-button>
          </el-radio-group>
        </el-form-item>

        <template v-if="renameMode === 'regex'">
          <el-form-item label="匹配正则">
            <el-input v-model="pattern" placeholder="例如 EP(\d+)" />
          </el-form-item>
          <el-form-item label="替换为">
            <el-input v-model="replacement" placeholder="例如 E$1" />
          </el-form-item>
        </template>

        <template v-else-if="renameMode === 'template'">
          <el-form-item label="命名模板">
            <el-input v-model="template" placeholder="{name}.{ext}" />
            <div class="hint">支持 {name}（去扩展名）与 {ext}（扩展名，不含点）</div>
          </el-form-item>
        </template>

        <template v-else>
          <el-form-item label="前缀">
            <el-input v-model="prefix" placeholder="S01E" />
          </el-form-item>
          <el-form-item label="后缀">
            <el-input v-model="suffix" placeholder="例如 .mp4（可留空）" />
          </el-form-item>
          <el-form-item label="起始编号 / 补位">
            <div class="inline-row">
              <el-input-number v-model="start" :min="0" controls-position="right" />
              <el-input-number v-model="padding" :min="1" :max="6" controls-position="right" />
            </div>
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="batchOpen = false">取消</el-button>
        <el-button type="primary" :loading="renaming" @click="batchRename">执行</el-button>
      </template>
    </el-dialog>

    <div class="pager">
      <el-pagination
        v-model:current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="goPage"
      />
    </div>

    <div class="hint" style="margin-top: 8px">
      双击文件夹进入；勾选后可重命名/移动/删除/复制直链；「从此处建任务」会把当前路径带回任务表单。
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

.inline-row {
  display: flex;
  gap: 10px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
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
