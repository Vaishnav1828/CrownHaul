import assert from 'node:assert/strict'
import test from 'node:test'

import { hasOrderHistory } from './orderHistory.js'

test('recognises empty and populated order histories', () => {
  assert.equal(hasOrderHistory([]), false)
  assert.equal(hasOrderHistory(undefined), false)
  assert.equal(hasOrderHistory([{ order_id: 5001 }]), true)
})

test('history rows collapse into one entry per order', async () => {
  const { groupOrders } = await import('./orderHistory.js')
  const rows = [
    { order_id: 9, order_date: '2026-08-05', product_name: 'A', quantity: 1, total_amount: 50, status: 'CONFIRMED', warehouse_name: 'W1', shipment_status: 'DELIVERED' },
    { order_id: 9, order_date: '2026-08-05', product_name: 'B', quantity: 2, total_amount: 50, status: 'CONFIRMED', warehouse_name: 'W2', shipment_status: 'IN_TRANSIT' },
    { order_id: 7, order_date: '2026-08-01', product_name: 'C', quantity: 1, total_amount: 20, status: 'CONFIRMED', warehouse_name: 'W1', shipment_status: 'CREATED' },
  ]
  const grouped = groupOrders(rows)
  assert.equal(grouped.length, 2)
  assert.deepEqual(grouped[0].products, ['A', 'B'])
  assert.equal(grouped[0].units, 3)
  assert.deepEqual(grouped[0].warehouses, ['W1', 'W2'])
  assert.equal(grouped[0].shipment_status, 'IN_TRANSIT')
})
