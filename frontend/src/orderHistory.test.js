import assert from 'node:assert/strict'
import test from 'node:test'

import { hasOrderHistory, validateHistoryUserId } from './orderHistory.js'

test('validates a positive history user ID', () => {
  assert.equal(validateHistoryUserId('1'), 1)
  assert.throws(() => validateHistoryUserId('0'), /valid positive User ID/)
  assert.throws(() => validateHistoryUserId('abc'), /valid positive User ID/)
})

test('recognises empty and populated order histories', () => {
  assert.equal(hasOrderHistory([]), false)
  assert.equal(hasOrderHistory([{ order_id: 5001 }]), true)
})
