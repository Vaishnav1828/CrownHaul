import assert from 'node:assert/strict'
import test from 'node:test'

import { INDIA_OUTLINE, MAP_HEIGHT, MAP_WIDTH, cheapestPath, fitBox, idsForNames, pathTotals, placeLabels, outlinePath, project } from './mapGeo.js'

test('projection keeps cities inside the map, north up and east right', () => {
  const delhi = project(28.61, 77.21); const chennai = project(13.08, 80.27); const mumbai = project(19.08, 72.88)
  for (const [x, y] of [delhi, chennai, mumbai]) {
    assert.ok(x > 0 && x < MAP_WIDTH && y > 0 && y < MAP_HEIGHT)
  }
  assert.ok(delhi[1] < chennai[1], 'Delhi is north of Chennai')
  assert.ok(chennai[0] > mumbai[0], 'Chennai is east of Mumbai')
})

test('outline is a closed path through every point', () => {
  const path = outlinePath()
  assert.ok(path.startsWith('M') && path.endsWith('Z'))
  assert.equal((path.match(/L/g) || []).length, INDIA_OUTLINE.length - 1)
})

const ROUTES = [
  { source_location_id: 1, destination_location_id: 2, shipping_cost: 10 },
  { source_location_id: 2, destination_location_id: 3, shipping_cost: 10 },
  { source_location_id: 1, destination_location_id: 3, shipping_cost: 50 },
  { source_location_id: 4, destination_location_id: 5, shipping_cost: 1 },
]

test('cheapest path follows the lowest total shipping cost, in either direction', () => {
  assert.deepEqual(cheapestPath(ROUTES, 1, 3), [1, 2, 3])
  assert.deepEqual(cheapestPath(ROUTES, 3, 1), [3, 2, 1])
  assert.deepEqual(cheapestPath(ROUTES, 2, 2), [2])
  assert.equal(cheapestPath(ROUTES, 1, 5), null)
})

test('route names map back to location ids', () => {
  const locations = [{ location_id: 1, location_name: 'Chennai Central' }, { location_id: 7, location_name: 'Delhi Central' }]
  assert.deepEqual(idsForNames(locations, ['Chennai Central', 'Unknown', 'Delhi Central']), [1, 7])
})

test('path totals add up each leg, and refuse a path with a missing road', () => {
  const routes = [
    { source_location_id: 1, destination_location_id: 2, shipping_cost: 10.5, distance_km: 100.4 },
    { source_location_id: 3, destination_location_id: 2, shipping_cost: 4.25, distance_km: 50.3 },
  ]
  assert.deepEqual(pathTotals(routes, [1, 2, 3]), { km: 151, cost: 14.75, legs: 2 })
  assert.equal(pathTotals(routes, [1, 3]), null)
})

test('labels of nearby cities are moved apart', () => {
  const spots = placeLabels([{ id: 1, x: 100, y: 100, text: 'Chennai' }, { id: 2, x: 104, y: 101, text: 'Vellore' }])
  assert.equal(spots.get(1).anchor, 'start')
  assert.notEqual(spots.get(2).anchor, 'start')
})

test('fit box pads the points and keeps a minimum size', () => {
  assert.deepEqual(fitBox([[100, 100], [140, 300]], { pad: 50, minSize: 240 }), [0, 50, 240, 300])
  assert.equal(fitBox([]), null)
})
