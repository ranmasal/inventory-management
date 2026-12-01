// Budget-based restocking recommendations for the Restocking tab.
//
// Rules:
// 1. Items with a "decreasing" trend are never recommended.
// 2. "increasing" items come before "stable" items. Within each group, the item
//    with the largest growth rate comes first.
// 3. Each recommended item is bought at its full forecasted demand. If that line
//    does not fit in the money left, the item is skipped and the walk continues,
//    so a cheaper item further down the list can still be selected. This is a
//    greedy pass, not an optimal knapsack, so it can leave some budget unspent.

const TREND_RANK = new Map([
  ['increasing', 0],
  ['stable', 1]
])

// Round to cents so repeated additions don't drift (e.g. 0.1 + 0.2)
const toCents = (amount) => Math.round(amount * 100) / 100

// Growth rate = how far the forecast sits above current demand.
// A zero current demand would divide by zero, so it ranks as no growth.
const growthRate = (forecast) => {
  if (!forecast.current_demand) return 0
  return (forecast.forecasted_demand - forecast.current_demand) / forecast.current_demand
}

export function recommendItems(forecasts, budget) {
  const ranked = forecasts
    .filter(forecast => TREND_RANK.has(forecast.trend))
    .sort((a, b) =>
      TREND_RANK.get(a.trend) - TREND_RANK.get(b.trend) ||
      growthRate(b) - growthRate(a) ||
      a.item_sku.localeCompare(b.item_sku)
    )

  const items = []
  let remaining = budget

  for (const forecast of ranked) {
    const quantity = forecast.forecasted_demand
    const lineTotal = toCents(quantity * forecast.unit_cost)

    // Doesn't fit: skip this item and keep checking cheaper ones below it
    if (lineTotal > remaining) continue

    remaining = toCents(remaining - lineTotal)
    items.push({
      item_sku: forecast.item_sku,
      item_name: forecast.item_name,
      trend: forecast.trend,
      quantity,
      unit_cost: forecast.unit_cost,
      line_total: lineTotal,
      lead_time_days: forecast.lead_time_days
    })
  }

  const totalCost = toCents(items.reduce((sum, item) => sum + item.line_total, 0))
  return { items, totalCost, remaining: toCents(budget - totalCost) }
}

// An order is complete when its slowest item arrives, so the lead time is the max
export function orderLeadTime(items) {
  return items.reduce((max, item) => Math.max(max, item.lead_time_days), 0)
}
