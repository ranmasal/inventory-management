<template>
  <div class="backlog">
    <div class="page-header">
      <h2>{{ t('backlog.title') }}</h2>
      <p>{{ t('backlog.subtitle') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('backlog.loading') }}</div>
    <div v-else-if="error" class="error">{{ t('backlog.loadError', { message: error }) }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card danger">
          <div class="stat-label">{{ t('backlog.highPriority') }}</div>
          <div class="stat-value">{{ formatCount(priorityCounts.high) }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('backlog.mediumPriority') }}</div>
          <div class="stat-value">{{ formatCount(priorityCounts.medium) }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('backlog.lowPriority') }}</div>
          <div class="stat-value">{{ formatCount(priorityCounts.low) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('backlog.totalItems') }}</div>
          <div class="stat-value">{{ formatCount(backlogItems.length) }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('backlog.cardTitle') }}</h3>
        </div>
        <div v-if="backlogItems.length === 0" class="empty-state">
          <p class="empty-state-text">{{ emptyMessage }}</p>
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th>{{ t('dashboard.inventoryShortages.orderId') }}</th>
                <th>{{ t('dashboard.inventoryShortages.sku') }}</th>
                <th>{{ t('dashboard.inventoryShortages.itemName') }}</th>
                <th>{{ t('dashboard.inventoryShortages.quantityNeeded') }}</th>
                <th>{{ t('dashboard.inventoryShortages.quantityAvailable') }}</th>
                <th>{{ t('dashboard.inventoryShortages.shortage') }}</th>
                <th>{{ t('dashboard.inventoryShortages.daysDelayed') }}</th>
                <th>{{ t('dashboard.inventoryShortages.priority') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in backlogItems" :key="item.id">
                <td><strong>{{ item.order_id }}</strong></td>
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ translateProductName(item.item_name) }}</td>
                <td>{{ formatCount(item.quantity_needed) }}</td>
                <td>{{ formatCount(item.quantity_available) }}</td>
                <td>
                  <span class="badge danger">
                    {{ formatCount(getShortage(item)) }} {{ t('dashboard.inventoryShortages.unitsShort') }}
                  </span>
                </td>
                <td>
                  <span :class="item.days_delayed > 7 ? 'delay-severe' : 'delay-minor'">
                    {{ item.days_delayed }} {{ t('dashboard.inventoryShortages.days') }}
                  </span>
                </td>
                <td>
                  <span :class="['badge', priorityKey(item.priority)]">
                    {{ translatePriority(item.priority) }}
                  </span>
                </td>
              </tr>
            </tbody>
          </table>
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

const { t, currentLocale, translateProductName } = useI18n()
const { selectedLocation, selectedCategory, getCurrentFilters } = useFilters()

const loading = ref(true)
const error = ref(null) // raw message; translated in the template so it follows the language switcher
const allBacklogItems = ref([])
const inventoryItems = ref([])

const localeTag = computed(() => (currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'))
const formatCount = (value) => Number(value).toLocaleString(localeTag.value)

const PRIORITY_KEYS = ['high', 'medium', 'low']
// Backend priorities are lowercase today, but normalise so the badge class and translation both match
const priorityKey = (priority) => String(priority ?? '').toLowerCase()
const translatePriority = (priority) => {
  const key = priorityKey(priority)
  return PRIORITY_KEYS.includes(key) ? t(`priority.${key}`) : priority
}

// Never show a negative shortage, even if the data ever reports more available than needed
const getShortage = (item) => Math.max(0, item.quantity_needed - item.quantity_available)

// The backlog endpoint takes no filters and backlog rows have no warehouse or category, so
// Location and Category are applied by keeping only backlog items whose SKU appears in the
// inventory returned for the same filters. Time Period and Order Status do not apply here.
const backlogItems = computed(() => {
  if (selectedLocation.value === 'all' && selectedCategory.value === 'all') {
    return allBacklogItems.value
  }

  const validSkus = new Set(inventoryItems.value.map(item => item.sku))
  return allBacklogItems.value.filter(b => validSkus.has(b.item_sku))
})

const priorityCounts = computed(() => {
  const counts = { high: 0, medium: 0, low: 0 }
  backlogItems.value.forEach(item => {
    const key = priorityKey(item.priority)
    if (counts[key] !== undefined) counts[key]++
  })
  return counts
})

// Distinguish "no shortages at all" from "the selected filters hide every shortage",
// so a filtered view is never reported as "all orders can be fulfilled"
const emptyMessage = computed(() => {
  return allBacklogItems.value.length === 0
    ? t('dashboard.inventoryShortages.noShortages')
    : t('backlog.noMatches')
})

// Guards against out-of-order responses when filters change quickly: only the latest
// request is allowed to update state
let latestRequestId = 0

const loadData = async () => {
  const requestId = ++latestRequestId
  loading.value = true
  error.value = null
  try {
    const filters = getCurrentFilters()
    const [backlogData, inventoryData] = await Promise.all([
      api.getBacklog(),
      api.getInventory({ warehouse: filters.warehouse, category: filters.category })
    ])
    if (requestId !== latestRequestId) return
    allBacklogItems.value = backlogData
    inventoryItems.value = inventoryData
  } catch (err) {
    if (requestId !== latestRequestId) return
    error.value = err.message
    console.error('Failed to load backlog:', err)
  } finally {
    if (requestId === latestRequestId) loading.value = false
  }
}

watch([selectedLocation, selectedCategory], () => loadData())

onMounted(loadData)
</script>

<style scoped>
.empty-state {
  padding: 3rem;
  text-align: center;
}

.empty-state-text {
  font-size: 1.125rem;
  color: #10b981;
  font-weight: 600;
}

.delay-severe {
  color: #ef4444;
}

.delay-minor {
  color: #f59e0b;
}
</style>
