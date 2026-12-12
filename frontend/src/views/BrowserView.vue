<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { FolderOpened, Refresh, Search } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface StorageRow {
  id: number
  name: string
  driver: string
}

const storages = ref<StorageRow[]>([])
const storageId = ref<number | undefined>(undefined)
const path = ref('/')
const keyword = ref('')
const loading = ref(false)

async function loadStorages() {
  try {
    const { data } = await api.get('/storages')
    storages.value = data
    if (!storageId.value && data.length) storageId.value = data[0].id
  } catch (error) {
    ElMessage.error(errorMessage(error))
  }
}

async function refresh() {
  if (!storageId.value) {
    ElMessage.warning('请先选择存储')
    return
  }
  loading.value = true
  try {
    await api.get(`/storages/${storageId.value}/browse`, { params: { path: path.value } })
  } catch (error) {
    ElMessage.info(errorMessage(error))
  } finally {
    loading.value = false
  }
}

watch(storageId, () => {
  path.value = '/'
})

onMounted(loadStorages)
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <h2 class="page-title">存储浏览</h2>
    </div>

    <div class="toolbar">
      <el-select v-model="storageId" placeholder="选择存储" style="width: 180px">
        <el-option v-for="item in storages" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-input v-model="path" class="path-input" placeholder="/" @keyup.enter="refresh">
        <template #prefix><el-icon><FolderOpened /></el-icon></template>
      </el-input>
      <el-button :loading="loading" @click="refresh">
        <el-icon style="margin-right: 6px"><Refresh /></el-icon>
        刷新
      </el-button>
      <el-input v-model="keyword" placeholder="搜索当前目录..." clearable style="width: 220px">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
    </div>

    <div class="toolbar secondary">
      <el-button disabled>批量命名</el-button>
      <el-button disabled>影视识别</el-button>
      <el-button disabled>新建任务</el-button>
      <el-button disabled>新建目录</el-button>
    </div>

    <div class="info-banner" style="margin-top: 16px">
      目录浏览 API 将在 M1 提供；当前仅展示界面骨架。
    </div>

    <el-table :data="[]" style="width: 100%">
      <el-table-column prop="name" label="名称" />
      <el-table-column prop="size" label="大小" width="160" />
      <el-table-column prop="modified" label="修改时间" width="200" />
      <template #empty>
        <div class="empty-state">
          <el-icon :size="28"><FolderOpened /></el-icon>
          <p>选择存储后浏览远端目录</p>
        </div>
      </template>
    </el-table>
  </section>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.toolbar.secondary {
  margin-top: 12px;
}

.path-input {
  flex: 1;
  min-width: 220px;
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
