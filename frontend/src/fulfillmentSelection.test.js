import assert from 'node:assert/strict'
import test from 'node:test'

import { buildCartItem, buildOrderRequest, defaultSelection, selectOption } from './fulfillmentSelection.js'

const recommended = { vendor_id: 5, warehouse_id: 10, vendor_name: 'Vendor E', warehouse_name: 'East Warehouse' }
const alternative = { vendor_id: 19, warehouse_id: 21, vendor_name: 'Vendor S', warehouse_name: 'South Warehouse' }
const recommendation = { recommended_option: recommended, options: [recommended, alternative] }
const product = { product_id: 114, product_name: 'Orion Mobile 114' }

test('the algorithm recommendation is the default selection', () => {
  assert.equal(defaultSelection(recommendation), recommended)
})

test('a customer can select a feasible alternative', () => {
  assert.equal(selectOption(recommendation, 19, 21), alternative)
  assert.equal(selectOption(recommendation, 99, 99), null)
})

test('the selected alternative remains attached through cart and checkout payload creation', () => {
  const item = buildCartItem({
    product, quantity: 2, customerLocationId: 1,
    selectedOption: alternative, recommendedOption: recommended,
  })
  assert.equal(item.selectedOption, alternative)
  assert.equal(item.isRecommendedSelection, false)
  assert.deepEqual(buildOrderRequest(item, { userId: 1, customerLocationId: 1, paymentMethod: 'CARD' }), {
    user_id: 1, product_id: 114, quantity: 2, customer_location_id: 1,
    payment_method: 'CARD', selected_vendor_id: 19, selected_warehouse_id: 21,
  })
})
