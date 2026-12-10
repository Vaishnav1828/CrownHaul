// Helpers for whole-cart ("split order") checkout. Kept free of React so they
// can be unit-tested with `node --test`.

export const MAX_CART_LINES = 10

export function buildCartLines(cart) {
  return cart.map((item) => ({ product_id: item.product.product_id, quantity: Number(item.quantity) }))
}

export function validateCartForPlanning(cart) {
  if (!Array.isArray(cart) || cart.length === 0) throw new Error('Your cart is empty.')
  if (cart.length > MAX_CART_LINES) throw new Error(`Whole-cart checkout supports up to ${MAX_CART_LINES} products.`)
  for (const item of cart) {
    if (!Number.isInteger(Number(item.quantity)) || Number(item.quantity) <= 0) {
      throw new Error(`Enter a valid quantity for ${item.product.product_name}.`)
    }
  }
  return buildCartLines(cart)
}

// The customer comes from the login token on the server, never from the request.
export function buildMultiOrderRequest(cart, { customerLocationId, paymentMethod }) {
  return {
    customer_location_id: Number(customerLocationId),
    payment_method: paymentMethod,
    items: validateCartForPlanning(cart),
  }
}

// Group a /api/fulfillment/multi-item plan by warehouse: one future shipment each.
export function groupPlanByWarehouse(plan) {
  const groups = new Map()
  for (const line of plan.assignments) {
    const key = `${line.vendor_name}|${line.warehouse_name}`
    if (!groups.has(key)) {
      groups.set(key, {
        vendorName: line.vendor_name,
        warehouseName: line.warehouse_name,
        shippingCost: line.shipping_cost,
        lines: [],
        productCost: 0,
      })
    }
    const group = groups.get(key)
    group.lines.push(line)
    group.productCost = Math.round((group.productCost + line.product_cost) * 100) / 100
  }
  return [...groups.values()]
}

// The road each warehouse group travels, taken from the plan's candidates
// (assignments carry names only). Groups with no matching candidate are skipped.
export function routesForGroups(plan, groups) {
  return groups.map((group) => plan.candidates.find((c) => c.vendor_name === group.vendorName && c.warehouse_name === group.warehouseName))
    .filter(Boolean).map((candidate) => candidate.route.location_ids)
}
