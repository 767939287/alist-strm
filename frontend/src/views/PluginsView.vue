<script setup lang="ts">
import { onMounted, ref } from 'vue'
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

async function toggle(item: PluginItem, enabled: boolean) {
  try {
    await api.put(`/plugins/${item.key}`, { enabled, config: item.config || {} })
    item.enabled = enabled
    ElMessage.success(enabled ? `已启用 ${item.name}` : `已停用 ${item.name}`)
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
          <el-button size="small" plain disabled>
            <el-icon style="margin-right: 4px"><SetUp /></el-icon>
            设置
          </el-button>
        </footer>
      </article>
    </div>
  </section>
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
