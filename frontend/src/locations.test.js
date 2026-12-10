import assert from 'node:assert/strict'
import test from 'node:test'

import { defaultLocationId, locationLabel, locationName, sortLocations } from './locations.js'

const LOCATIONS = [
  { location_id: 1, city: 'Chennai', location_type: 'WAREHOUSE' },
  { location_id: 18, city: 'Madurai', location_type: 'CUSTOMER_ZONE' },
  { location_id: 15, city: 'Nagpur', location_type: 'HUB' },
  { location_id: 12, city: 'Jaipur', location_type: 'CUSTOMER_ZONE' },
]

test('customer zones come first, then hubs, then warehouse cities, each alphabetical', () => {
  assert.deepEqual(sortLocations(LOCATIONS).map((l) => l.city), ['Jaipur', 'Madurai', 'Nagpur', 'Chennai'])
})

test('labels name the city and its role', () => {
  assert.equal(locationLabel(LOCATIONS[1]), 'Madurai (customer zone)')
  assert.equal(locationLabel(LOCATIONS[0]), 'Chennai (warehouse city)')
})

test('default is the first customer zone and names resolve from ids', () => {
  assert.equal(defaultLocationId(LOCATIONS), 12)
  assert.equal(locationName(LOCATIONS, '15'), 'Nagpur (hub)')
  assert.equal(locationName(LOCATIONS, 99), 'Location 99')
  assert.equal(defaultLocationId([]), null)
})
