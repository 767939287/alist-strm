<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { MagicStick, SetUp } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'

interface PluginItem {
  key: string
  name: string
  version: string
  description: string
  scope: string
  enabled: boolean
  config: Record<string, any>
}

const plugins = ref<PluginItem[]>([])
const loading = ref(false)
const dialogVisible = ref(false)
const editingKey = ref('')
const editingName = ref('')
const configText = ref('{}')
const enabled = ref(false)
const saving = ref(false)

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/plugins')
    plugins.value = data
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function openSettings(item: PluginItem) {
  editingKey.value = item.key
  editingName.value = item.name
  enabled.value = item.enabled
  configText.value = JSON.stringify(item.config || {}, null, 2)
  dialogVisible.value = true
}

async function saveSettings() {
  let parsed: Record<string, unknown>
  try {
    parsed = JSON.parse(configText.value || '{}')
  } catch {
    ElMessage.error('配置不是合法 JSON')
    return
  }
  saving.value = true
  try {
    await api.put(`/plugins/${editingKey.value}`, { enabled: enabled.value, config: parsed })
    ElMessage.success('插件配置已保存')
    dialogVisible.value = false
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

async function toggle(item: PluginItem, enabledValue: boolean) {
  try {
    await api.put(`/plugins/${item.key}`, { enabled: enabledValue, config: item.config || {} })
    item.enabled = enabledValue
    ElMessage.success(enabledValue ? `已启用 ${item.name}` : `已停用 ${item.name}`)
  } catch (error) {
    ElMessage.error(errorMessage(error))
    await load()
  }
}

onMounted(load)
</script>

<template>
  <section class="surface-card">
    <div class="page-head">
      <div>
        <h2 class="page-title">插件管理</h2>
        <div class="hint">此处总开关作用于全局，也可在任务中单独配置</div>
      </div>
    </div>

    <div v-loading="loading" class="plugin-grid">
      <article v-for="item in plugins" :key="item.key" class="plugin-card">
        <header class="plugin-head">
          <div class="plugin-title">
            <el-icon><MagicStick /></el-icon>
            <span>{{ item.name }}</span>
            <span class="plugin-version">v{{ item.version }}</span>
          </div>
          <el-switch :model-value="item.enabled" @change="(value) => toggle(item, Boolean(value))" />
        </header>
        <p class="plugin-desc">{{ item.description }}</p>
        <footer class="plugin-foot">
          <el-button size="small" plain @click="openSettings(item)">
            <el-icon style="margin-right: 4px"><SetUp /></el-icon>
            设置
          </el-button>
        </footer>
      </article>
    </div>
  </section>

  <el-dialog v-model="dialogVisible" :title="`插件设置 - ${editingName}`" width="620px" destroy-on-close>
    <div class="info-banner">
      配置以 JSON 保存，常用的键会在下方提示；任务级覆盖可在「编辑任务 → 任务插件配置」里填写。
    </div>
    <el-form label-position="top">
      <el-form-item label="启用">
        <el-switch v-model="enabled" />
      </el-form-item>
      <el-form-item label="配置 JSON">
        <el-input v-model="configText" type="textarea" :rows="10" spellcheck="false" />
      </el-form-item>
      <div class="hint">
        常用键：content_replace = {find, replace}；keyword_filter = {keywords, mode, regex}；
        custom_name = {template}；scan_filter = {media_extensions, copy_extensions, size_threshold_mb}；
        request_delay = {min, max}。
      </div>
    </el-form>
    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveSettings">保存</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.plugin-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 16px;
}

.plugin-card {
  display: flex;
  flex-direction: column;
  min-height: 180px;
  padding: 18px;
  border: 1px solid var(--border);
  border-radius: 8px;
}

.plugin-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.plugin-title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}

.plugin-version {
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.plugin-desc {
  flex: 1;
  margin: 14px 0;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}

.plugin-foot {
  display: flex;
  justify-content: flex-end;
}
</style>
