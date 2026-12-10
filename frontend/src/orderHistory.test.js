import assert from 'node:assert/strict'
import test from 'node:test'

import { hasOrderHistory } from './orderHistory.js'

test('recognises empty and populated order histories', () => {
  assert.equal(hasOrderHistory([]), false)
  assert.equal(hasOrderHistory(undefined), false)
  assert.equal(hasOrderHistory([{ order_id: 5001 }]), true)
})
