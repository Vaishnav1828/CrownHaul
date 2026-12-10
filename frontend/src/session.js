// Login session helpers (pure where possible, unit-tested).

const STORAGE_KEY = 'crownhaul.session'

// Browser storage can be unavailable or throw (private mode, sandboxed
// previews), so every access is guarded and the app still works in memory.
export function loadSession(storage = globalThis.localStorage) {
  try {
    const value = JSON.parse(storage?.getItem(STORAGE_KEY) || 'null')
    return value && value.token && value.user ? value : null
  } catch { return null }
}

export function saveSession(session, storage = globalThis.localStorage) {
  try { storage?.setItem(STORAGE_KEY, JSON.stringify(session)) } catch { /* memory only */ }
}

export function clearSession(storage = globalThis.localStorage) {
  try { storage?.removeItem(STORAGE_KEY) } catch { /* memory only */ }
}

export function navFor(role) {
  if (role === 'VENDOR') return [['vendor', 'Vendor dashboard']]
  if (role === 'ADMIN') return [['admin', 'Analytics'], ['catalog', 'Catalog']]
  return [['catalog', 'Catalog'], ['orders', 'My orders'], ['cart', 'Cart']]
}

export function homeFor(role) {
  return role === 'VENDOR' ? 'vendor' : role === 'ADMIN' ? 'admin' : 'home'
}

// Views each role may open; anything else falls back to the role's home.
const ALLOWED = {
  CUSTOMER: ['home', 'catalog', 'details', 'cart', 'checkout', 'orders', 'order', 'success', 'multi-success'],
  VENDOR: ['vendor'],
  ADMIN: ['admin', 'catalog', 'details', 'order'],
  GUEST: ['home', 'catalog', 'details', 'cart', 'login'],
}

export function canOpen(role, view) {
  return (ALLOWED[role || 'GUEST'] || ALLOWED.GUEST).includes(view) || view === 'login'
}
