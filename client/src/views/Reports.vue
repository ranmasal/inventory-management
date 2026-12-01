<template>
  <div class="reports">
    <div class="page-header">
      <h2>{{ t('reports.title') }}</h2>
      <p>{{ t('reports.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ t('reports.loadError', { message: error }) }}</div>
    <div v-else-if="monthlyRows.length === 0" class="no-data">{{ t('reports.noData') }}</div>
    <div v-else>
      <!-- Quarterly Performance -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.quarterly.title') }}</h3>
        </div>
        <div class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('reports.quarterly.quarter') }}</th>
                <th>{{ t('reports.quarterly.totalOrders') }}</th>
                <th>{{ t('reports.quarterly.totalRevenue') }}</th>
                <th>{{ t('reports.quarterly.avgOrderValue') }}</th>
                <th>{{ t('reports.quarterly.fulfillmentRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="q in quarterlyRows" :key="q.key">
                <td><strong>{{ q.label }}</strong></td>
                <td>{{ formatCount(q.total_orders) }}</td>
                <td>{{ formatMoney(q.total_revenue) }}</td>
                <td>{{ formatMoney(q.avg_order_value) }}</td>
                <td>
                  <span :class="['badge', getFulfillmentClass(q.fulfillment_rate)]">
                    {{ formatPercent(q.fulfillment_rate) }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Monthly Trends Chart -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.trend.title') }}</h3>
        </div>
        <div class="chart-container">
          <div class="bar-chart">
            <div v-for="row in monthlyRows" :key="row.month" class="bar-wrapper">
              <div class="bar-container">
                <div
                  class="bar"
                  role="img"
                  :style="{ height: getBarHeight(row.revenue) + 'px' }"
                  :title="row.revenueText"
                  :aria-label="`${row.label}: ${row.revenueText}`"
                ></div>
              </div>
              <div class="bar-label">{{ row.label }}</div>
            </div>
          </div>
        </div>
      </div>

      <!-- Month-over-Month Comparison -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('reports.monthly.title') }}</h3>
        </div>
        <div class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('reports.monthly.month') }}</th>
                <th>{{ t('reports.monthly.orders') }}</th>
                <th>{{ t('reports.monthly.revenue') }}</th>
                <th>{{ t('reports.monthly.change') }}</th>
                <th>{{ t('reports.monthly.growthRate') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in monthlyRows" :key="row.month">
                <td><strong>{{ row.label }}</strong></td>
                <td>{{ formatCount(row.order_count) }}</td>
                <td>{{ row.revenueText }}</td>
                <td>
                  <span v-if="row.hasPrevious" :class="row.changeClass">{{ row.changeText }}</span>
                  <span v-else>-</span>
                </td>
                <td>
                  <span v-if="row.hasPrevious" :class="row.changeClass">{{ row.growthText }}</span>
                  <span v-else>-</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Summary Stats -->
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t(selectedPeriod === 'all' ? 'reports.stats.totalRevenueYtd' : 'reports.stats.totalRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(totalRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.avgMonthlyRevenue') }}</div>
          <div class="stat-value">{{ formatMoney(avgMonthlyRevenue) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t(selectedPeriod === 'all' ? 'reports.stats.totalOrdersYtd' : 'reports.stats.totalOrders') }}</div>
          <div class="stat-value">{{ formatCount(totalOrders) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('reports.stats.bestQuarter') }}</div>
          <div class="stat-value">{{ bestQuarterLabel }}</div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrency } from '../utils/currency'

const { t, currentLocale, currentCurrency } = useI18n()

// Shared global filters (Time Period, Location, Category, Order Status)
const {
  selectedPeriod,
  selectedLocation,
  selectedCategory,
  selectedStatus,
  getCurrentFilters
} = useFilters()

const loading = ref(true)
const error = ref(null) // raw error message; translated in the template so it follows the language switcher
const orders = ref([])

// Keep in sync with .bar-container height in the styles below
const CHART_MAX_BAR_HEIGHT = 200

