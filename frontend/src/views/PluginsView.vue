<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { MagicStick, SetUp } from '@element-plus/icons-vue'
import { api, errorMessage } from '../api'
import { PLUGIN_FIELDS, defaultConfig, pluginSummary } from '../plugin-schema'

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
const editingDesc = ref('')
const enabled = ref(false)
const config = reactive<Record<string, any>>({})
const extraJson = ref('{}')
const saving = ref(false)

const fields = computed(() => PLUGIN_FIELDS[editingKey.value] || [])
const hasSchema = computed(() => editingKey.value in PLUGIN_FIELDS)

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
  editingDesc.value = item.description
  enabled.value = item.enabled
  Object.keys(config).forEach((key) => delete config[key])
  Object.assign(config, defaultConfig(item.key), item.config || {})
  extraJson.value = JSON.stringify(item.config || {}, null, 2)
  dialogVisible.value = true
}

async function saveSettings() {
  let payload: Record<string, any>
  if (hasSchema.value) {
    payload = {}
    for (const field of fields.value) {
      const value = config[field.key]
      if (field.type === 'number') {
        if (value !== undefined && value !== null && value !== '') payload[field.key] = Number(value)
      } else if (field.type === 'switch') {
        payload[field.key] = Boolean(value)
      } else if (value !== undefined && value !== null) {
        payload[field.key] = value
      }
    }
  } else {
    try {
      payload = JSON.parse(extraJson.value || '{}')
    } catch {
      ElMessage.error('配置不是合法 JSON')
      return
    }
  }

  saving.value = true
  try {
    await api.put(`/plugins/${editingKey.value}`, { enabled: enabled.value, config: payload })
    ElMessage.success('插件配置已保存')
    dialogVisible.value = false
    await load()
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    saving.value = false
  }
}

async function toggle(item: PluginItem, value: boolean) {
  try {
    await api.put(`/plugins/${item.key}`, { enabled: value, config: item.config || {} })
    item.enabled = value
    ElMessage.success(value ? `已启用 ${item.name}` : `已停用 ${item.name}`)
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
        <div class="hint">全局开关；任务编辑里可对单个任务覆盖（任务插件按钮）</div>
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
          <div class="plugin-state">
            <el-tag :type="item.enabled ? 'success' : 'info'" size="small" :effect="item.enabled ? 'dark' : 'plain'">
              {{ item.enabled ? '已启用' : '已停用' }}
            </el-tag>
            <el-switch
              :model-value="item.enabled"
              size="large"
              inline-prompt
              active-text="开"
              inactive-text="关"
              @change="(value) => toggle(item, Boolean(value))"
            />
          </div>
        </header>
        <p class="plugin-desc">{{ item.description }}</p>
        <div class="plugin-summary" :class="{ off: !item.enabled }">
          {{ pluginSummary(item.key, item.config, item.enabled) }}
        </div>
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
    <div class="info-banner">{{ editingDesc }}</div>

    <el-form label-position="top">
      <el-form-item label="启用">
        <el-switch v-model="enabled" />
      </el-form-item>

      <template v-if="hasSchema">
        <el-form-item v-for="field in fields" :key="field.key" :label="field.label">
          <el-input
            v-if="field.type === 'text'"
            v-model="config[field.key]"
            :placeholder="field.placeholder"
          />
          <el-input
            v-else-if="field.type === 'textarea'"
            v-model="config[field.key]"
            type="textarea"
            :rows="4"
            :placeholder="field.placeholder"
          />
          <el-input-number
            v-else-if="field.type === 'number'"
            v-model="config[field.key]"
            controls-position="right"
            :min="0"
          />
          <el-switch v-else-if="field.type === 'switch'" v-model="config[field.key]" />
          <el-select v-else-if="field.type === 'select'" v-model="config[field.key]" style="width: 100%">
            <el-option v-for="option in field.options" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
          <div v-if="field.hint" class="hint">{{ field.hint }}</div>
        </el-form-item>
      </template>

      <el-form-item v-else label="配置 JSON">
        <el-input v-model="extraJson" type="textarea" :rows="8" spellcheck="false" />
      </el-form-item>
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
  min-height: 190px;
  padding: 18px;
  border: none;
  border-radius: 8px;
  background: var(--license-bg);
  transition: background-color 0.2s ease;
}


.plugin-state {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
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
  margin: 12px 0 8px;
  color: var(--muted);
  font-size: 13px;
  line-height: 1.7;
}

.plugin-summary {
  margin-bottom: 10px;
  color: var(--text-secondary);
  font-size: 12px;
  word-break: break-all;
}

.plugin-summary.off {
  color: var(--muted);
}

.plugin-foot {
  display: flex;
  justify-content: flex-end;
}
</style>
