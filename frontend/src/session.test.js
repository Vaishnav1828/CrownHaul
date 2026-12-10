import assert from 'node:assert/strict'
import test from 'node:test'

import { canOpen, clearSession, homeFor, loadSession, navFor, saveSession } from './session.js'

function memoryStorage() {
  const data = new Map()
  return { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: (k) => data.delete(k) }
}

test('session survives a save and load, and clears', () => {
  const storage = memoryStorage()
  const session = { token: 't', user: { user_id: 1, role: 'CUSTOMER' } }
  saveSession(session, storage)
  assert.deepEqual(loadSession(storage), session)
  clearSession(storage)
  assert.equal(loadSession(storage), null)
})

test('broken or throwing storage never crashes the app', () => {
  const throwing = { getItem() { throw new Error('denied') }, setItem() { throw new Error('denied') }, removeItem() { throw new Error('denied') } }
  assert.equal(loadSession(throwing), null)
  saveSession({ token: 't', user: {} }, throwing)
  clearSession(throwing)
  const corrupt = { getItem: () => '{not json' }
  assert.equal(loadSession(corrupt), null)
  assert.equal(loadSession(undefined), null)
})

test('each role gets its own navigation and home', () => {
  assert.deepEqual(navFor('VENDOR').map(([v]) => v), ['vendor'])
  assert.deepEqual(navFor('CUSTOMER').map(([v]) => v), ['catalog', 'orders', 'cart'])
  assert.equal(homeFor('ADMIN'), 'admin')
  assert.equal(homeFor(undefined), 'home')
  assert.equal(homeFor('CUSTOMER'), 'home')
  assert.ok(canOpen(undefined, 'home') && !canOpen('VENDOR', 'home'))
})

test('views are limited by role', () => {
  assert.equal(canOpen('VENDOR', 'checkout'), false)
  assert.equal(canOpen('CUSTOMER', 'admin'), false)
  assert.equal(canOpen(null, 'orders'), false)
  assert.equal(canOpen(null, 'cart'), true)
  assert.equal(canOpen('ADMIN', 'admin'), true)
})