const localeTag = computed(() => (currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'))

// The /api/reports/quarterly and /api/reports/monthly-trends endpoints do not accept any
// filters (they always aggregate every order), so they cannot honor the global filter bar.
// Instead we load the already-filtered orders from /api/orders (warehouse, category,
// status and month are all applied server-side) and aggregate quarters and months here.
// Guards against out-of-order responses when filters change quickly: only the latest
// request is allowed to update state.
let latestRequestId = 0

const loadData = async () => {
  const requestId = ++latestRequestId
  loading.value = true
  error.value = null
  try {
    const data = await api.getOrders(getCurrentFilters())
    if (requestId !== latestRequestId) return
    orders.value = Array.isArray(data) ? data : []
  } catch (err) {
    if (requestId !== latestRequestId) return
    orders.value = []
    error.value = err.message
    console.error('Failed to load reports:', err)
  } finally {
    if (requestId === latestRequestId) loading.value = false
  }
}

// Aggregate orders into buckets keyed by an integer index (year * 12 + month for months,
// year * 4 + quarter for quarters) so ranges are easy to sort and fill.
const aggregated = computed(() => {
  const months = new Map()
  const quarters = new Map()

  for (const order of orders.value) {
    // Skip orders whose date is missing or unparseable instead of crashing on getMonth()
    const orderDate = new Date(order.order_date)
    if (isNaN(orderDate.getTime())) continue

    const year = orderDate.getFullYear()
    const monthIndex = orderDate.getMonth()
    const revenue = Number(order.total_value) || 0
    const delivered = order.status === 'Delivered' ? 1 : 0

    const monthKey = year * 12 + monthIndex
    const month = months.get(monthKey) || { order_count: 0, revenue: 0, delivered_count: 0 }
    month.order_count += 1
    month.revenue += revenue
    month.delivered_count += delivered
    months.set(monthKey, month)

    const quarterKey = year * 4 + Math.floor(monthIndex / 3)
    const quarter = quarters.get(quarterKey) || { total_orders: 0, total_revenue: 0, delivered_orders: 0 }
    quarter.total_orders += 1
    quarter.total_revenue += revenue
    quarter.delivered_orders += delivered
    quarters.set(quarterKey, quarter)
  }

  return { months, quarters }
})

// Chronological months. Gaps between the first and last month with orders are filled with
// zeros so "month-over-month" always compares adjacent calendar months (a filter such as
// Order Status can leave some months empty).
const monthlyData = computed(() => {
  const { months } = aggregated.value
  if (months.size === 0) return []

  const keys = [...months.keys()]
  const first = Math.min(...keys)
  const last = Math.max(...keys)
  const result = []

  for (let key = first; key <= last; key++) {
    const bucket = months.get(key) || { order_count: 0, revenue: 0, delivered_count: 0 }
    const year = Math.floor(key / 12)
    const monthIndex = key % 12
    result.push({
      month: `${year}-${String(monthIndex + 1).padStart(2, '0')}`,
      year,
      monthIndex,
      ...bucket
    })
  }
  return result
})

const quarterlyData = computed(() => {
  return [...aggregated.value.quarters.entries()]
    .sort(([a], [b]) => a - b)
    .map(([key, bucket]) => ({
      key: `${Math.floor(key / 4)}-Q${(key % 4) + 1}`,
      year: Math.floor(key / 4),
      quarterNumber: (key % 4) + 1,
      ...bucket,
      avg_order_value: bucket.total_orders > 0 ? bucket.total_revenue / bucket.total_orders : 0,
      fulfillment_rate: bucket.total_orders > 0 ? (bucket.delivered_orders / bucket.total_orders) * 100 : 0
    }))
})

// Formatting helpers (all follow the active language and currency)
const formatMoney = (amount) => formatCurrency(amount, currentCurrency.value)

const formatCount = (value) => value.toLocaleString(localeTag.value)

// signed: always show +/- (but never for zero) so growth reads as a change
const formatPercent = (value, signed = false) => {
  return new Intl.NumberFormat(localeTag.value, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
    signDisplay: signed ? 'exceptZero' : 'auto'
  }).format(value) + '%'
}

const formatMonth = (year, monthIndex) => {
  return new Date(year, monthIndex, 1).toLocaleDateString(localeTag.value, { year: 'numeric', month: 'short' })
}

const getQuarterLabel = (q) => t('reports.quarterLabel', { quarter: q.quarterNumber, year: q.year })

const getFulfillmentClass = (rate) => {
  if (rate >= 90) return 'success'
  if (rate >= 75) return 'warning'
  return 'danger'
}

const quarterlyRows = computed(() => {
  return quarterlyData.value.map(q => ({ ...q, label: getQuarterLabel(q) }))
})

// Monthly rows with display text and month-over-month change precomputed once per
// data/language change instead of on every render.
const monthlyRows = computed(() => {
  const data = monthlyData.value
  return data.map((m, index) => {
    const row = {
      ...m,
      label: formatMonth(m.year, m.monthIndex),
      revenueText: formatMoney(m.revenue),
      hasPrevious: index > 0
    }

    if (index > 0) {
      const previous = data[index - 1].revenue
      const diff = m.revenue - previous
      const sign = diff > 0 ? '+' : diff < 0 ? '-' : ''

      row.changeClass = diff > 0 ? 'positive-change' : diff < 0 ? 'negative-change' : ''
      row.changeText = sign + formatMoney(Math.abs(diff))
      // Growth from a zero month is undefined
      row.growthText = previous === 0 ? t('reports.monthly.notAvailable') : formatPercent((diff / previous) * 100, true)
    }
    return row
  })
})

// Summary stats derived from the aggregated data (no separate state to keep in sync)
const totalRevenue = computed(() => monthlyData.value.reduce((sum, m) => sum + m.revenue, 0))

const avgMonthlyRevenue = computed(() => {
  return monthlyData.value.length > 0 ? totalRevenue.value / monthlyData.value.length : 0
})

const totalOrders = computed(() => monthlyData.value.reduce((sum, m) => sum + m.order_count, 0))

const bestQuarterLabel = computed(() => {
  if (quarterlyData.value.length === 0) return '-'
  const best = quarterlyData.value.reduce((top, q) => (q.total_revenue > top.total_revenue ? q : top))
  return getQuarterLabel(best)
})

// Computed once for all bars (previously recalculated for every bar on every render)
const maxMonthlyRevenue = computed(() => {
  return monthlyData.value.reduce((max, m) => Math.max(max, m.revenue), 0)
})

const getBarHeight = (revenue) => {
  if (maxMonthlyRevenue.value === 0) return 0
  return (revenue / maxMonthlyRevenue.value) * CHART_MAX_BAR_HEIGHT
}

// Reload whenever any global filter changes
watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], loadData)

