// Delivery-location helpers for the city picker (pure, unit-tested).

const TYPE_ORDER = { CUSTOMER_ZONE: 0, HUB: 1, WAREHOUSE: 2 }
const TYPE_LABEL = { CUSTOMER_ZONE: 'customer zone', HUB: 'hub', WAREHOUSE: 'warehouse city' }

export function sortLocations(locations) {
  return [...locations].sort((a, b) =>
    (TYPE_ORDER[a.location_type] ?? 9) - (TYPE_ORDER[b.location_type] ?? 9) || a.city.localeCompare(b.city))
}

export function locationLabel(location) {
  if (!location) return 'Unknown location'
  return `${location.city} (${TYPE_LABEL[location.location_type] || location.location_type.toLowerCase()})`
}

export function defaultLocationId(locations) {
  const sorted = sortLocations(locations)
  return sorted.length ? sorted[0].location_id : null
}

export function locationName(locations, locationId) {
  const match = locations.find((location) => location.location_id === Number(locationId))
  return match ? locationLabel(match) : `Location ${locationId}`
}
