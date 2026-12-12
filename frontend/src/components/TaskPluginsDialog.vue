<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { api, errorMessage } from '../api'
import { PLUGIN_FIELDS, defaultConfig } from '../plugin-schema'

interface PluginItem {
  key: string
  name: string
  description: string
  enabled: boolean
  config: Record<string, any>
}

interface OverrideState {
  override: boolean
  enabled: boolean
  config: Record<string, any>
}

const props = defineProps<{
  modelValue: boolean
  value: Record<string, any>
}>()

const emit = defineEmits<{
  (event: 'update:modelValue', value: boolean): void
  (event: 'save', value: Record<string, any>): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const plugins = ref<PluginItem[]>([])
const states = reactive<Record<string, OverrideState>>({})
const loading = ref(false)

function fieldsOf(key: string) {
  return PLUGIN_FIELDS[key] || []
}

async function open() {
  loading.value = true
  try {
    const { data } = await api.get('/plugins')
    plugins.value = data
    for (const item of data as PluginItem[]) {
      const override = props.value?.[item.key]
      const overrideEnabled = Boolean(override && typeof override === 'object')
      Object.assign(states, {
        [item.key]: {
          override: overrideEnabled,
          enabled: overrideEnabled ? Boolean(override.enabled) : item.enabled,
          config: {
            ...defaultConfig(item.key),
            ...(item.config || {}),
            ...(overrideEnabled && override.config ? override.config : {}),
          },
        },
      })
    }
  } catch (error) {
    ElMessage.error(errorMessage(error))
  } finally {
    loading.value = false
  }
}

function save() {
  const payload: Record<string, any> = {}
  for (const item of plugins.value) {
    const state = states[item.key]
    if (!state?.override) continue
    const config: Record<string, any> = {}
    for (const field of fieldsOf(item.key)) {
      const value = state.config[field.key]
      if (field.type === 'number') {
        if (value !== undefined && value !== null && value !== '') config[field.key] = Number(value)
      } else {
        config[field.key] = value
      }
    }
    payload[item.key] = { enabled: state.enabled, config }
  }
  emit('save', payload)
  visible.value = false
  ElMessage.success('任务插件覆盖已更新，保存任务后生效')
}

watch(
  () => props.modelValue,
  (opened) => {
    if (opened) open()
  },
)
</script>

<template>
  <el-dialog v-model="visible" title="任务插件覆盖" width="760px" top="6vh" destroy-on-close>
    <div class="info-banner">
      不勾选「覆盖」时使用全局插件配置；勾选后仅对本任务生效，保存任务后写入。
    </div>

    <div v-loading="loading" class="plugin-list">
      <template v-for="item in plugins" :key="item.key">
      <div v-if="states[item.key]" class="plugin-row">
        <div class="plugin-row-head">
          <div>
            <div class="plugin-name">{{ item.name }}</div>
            <div class="hint">{{ item.description }}</div>
          </div>
          <div class="plugin-actions">
            <el-tag size="small" effect="plain" :type="item.enabled ? 'success' : 'info'">
              全局{{ item.enabled ? '启用' : '停用' }}
            </el-tag>
            <el-switch v-model="states[item.key].override" active-text="覆盖" />
          </div>
        </div>

        <div v-if="states[item.key]?.override" class="plugin-body">
          <div class="override-enabled">
            <span>本任务启用</span>
            <el-switch v-model="states[item.key].enabled" />
          </div>

          <el-form label-position="top">
            <el-form-item v-for="field in fieldsOf(item.key)" :key="field.key" :label="field.label">
              <el-input
                v-if="field.type === 'text'"
                v-model="states[item.key].config[field.key]"
                :placeholder="field.placeholder"
              />
              <el-input
                v-else-if="field.type === 'textarea'"
                v-model="states[item.key].config[field.key]"
                type="textarea"
                :rows="3"
                :placeholder="field.placeholder"
              />
              <el-input-number
                v-else-if="field.type === 'number'"
                v-model="states[item.key].config[field.key]"
                controls-position="right"
                :min="0"
              />
              <el-switch v-else-if="field.type === 'switch'" v-model="states[item.key].config[field.key]" />
              <el-select
                v-else-if="field.type === 'select'"
                v-model="states[item.key].config[field.key]"
                style="width: 100%"
              >
                <el-option v-for="option in field.options" :key="option.value" :label="option.label" :value="option.value" />
              </el-select>
              <div v-if="field.hint" class="hint">{{ field.hint }}</div>
            </el-form-item>
          </el-form>
        </div>
      </div>
      </template>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" @click="save">应用</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.plugin-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.plugin-row {
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 8px;
}

.plugin-row-head {
  display: flex;
  justify-content: space-between;
  gap: 14px;
}

.plugin-name {
  font-weight: 600;
}

.plugin-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}

.plugin-body {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--border);
}

.override-enabled {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  font-size: 13px;
}
</style>
