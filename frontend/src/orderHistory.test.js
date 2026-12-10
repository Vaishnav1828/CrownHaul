import assert from 'node:assert/strict'
import test from 'node:test'

import { hasOrderHistory, orderDetailsPath, validateHistoryUserId } from './orderHistory.js'

test('validates a positive history user ID', () => {
  assert.equal(validateHistoryUserId('1'), 1)
  assert.throws(() => validateHistoryUserId('0'), /valid positive User ID/)
  assert.throws(() => validateHistoryUserId('abc'), /valid positive User ID/)
})

test('recognises empty and populated order histories', () => {
  assert.equal(hasOrderHistory([]), false)
  assert.equal(hasOrderHistory([{ order_id: 5001 }]), true)
})

test('order details path always carries the owning user ID', () => {
  assert.equal(orderDetailsPath(5001, '7'), '/api/orders/5001?user_id=7')
  assert.throws(() => orderDetailsPath(5001, undefined), /valid positive User ID/)
})
