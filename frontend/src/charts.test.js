import assert from 'node:assert/strict'
import test from 'node:test'

import { isPartialMonth, monthLabel, niceTicks } from './charts.js'

test('month labels', () => {
  assert.equal(monthLabel('2026-08-01T00:00:00'), 'Aug')
  assert.equal(monthLabel('2026-01-01', true), 'Jan 2026')
})

test('nice ticks start at zero and cover the maximum', () => {
  assert.deepEqual(niceTicks(28.4), [0, 10, 20, 30])
  assert.deepEqual(niceTicks(4.2), [0, 2, 4, 6])
  assert.deepEqual(niceTicks(0), [0, 1])
})

test('months with far fewer orders than usual are flagged as partial', () => {
  const months = [{ orders: 700 }, { orders: 680 }, { orders: 720 }, { orders: 190 }]
  assert.deepEqual(months.map((_, i) => isPartialMonth(months, i)), [false, false, false, true])
})
