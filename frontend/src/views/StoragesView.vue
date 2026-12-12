<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Coin, Delete, Edit, Link, Plus } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface StorageRow {
  id: number
  name: string
  driver: string
  config: Record<string, any>
  enabled: boolean
}

const storages = ref<StorageRow[]>([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<number | null>(null)

const form = reactive({
  name: '',
  driver: 'openlist',
  url: '',
  token: '',
  refresh: false,
  replace_base: '',
  enabled: true,
  username: '',
  password: '',
  root: '',
})

const dialogTitle = computed(() => (editingId.value ? '编辑存储' : '添加存储'))

const driverLabels: Record<string, string> = {
  openlist: 'OpenList / AList',
  webdav: 'WebDAV',
  local: '本地文件系统',
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/storages')
    storages.value = data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function resetForm() {
  form.name = ''
  form.driver = 'openlist'
  form.url = ''
  form.token = ''
  form.refresh = false
  form.replace_base = ''
  form.enabled = true
  form.username = ''
  form.password = ''
  form.root = ''
}

function openCreate() {
  editingId.value = null
  resetForm()
  dialogVisible.value = true
}

function openEdit(row: StorageRow) {
  editingId.value = row.id
  form.name = row.name
  form.driver = row.driver
  form.url = row.config?.url || ''
  form.token = row.config?.token || ''
  form.refresh = Boolean(row.config?.refresh)
  form.replace_base = row.config?.replace_base || ''
  form.enabled = row.enabled
  form.username = row.config?.username || ''
  form.password = row.config?.password || ''
  form.root = row.config?.root || ''
  dialogVisible.value = true
}

function buildConfig() {
  if (form.driver === 'openlist') {
    return {
      url: form.url.trim(),
      token: form.token,
      refresh: form.refresh,
      replace_base: form.replace_base.trim(),
    }
  }
  if (form.driver === 'webdav') {
    return {
      url: form.url.trim(),
      username: form.username,
      password: form.password,
    }
  }
  return { root: form.root.trim() }
}

async function save() {
  if (!form.name.trim()) return ElMessage.warning('请输入存储名称')
  if (form.driver !== 'local' && !form.url.trim()) return ElMessage.warning('请输入地址')

  const payload = {
    name: form.name.trim(),
    driver: form.driver,
    config: buildConfig(),
    enabled: form.enabled,
  }

  saving.value = true
  try {
    if (editingId.value) {
      await api.put(`/storages/${editingId.value}`, payload)
      ElMessage.success('存储已更新')
    } else {
      await api.post('/storages', payload)
      ElMessage.success('存储已添加')
    }
    dialogVisible.value = false
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

async function testStorage(row: StorageRow) {
  try {
    await api.post(`/storages/${row.id}/test`)
    ElMessage.success('连接成功')
  } catch (error) {
    ElMessage.info(errorMessage(error))
  }
}

async function removeStorage(row: StorageRow) {
  try {
    await ElMessageBox.confirm(`确认删除存储「${row.name}」吗？关联任务也会被删除。`, '删除存储', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
    await api.delete(`/storages/${row.id}`)
    ElMessage.success('存储已删除')
    await load()
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(errorMessage(error))
  }
}

function addressOf(row: StorageRow) {
  return row.config?.url || row.config?.root || '-'
}

onMounted(load)
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <h2 class="page-title">存储管理</h2>
      <div class="head-actions">
        <el-button type="primary" @click="openCreate">
          <el-icon style="margin-right: 6px"><Plus /></el-icon>
          添加存储
        </el-button>
      </div>
    </div>

    <el-table v-loading="loading" :data="storages" style="width: 100%">
      <el-table-column prop="name" label="存储名" min-width="160" />
      <el-table-column label="驱动" min-width="160">
        <template #default="{ row }">
          <el-tag size="small" effect="plain">{{ driverLabels[row.driver] || row.driver }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="地址" min-width="280" show-overflow-tooltip>
        <template #default="{ row }">{{ addressOf(row) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="160" align="center">
        <template #default="{ row }">
          <el-button circle plain size="small" title="编辑" @click="openEdit(row)">
            <el-icon><Edit /></el-icon>
          </el-button>
          <el-button circle plain type="primary" size="small" title="测试连接" @click="testStorage(row)">
            <el-icon><Link /></el-icon>
          </el-button>
          <el-button circle plain type="danger" size="small" title="删除" @click="removeStorage(row)">
            <el-icon><Delete /></el-icon>
          </el-button>
        </template>
      </el-table-column>

      <template #empty>
        <div class="empty-state">
          <el-icon :size="28"><Coin /></el-icon>
          <p>还没有存储</p>
          <el-button type="primary" plain @click="openCreate">添加第一个存储</el-button>
        </div>
      </template>
    </el-table>
  </section>

  <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px" destroy-on-close>
    <el-form label-position="top">
      <el-form-item label="存储名称">
        <el-input v-model="form.name" placeholder="自定义，存储名称用于任务引用，请勿重复" maxlength="64" />
      </el-form-item>

      <el-form-item label="驱动">
        <el-select v-model="form.driver" style="width: 100%">
          <el-option label="OpenList / AList" value="openlist" />
          <el-option label="WebDAV" value="webdav" />
          <el-option label="本地文件系统" value="local" />
        </el-select>
      </el-form-item>

      <template v-if="form.driver === 'openlist'">
        <div class="info-banner">使用 OpenList / Alist v3 API 访问</div>
        <el-form-item label="OpenList 地址">
          <el-input v-model="form.url" placeholder="http://192.168.1.10:5244" />
        </el-form-item>
        <el-form-item label="Token">
          <el-input v-model="form.token" placeholder="在 OpenList 管理后台 - 设置 - 其他 - 令牌 获取" show-password />
          <div class="hint">直接使用令牌原样请求，不加 Bearer 前缀；编辑时显示 *** 表示保持原值</div>
        </el-form-item>
        <el-form-item>
          <div class="switch-row">
            <el-switch v-model="form.refresh" />
            <div>
              <div>强制刷新目录</div>
              <div class="hint">使 OpenList 向网盘请求最新列表；大合集目录注意风控</div>
            </div>
          </div>
        </el-form-item>
        <el-form-item label="替换 STRM 地址（可选）">
          <el-input v-model="form.replace_base" placeholder="将生成 STRM 中的 OpenList 地址替换为此地址" />
        </el-form-item>
      </template>

      <template v-else-if="form.driver === 'webdav'">
        <el-form-item label="WebDAV 地址">
          <el-input v-model="form.url" placeholder="http://192.168.1.10:5244/dav" />
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="form.username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password />
        </el-form-item>
      </template>

      <template v-else>
        <el-form-item label="本地根路径">
          <el-input v-model="form.root" placeholder="/volume1/video" />
        </el-form-item>
      </template>
    </el-form>

    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.switch-row {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  line-height: 1.6;
}

.switch-row .el-switch {
  margin-top: 2px;
}

.empty-state {
  padding: 32px 0;
  color: var(--muted);
  text-align: center;
}

.empty-state p {
  margin: 8px 0 12px;
}
</style>
