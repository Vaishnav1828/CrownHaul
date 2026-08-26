export function validateHistoryUserId(value) {
  const userId = Number(value)
  if (!Number.isInteger(userId) || userId <= 0) {
    throw new Error('Enter a valid positive User ID.')
  }
  return userId
}

export function hasOrderHistory(orders) {
  return Array.isArray(orders) && orders.length > 0
}
