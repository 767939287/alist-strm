import axios from 'axios'

export const api = axios.create({
  baseURL: '/api',
  withCredentials: true,
  headers: { 'X-Requested-With': 'XMLHttpRequest' },
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.response?.status === 401) {
      // Notify the app so the Pinia auth state is reset; otherwise the router
      // guard would bounce /login back to a protected page forever.
      window.dispatchEvent(new Event('auth:expired'))
      if (!window.location.hash.startsWith('#/login')) {
        window.location.hash = '#/login'
      }
    }
    return Promise.reject(error)
  },
)

export function errorMessage(error: any): string {
  const detail = error?.response?.data?.detail
  if (Array.isArray(detail)) {
    return detail.map((item: any) => item?.msg || String(item)).join('；')
  }
  if (typeof detail === 'string') return detail
  if (error?.message) return error.message
  return '请求失败，请稍后重试'
}
