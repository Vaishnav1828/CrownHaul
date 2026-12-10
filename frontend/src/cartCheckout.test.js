import assert from 'node:assert/strict'
import test from 'node:test'

import { MAX_CART_LINES, buildMultiOrderRequest, groupPlanByWarehouse, validateCartForPlanning } from './cartCheckout.js'

const item = (id, quantity, name = `Product ${id}`) => ({ product: { product_id: id, product_name: name }, quantity })

test('builds the whole-cart order request', () => {
  const request = buildMultiOrderRequest([item(10, 2), item(20, '1')], { userId: '4', customerLocationId: '15', paymentMethod: 'UPI' })
  assert.deepEqual(request, {
    customer_location_id: 15, payment_method: 'UPI',
    items: [{ product_id: 10, quantity: 2 }, { product_id: 20, quantity: 1 }],
  })
})

test('rejects empty, oversized and invalid carts', () => {
  assert.throws(() => validateCartForPlanning([]), /cart is empty/)
  const big = Array.from({ length: MAX_CART_LINES + 1 }, (_, i) => item(i + 1, 1))
  assert.throws(() => validateCartForPlanning(big), /up to 10/)
  assert.throws(() => validateCartForPlanning([item(1, 0, 'Drill')]), /valid quantity for Drill/)
})

test('groups plan lines into one shipment per warehouse', () => {
  const plan = {
    assignments: [
      { product_name: 'Drill', vendor_name: 'Vendor E', warehouse_name: 'WH 7', product_cost: 200, shipping_cost: 40 },
      { product_name: 'Saw', vendor_name: 'Vendor B', warehouse_name: 'WH 3', product_cost: 300, shipping_cost: 25 },
      { product_name: 'Bits', vendor_name: 'Vendor E', warehouse_name: 'WH 7', product_cost: 50.5, shipping_cost: 40 },
    ],
  }
  const groups = groupPlanByWarehouse(plan)
  assert.equal(groups.length, 2)
  assert.equal(groups[0].warehouseName, 'WH 7')
  assert.equal(groups[0].lines.length, 2)
  assert.equal(groups[0].productCost, 250.5)
  assert.equal(groups[0].shippingCost, 40)
})

test('each warehouse group gets the road its candidate travels', async () => {
  const { routesForGroups } = await import('./cartCheckout.js')
  const plan = { candidates: [
    { vendor_name: 'A', warehouse_name: 'W1', route: { location_ids: [1, 2] } },
    { vendor_name: 'B', warehouse_name: 'W2', route: { location_ids: [3, 4, 2] } },
  ] }
  const groups = [{ vendorName: 'B', warehouseName: 'W2' }, { vendorName: 'C', warehouseName: 'W9' }]
  assert.deepEqual(routesForGroups(plan, groups), [[3, 4, 2]])
})
