import axios from 'axios'

// ── axios instance ────────────────────────────────────────────
// In dev, Vite proxies /api to the backend. In production set VITE_API_URL
// to the backend origin (e.g. https://dif-api.onrender.com) when the API is
// hosted on a different domain from the frontend.
const API_ORIGIN = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

const api = axios.create({
  baseURL: `${API_ORIGIN}/api/v1`,
  timeout: 30000,
})

// ── request interceptor — attach JWT ─────────────────────────
api.interceptors.request.use(config => {
  const token =
    localStorage.getItem('token') ||
    sessionStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// ── response interceptor — auto logout on 401 ────────────────
api.interceptors.response.use(
  response => response,
  error => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      sessionStorage.removeItem('token')
      if (!window.location.pathname.includes('/login')) {
        window.location.href = '/login'
      }
    }
    // field errors arrive as [{ loc, msg }]; pages show `detail` as text
    const data = error.response?.data
    if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
      data.detail = data.detail.map(d => d.msg.replace(/^Value error, /, '')).join('. ')
    }
    return Promise.reject(error)
  }
)

// ── auth ──────────────────────────────────────────────────────
export const authApi = {
  signup:   (data) => api.post('/auth/signup', data),
  login:    (data) => api.post('/auth/login',  data),
  // the token is passed in because the caller removes it from storage right away
  logout:   (token) => api.post('/auth/logout', null, { headers: { Authorization: `Bearer ${token}` } }),
  me:       ()     => api.get('/auth/me'),
  updateMe: (data) => api.put('/auth/me', data),
  refresh:  (data) => api.post('/auth/refresh', data),
}

// ── business ──────────────────────────────────────────────────
export const businessApi = {
  get:        ()     => api.get('/business'),
  create:     (data) => api.post('/business', data),
  update:     (data) => api.put('/business',  data),
  changeType: (data) => api.post('/business/change-type', data),
  delete:     ()     => api.delete('/business'),
  roles:      ()     => api.get('/business/roles'),
}

// ── employees ─────────────────────────────────────────────────
export const employeeApi = {
  list:         (params)       => api.get('/employees', { params }),
  get:          (id)           => api.get(`/employees/${id}`),
  create:       (data)         => api.post('/employees', data),
  update:       (id, data)     => api.put(`/employees/${id}`, data),
  markInactive: (id)           => api.post(`/employees/${id}/inactive`),
  reactivate:   (id)           => api.post(`/employees/${id}/reactivate`),
  getNotes:     (id)           => api.get(`/employees/${id}/notes`),
  addNote:      (id, data)     => api.post(`/employees/${id}/notes`, data),
  deleteNote:   (id, noteId)   => api.delete(`/employees/${id}/notes/${noteId}`),
  decisions:    (id)           => api.get(`/employees/${id}/decisions`),
  addDecision:  (id, data)     => api.post(`/employees/${id}/decisions`, data),
  report:       (id)           => api.get(`/employees/${id}/report.pdf`, { responseType: 'blob' }),
}

// ── upload ────────────────────────────────────────────────────
export const uploadApi = {
  upload: (formData) =>
    api.post('/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }),
  template: (month, year) =>
    api.get('/upload/template', {
      params: { month, year },
      responseType: 'blob',
    }),
  history: () => api.get('/upload/history'),
}

// ── analytics ─────────────────────────────────────────────────
export const analyticsApi = {
  dashboard:          ()    => api.get('/analytics/dashboard'),
  employeeHistory:    (id)  => api.get(`/analytics/employee/${id}/history`),
  suggestionsSummary: ()    => api.get('/analytics/suggestions-summary'),
  team:               ()    => api.get('/analytics/team'),
  decisions:          (limit = 50) => api.get('/analytics/decisions', { params: { limit } }),
}

// ── helpers ───────────────────────────────────────────────────
export function saveBlob(blob, filename) {
  const url = window.URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.URL.revokeObjectURL(url)
}

export default api