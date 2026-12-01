<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- Budget slider: the recommendation table below updates live while dragging -->
      <div class="card budget-card">
        <div class="budget-header">
          <div>
            <label for="restocking-budget" class="budget-label">{{ t('restocking.budget') }}</label>
            <p class="budget-hint">{{ t('restocking.budgetHint') }}</p>
          </div>
          <div class="budget-value">{{ formatUsd(budget, 0) }}</div>
        </div>
        <input
          id="restocking-budget"
          v-model.number="budget"
          type="range"
          class="budget-slider"
          :min="BUDGET_MIN"
          :max="BUDGET_MAX"
          :step="BUDGET_STEP"
          :aria-valuetext="formatUsd(budget, 0)"
          :style="{ '--fill': budgetPercent + '%' }"
        />
        <div class="budget-scale">
          <span>{{ formatUsd(BUDGET_MIN, 0) }}</span>
          <span>{{ formatUsd(BUDGET_MAX, 0) }}</span>
        </div>
      </div>

      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.itemCount') }}</div>
          <div class="stat-value">{{ recommendation.items.length }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('restocking.totalCost') }}</div>
          <div class="stat-value">{{ formatUsd(recommendation.totalCost) }}</div>
        </div>
        <div class="stat-card success">
          <div class="stat-label">{{ t('restocking.remaining') }}</div>
          <div class="stat-value">{{ formatUsd(recommendation.remaining) }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">{{ t('restocking.leadTime') }}</div>
          <div class="stat-value">{{ leadTimeLabel }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommended') }}</h3>
          <button
            type="button"
            class="place-order-btn"
            :disabled="!canPlaceOrder"
            @click="placeOrder"
          >
            {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
          </button>
        </div>

        <!-- Confirmation shows the order number; the table stays so the selection remains visible -->
        <div v-if="orderPlaced" class="order-banner">
          <div>
            <strong>{{ t('restocking.orderPlaced', { orderNumber: orderPlaced.order_number }) }}</strong>
            <div class="order-banner-hint">{{ t('restocking.orderPlacedHint') }}</div>
          </div>
          <router-link to="/orders" class="order-banner-link">{{ t('restocking.viewOrders') }}</router-link>
        </div>
        <div v-if="orderError" class="error">{{ orderError }}</div>

        <div v-if="recommendation.items.length === 0" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th scope="col">{{ t('restocking.table.sku') }}</th>
                <th scope="col">{{ t('restocking.table.itemName') }}</th>
                <th scope="col">{{ t('restocking.table.trend') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.quantity') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.unitCost') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.lineTotal') }}</th>
                <th scope="col" class="num">{{ t('restocking.table.leadTime') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in recommendation.items" :key="item.item_sku">
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>{{ translateProductName(item.item_name) }}</td>
                <td>
                  <span :class="['badge', item.trend]">{{ t(`trends.${item.trend}`) }}</span>
                </td>
                <td class="num">{{ item.quantity }}</td>
                <td class="num">{{ formatUsd(item.unit_cost) }}</td>
                <td class="num">{{ formatUsd(item.line_total) }}</td>
                <td class="num">{{ item.lead_time_days }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, watch, onMounted } from 'vue'
import { api } from '../api'
import { useI18n } from '../composables/useI18n'
import { recommendItems, orderLeadTime } from '../utils/restocking'

const BUDGET_MIN = 0
const BUDGET_MAX = 50000
const BUDGET_STEP = 500
const BUDGET_DEFAULT = 25000

export default {
  name: 'Restocking',
  setup() {
    const { t, translateProductName } = useI18n()
    const loading = ref(true)
    const error = ref(null)
    const forecasts = ref([])
    const budget = ref(BUDGET_DEFAULT)
    const submitting = ref(false)
    const orderPlaced = ref(null)
    const orderError = ref(null)

    // USD only (deliberately not utils/currency.js, which switches to JPY in Japanese mode)
    const formatUsd = (value, decimals = 2) => {
      return value.toLocaleString('en-US', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
      })
    }

    // Position of the thumb as a percentage, used to paint the filled part of the track
    const budgetPercent = computed(() => {
      return ((budget.value - BUDGET_MIN) / (BUDGET_MAX - BUDGET_MIN)) * 100
    })

    // Recomputed on every budget change so the table follows the slider
    const recommendation = computed(() => recommendItems(forecasts.value, budget.value))

    // Order lead time is the slowest item's lead time
    const leadTimeLabel = computed(() => {
      const items = recommendation.value.items
      if (items.length === 0) return '-'
      return t('restocking.leadTimeDays', { count: orderLeadTime(items) })
    })

    const canPlaceOrder = computed(() => {
      return recommendation.value.items.length > 0 && !submitting.value
    })

    // Moving the slider changes the selection, so an old confirmation or error no longer applies
    watch(budget, () => {
      orderPlaced.value = null
      orderError.value = null
    })

    const loadForecasts = async () => {
      try {
        loading.value = true
        error.value = null
        forecasts.value = await api.getDemandForecasts()
      } catch (err) {
        error.value = t('restocking.loadError', { message: err.message })
        console.error('Load error:', err)
      } finally {
        loading.value = false
      }
    }

    const placeOrder = async () => {
      // Guard against double clicks: submitting is set synchronously before the request starts
      if (!canPlaceOrder.value) return

      submitting.value = true
      orderPlaced.value = null
      orderError.value = null
      try {
        // Send only SKU and quantity; the server sets prices from its own data
        const payload = {
          items: recommendation.value.items.map(item => ({
            item_sku: item.item_sku,
            quantity: item.quantity
          })),
          budget: budget.value
        }
        orderPlaced.value = await api.createRestockingOrder(payload)
      } catch (err) {
        console.error('Place order error:', err)
        // FastAPI validation errors return detail as an array, so only use it when it is a string
        const detail = err.response?.data?.detail
        const message = typeof detail === 'string' ? detail : err.message
        orderError.value = t('restocking.orderError', { message })
      } finally {
        submitting.value = false
      }
    }

    onMounted(loadForecasts)

    return {
      t,
      translateProductName,
      BUDGET_MIN,
      BUDGET_MAX,
      BUDGET_STEP,
      loading,
      error,
      budget,
      budgetPercent,
      recommendation,
      leadTimeLabel,
      canPlaceOrder,
      submitting,
      orderPlaced,
      orderError,
      formatUsd,
      placeOrder
    }
  }
}
</script>

<style scoped>
.budget-card {
  margin-bottom: 1.5rem;
}

.budget-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 1rem;
  margin-bottom: 1.25rem;
}

.budget-label {
  display: block;
  font-size: 1.125rem;
  font-weight: 700;
  color: #0f172a;
  letter-spacing: -0.025em;
}

.budget-hint {
  color: #64748b;
  font-size: 0.875rem;
  margin-top: 0.25rem;
}

.budget-value {
  font-size: 2rem;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
}

.budget-slider {
  -webkit-appearance: none;
  appearance: none;
  width: 100%;
  height: 8px;
  border-radius: 4px;
  outline: none;
  cursor: pointer;
  background: transparent;
}

/* WebKit/Blink: the track is painted by a gradient up to --fill */
.budget-slider::-webkit-slider-runnable-track {
  height: 8px;
  border-radius: 4px;
  background: linear-gradient(to right, #2563eb 0%, #2563eb var(--fill), #e2e8f0 var(--fill), #e2e8f0 100%);
}

.budget-slider::-webkit-slider-thumb {
  -webkit-appearance: none;
  appearance: none;
  width: 22px;
  height: 22px;
  margin-top: -7px;
  border-radius: 50%;
  background: #2563eb;
  border: 3px solid #ffffff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

/* Firefox: native progress element paints the filled part */
.budget-slider::-moz-range-track {
  height: 8px;
  border-radius: 4px;
  background: #e2e8f0;
}

.budget-slider::-moz-range-progress {
  height: 8px;
  border-radius: 4px;
  background: #2563eb;
}

.budget-slider::-moz-range-thumb {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: #2563eb;
  border: 3px solid #ffffff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.3);
  cursor: pointer;
}

/* Keyboard focus ring on the thumb */
.budget-slider:focus-visible::-webkit-slider-thumb {
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.35);
}

.budget-slider:focus-visible::-moz-range-thumb {
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.35);
}

.budget-scale {
  display: flex;
  justify-content: space-between;
  margin-top: 0.5rem;
  color: #64748b;
  font-size: 0.813rem;
  font-variant-numeric: tabular-nums;
}

.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.place-order-btn {
  background: #0f172a;
  color: #ffffff;
  border: none;
  padding: 0.625rem 1.25rem;
  border-radius: 6px;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.place-order-btn:hover:not(:disabled) {
  background: #1e293b;
}

.place-order-btn:disabled {
  background: #94a3b8;
  cursor: not-allowed;
}

.place-order-btn:focus-visible {
  outline: 2px solid #2563eb;
  outline-offset: 2px;
}

.order-banner {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 1rem;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  color: #065f46;
  padding: 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
  font-size: 0.938rem;
}

.order-banner-hint {
  font-size: 0.875rem;
  color: #047857;
  margin-top: 0.25rem;
}

.order-banner-link {
  color: #059669;
  font-weight: 600;
  text-decoration: none;
}

.order-banner-link:hover {
  text-decoration: underline;
}

.empty-state {
  text-align: center;
  padding: 2rem 1rem;
  color: #64748b;
  font-size: 0.938rem;
}
</style>
