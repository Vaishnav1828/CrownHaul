export function optionKey(option) {
  return `${option.vendor_id}:${option.warehouse_id}`
}

export function defaultSelection(recommendation) {
  return recommendation.recommended_option
}

export function selectOption(recommendation, vendorId, warehouseId) {
  return recommendation.options.find(
    (option) => option.vendor_id === vendorId && option.warehouse_id === warehouseId,
  ) || null
}

export function buildCartItem({ product, quantity, customerLocationId, selectedOption, recommendedOption }) {
  return {
    product,
    quantity,
    customerLocationId,
    selectedOption,
    isRecommendedSelection: optionKey(selectedOption) === optionKey(recommendedOption),
  }
}

// The customer comes from the login token on the server, never from the request.
export function buildOrderRequest(item, { customerLocationId, paymentMethod }) {
  return {
    product_id: item.product.product_id,
    quantity: Number(item.quantity),
    customer_location_id: Number(customerLocationId),
    payment_method: paymentMethod,
    selected_vendor_id: item.selectedOption.vendor_id,
    selected_warehouse_id: item.selectedOption.warehouse_id,
  }
}