onMounted(loadData)
</script>

<style scoped>
/* Cards, tables, badges, stat cards and loading/error states come from the global styles in App.vue */
.no-data {
  text-align: center;
  padding: 3rem;
  color: #64748b;
  font-size: 0.938rem;
}

.chart-container {
  padding: 2rem 1rem;
  min-height: 300px;
}

.bar-chart {
  display: flex;
  align-items: flex-end;
  justify-content: space-around;
  height: 250px;
  gap: 0.5rem;
}

.bar-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex: 1;
  max-width: 80px;
}

.bar-container {
  height: 200px;
  display: flex;
  align-items: flex-end;
  width: 100%;
}

.bar {
  width: 100%;
  background: linear-gradient(to top, #3b82f6, #60a5fa);
  border-radius: 4px 4px 0 0;
  transition: background 0.3s, height 0.3s;
}

.bar:hover {
  background: linear-gradient(to top, #2563eb, #3b82f6);
}

.bar-label {
  font-size: 0.75rem;
  color: #64748b;
  text-align: center;
  transform: rotate(-45deg);
  white-space: nowrap;
  margin-top: 1.5rem;
}

.positive-change {
  color: #16a34a;
  font-weight: 600;
}

.negative-change {
  color: #dc2626;
  font-weight: 600;
}
</style>
