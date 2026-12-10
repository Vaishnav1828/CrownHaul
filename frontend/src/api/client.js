const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

let authToken = null
let onUnauthorized = () => {}

// The app sets these after login/logout; every request then carries the token.
export function setAuthToken(token) { authToken = token }
export function setUnauthorizedHandler(handler) { onUnauthorized = handler }

async function request(path, options = {}) {
  try {
    const headers = { 'Content-Type': 'application/json', ...options.headers }
    if (authToken) headers.Authorization = `Bearer ${authToken}`
    const response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers })
    const body = response.status === 204 ? {} : await response.json().catch(() => ({}))
    if (!response.ok) {
      if (response.status === 401 && authToken) onUnauthorized()
      throw new Error(body.detail || `Request failed with status ${response.status}`)
    }
    return body
  } catch (error) {
    if (error instanceof Error) throw error
    throw new Error('The CrownHaul API is unavailable. Please try again.')
  }
}

const post = (path, payload) => request(path, { method: 'POST', body: JSON.stringify(payload ?? {}) })

export const api = {
  health: () => request('/api/health'),
  locations: () => request('/api/locations'),
  network: () => request('/api/network'),
  categories: () => request('/api/categories'),
  login: (email, password) => post('/api/auth/login', { email, password }),
  me: () => request('/api/me'),
  products: ({ search = '', category = '', page = 1, pageSize = 12 } = {}) => {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (search) params.set('search', search)
    if (category) params.set('category', category)
    return request(`/api/products?${params}`)
  },
  product: (productId) => request(`/api/products/${productId}`),
  vendors: (productId) => request(`/api/products/${productId}/vendors`),
  recommend: (payload) => post('/api/fulfillment/recommend', payload),
  planMultiItem: (payload) => post('/api/fulfillment/multi-item', payload),
  placeOrder: (payload) => post('/api/orders', payload),
  placeMultiOrder: (payload) => post('/api/orders/multi-item', payload),
  order: (orderId) => request(`/api/orders/${Number(orderId)}`),
  myOrders: () => request('/api/me/orders'),
  vendorDashboard: () => request('/api/vendor/dashboard'),
  vendorShipmentStatus: (shipmentId, status) => post(`/api/vendor/shipments/${shipmentId}/status`, { status }),
  vendorRestock: (inventoryId, quantity) => post(`/api/vendor/inventory/${inventoryId}/restock`, { quantity }),
  adminMonthlyRevenue: () => request('/api/admin/monthly-revenue'),
  adminVendorPerformance: () => request('/api/admin/vendor-performance'),
  adminInventory: (status) => request(`/api/admin/inventory-status${status ? `?status=${status}` : ''}`),
  adminReorders: () => request('/api/admin/reorder-requests'),
  adminRefreshReports: () => post('/api/admin/reports/refresh'),
}
