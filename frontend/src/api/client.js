import axios from 'axios'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

// Credentials are stored in sessionStorage so they persist for the browser session
// but are cleared when the tab is closed.
export function setCredentials(username, password) {
    sessionStorage.setItem('auth_user', username)
    sessionStorage.setItem('auth_pass', password)
}

export function clearCredentials() {
    sessionStorage.removeItem('auth_user')
    sessionStorage.removeItem('auth_pass')
    sessionStorage.removeItem('auth_role')
}

export function hasCredentials() {
    return !!sessionStorage.getItem('auth_user')
}

export function setRole(role) {
    sessionStorage.setItem('auth_role', role)
}

export function getRole() {
    return sessionStorage.getItem('auth_role') || 'admin'
}

export function isReadOnly() {
    return getRole() === 'director'
}

function getAuthHeader() {
    const user = sessionStorage.getItem('auth_user') || ''
    const pass = sessionStorage.getItem('auth_pass') || ''
    return { Authorization: `Basic ${btoa(`${user}:${pass}`)}` }
}

const api = axios.create({ baseURL: BASE_URL, timeout: 60000 })

export function getApiError(err, fallback) {
    const detail = err?.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (detail?.message) return detail.message
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg
    if (!err?.response) return 'Cannot reach server. Check your connection and try again.'
    return fallback
}

api.interceptors.request.use((config) => {
    config.headers = { ...config.headers, ...getAuthHeader() }
    // Dashboard/list data must never come from a browser/proxy cache
    // after a mutation; stale counts were seen until manual reload.
    if ((config.method || 'get').toLowerCase() === 'get') {
        config.headers['Cache-Control'] = 'no-cache'
        config.params = { ...(config.params || {}), _t: Date.now() }
    }
    return config
})

api.interceptors.response.use(
    (res) => res,
    (err) => {
        if (err.response?.status === 401) {
            clearCredentials()
            // Don't reload: a reload wipes the login page's "Invalid credentials"
            // message before the user can see it. Just send the user to /login
            // (unless they are already there, so the login form can show its error).
            if (window.location.pathname !== '/login') {
                window.location.href = '/login'
            }
        }
        return Promise.reject(err)
    }
)

// Students
export const getStudents = (params) => api.get('/students', { params })
export const getStudent = (id) => api.get(`/students/${id}`)
export const registerStudent = (data) => api.post('/students', data)
export const scheduleTest = (id, data) => api.patch(`/students/${id}/schedule-test`, data)
export const enterScore = (id, data) => api.patch(`/students/${id}/enter-score`, data)
export const decide = (id, data) => api.patch(`/students/${id}/decide`, data)
export const confirmJoining = (id, data) => api.patch(`/students/${id}/confirm-joining`, data)
export const saveBatchFees = (data) => api.post('/fees/batch-save', data)

// Criteria
export const getCriteria = () => api.get('/criteria')
export const createCriterion = (data) => api.post('/criteria', data)
export const updateCriterion = (id, data) => api.put(`/criteria/${id}`, data)
export const deleteCriterion = (id) => api.delete(`/criteria/${id}`)

// Dashboard
export const getDashboardStats = () => api.get('/dashboard/stats')

// Daily slips
export const recordDailySlipPrint = (data) => api.post('/fees/daily-slips/record-print', data)
export const getDailySlips = (date) => api.get('/fees/daily-slips', { params: date ? { date } : {} })

// Export
export const exportCSV = () => {
    return api.get('/students/export/csv', { responseType: 'blob' })
}

export default api
