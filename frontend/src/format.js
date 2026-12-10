export const money = (value) => `Rs.${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
export const crore = (value) => `Rs.${(Number(value || 0) / 1e7).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} Cr`
export const shortDate = (value) => (value ? String(value).slice(0, 10) : '—')
