export interface PluginField {
  key: string
  label: string
  type: 'text' | 'textarea' | 'number' | 'switch' | 'select'
  placeholder?: string
  hint?: string
  options?: Array<{ label: string; value: string }>
}

export const PLUGIN_FIELDS: Record<string, PluginField[]> = {
  content_replace: [
    { key: 'find', label: '查找文本', type: 'text', placeholder: '例如 http://192.168.1.10:5000' },
    { key: 'replace', label: '替换为', type: 'text', placeholder: '例如 https://new.example.com' },
  ],
  custom_name: [
    {
      key: 'template',
      label: '文件名模板',
      type: 'text',
      placeholder: '{name}.{ext}.strm',
      hint: '支持 {name}（去扩展名）与 {ext}（原扩展名）；默认 {name}.strm',
    },
  ],
  illegal_name: [
    {
      key: 'truncate',
      label: '超长名截断字节数',
      type: 'number',
      hint: '默认 230，仅影响本地生成的文件名，不改远端',
    },
  ],
  keyword_filter: [
    { key: 'keywords', label: '关键词', type: 'textarea', placeholder: '广告,QQ群,预告（逗号或换行分隔）' },
    {
      key: 'mode',
      label: '模式',
      type: 'select',
      options: [
        { label: '排除匹配项', value: 'exclude' },
        { label: '只保留匹配项', value: 'include' },
      ],
    },
    { key: 'regex', label: '按正则匹配', type: 'switch' },
  ],
  scan_filter: [
    { key: 'media_extensions', label: '媒体后缀覆盖', type: 'text', placeholder: 'mp4,mkv,mov（留空继承全局）' },
    { key: 'copy_extensions', label: '复制后缀覆盖', type: 'text', placeholder: 'nfo,jpg,srt（留空继承全局）' },
    { key: 'size_threshold_mb', label: '大小阈值覆盖（MB）', type: 'number', hint: '留空继承全局' },
  ],
  request_delay: [
    { key: 'min', label: '最小间隔（秒）', type: 'number' },
    { key: 'max', label: '最大间隔（秒）', type: 'number' },
  ],
  iso_compat: [],
}

export function defaultConfig(key: string): Record<string, any> {
  switch (key) {
    case 'content_replace':
      return { find: '', replace: '' }
    case 'custom_name':
      return { template: '{name}.strm' }
    case 'illegal_name':
      return { truncate: 230 }
    case 'keyword_filter':
      return { keywords: '', mode: 'exclude', regex: false }
    case 'scan_filter':
      return { media_extensions: '', copy_extensions: '', size_threshold_mb: undefined }
    case 'request_delay':
      return { min: 1, max: 3 }
    default:
      return {}
  }
}

export function pluginSummary(key: string, config: Record<string, any>, enabled = true): string {
  if (!enabled) return '未启用'
  config = config || {}
  if (key === 'content_replace') {
    return config.find ? `${config.find} → ${config.replace || '（空）'}` : '未配置（启用后需填查找文本）'
  }
  if (key === 'keyword_filter') {
    return config.keywords
      ? `${config.mode === 'include' ? '只保留' : '排除'}：${String(config.keywords).slice(0, 24)}`
      : '未配置（启用后需填关键词）'
  }
  if (key === 'custom_name') {
    return config.template || '默认 {name}.strm'
  }
  if (key === 'illegal_name') {
    return `截断 ${config.truncate || 230} 字节`
  }
  if (key === 'request_delay') {
    return `${config.min ?? 1}~${config.max ?? 3} 秒`
  }
  if (key === 'scan_filter') {
    const parts = [config.media_extensions, config.copy_extensions].filter(Boolean)
    if (config.size_threshold_mb !== undefined && config.size_threshold_mb !== null) {
      parts.push(`≥${config.size_threshold_mb}MB`)
    }
    return parts.length ? parts.join(' / ') : '继承全局扫描设置'
  }
  return '已启用'
}
