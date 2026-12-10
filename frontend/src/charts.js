// Chart helpers (pure, unit-tested).

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function monthLabel(isoDate, withYear = false) {
  const [year, month] = String(isoDate).split('-')
  const name = MONTHS[Number(month) - 1] || '?'
  return withYear ? `${name} ${year}` : name
}

// "Nice" y-axis ticks from 0 to just above max (steps of 1, 2 or 5 x 10^n).
export function niceTicks(max, count = 4) {
  if (!(max > 0)) return [0, 1]
  const rough = max / count
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough)
  const ticks = []
  for (let value = 0; value < max + step * 0.999; value += step) ticks.push(Number(value.toFixed(6)))
  return ticks
}

// A month is "partial" when it has fewer than half the median month's orders
// (for example, the dataset ending mid-month, or a few live demo orders).
export function isPartialMonth(months, index) {
  const counts = months.map((m) => m.orders).sort((a, b) => a - b)
  const median = counts[Math.floor(counts.length / 2)] || 0
  return months[index].orders < median / 2
}
