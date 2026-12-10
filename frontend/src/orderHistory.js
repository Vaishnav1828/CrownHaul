export function hasOrderHistory(orders) {
  return Array.isArray(orders) && orders.length > 0
}

// One entry per order (the API returns one row per item and warehouse).
// The shipment status shown is the least advanced one, so an order reads as
// delivered only when every shipment is.
const STAGE = { CREATED: 0, IN_TRANSIT: 1, DELIVERED: 2 }
export function groupOrders(rows) {
  const orders = new Map()
  for (const row of rows || []) {
    if (!orders.has(row.order_id)) {
      orders.set(row.order_id, { order_id: row.order_id, order_date: row.order_date, total_amount: row.total_amount, status: row.status, products: [], units: 0, warehouses: new Set(), shipment_status: row.shipment_status })
    }
    const order = orders.get(row.order_id)
    if (!order.products.includes(row.product_name)) order.products.push(row.product_name)
    order.units += Number(row.quantity) || 0
    if (row.warehouse_name) order.warehouses.add(row.warehouse_name)
    if ((STAGE[row.shipment_status] ?? 9) < (STAGE[order.shipment_status] ?? 9)) order.shipment_status = row.shipment_status
  }
  return [...orders.values()].map((order) => ({ ...order, warehouses: [...order.warehouses] }))
}
