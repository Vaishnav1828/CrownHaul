import { orderDetailsPath } from '../orderHistory'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

async function request(path, options = {}) {
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      headers: { 'Content-Type': 'application/json', ...options.headers },
      ...options,
    })
    const body = await response.json().catch(() => ({}))
    if (!response.ok) {
      throw new Error(body.detail || `Request failed with status ${response.status}`)
    }
    return body
  } catch (error) {
    if (error instanceof Error) throw error
    throw new Error('The CrownHaul API is unavailable. Please try again.')
  }
}

export const api = {
  health: () => request('/api/health'),
  locations: () => request('/api/locations'),
  products: ({ search = '', category = '', page = 1, pageSize = 12 } = {}) => {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (search) params.set('search', search)
    if (category) params.set('category', category)
    return request(`/api/products?${params}`)
  },
  product: (productId) => request(`/api/products/${productId}`),
  vendors: (productId) => request(`/api/products/${productId}/vendors`),
  recommend: (payload) => request('/api/fulfillment/recommend', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  planMultiItem: (payload) => request('/api/fulfillment/multi-item', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  placeOrder: (payload) => request('/api/orders', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  placeMultiOrder: (payload) => request('/api/orders/multi-item', {
    method: 'POST', body: JSON.stringify(payload),
  }),
  order: (orderId, userId) => request(orderDetailsPath(orderId, userId)),
  userOrders: (userId) => request(`/api/users/${userId}/orders`),
}
