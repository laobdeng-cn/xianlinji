<template>
  <button
    class="invoice-card"
    :class="{ 'invoice-card--embedded': embedded }"
    :aria-label="invoiceStates[record.status].label + ' ' + invoiceTypes[record.type]"
    @tap="$emit('open')"
  >
    <view class="record-icon" :class="isAccent ? 'record-icon--blush' : 'record-icon--gray'" aria-hidden="true">
      <image
        class="record-icon-svg"
        :src="isAccent ? '/static/storefront/icons/inv-receipt-red.svg' : '/static/storefront/icons/inv-receipt-dark.svg'"
        mode="aspectFit"
      />
    </view>

    <view class="record-copy">
      <text class="record-name">{{ invoiceTypes[record.type] }}</text>
      <text class="record-amount">¥{{ yuan(record.order.amount) }}</text>
      <text class="record-meta">申请 {{ invoiceTime(record.submittedAt) }}</text>
      <text class="record-meta">订单 {{ record.order.number }}</text>
    </view>

    <view class="record-side">
      <text class="record-status" :class="record.status">{{ invoiceStates[record.status].label }}</text>
      <text class="record-chevron" aria-hidden="true">›</text>
    </view>
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { yuan } from '@/services/api'
import { invoiceStates, invoiceTime, invoiceTypes, type InvoiceRecord } from '@/services/invoices-ui'

const props = defineProps<{ record: InvoiceRecord; embedded?: boolean }>()
defineEmits<{ (event: 'open'): void }>()

const isAccent = computed(() => props.record.status === 'pending' || props.record.status === 'failed')
</script>

<style scoped>
.invoice-card {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-width: 0;
  margin: 0;
  padding: 14px;
  border: 0;
  border-radius: 16px;
  background: #ffffff;
  color: #1a1a1a;
  line-height: 1.35;
  text-align: left;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
  box-sizing: border-box;
}

.invoice-card::after {
  border: 0;
}

.invoice-card--embedded {
  padding: 13px 0;
  border-radius: 0;
  box-shadow: none;
  border-top: 1px solid #f2f2f5;
}

.invoice-card--embedded:first-child {
  border-top: 0;
  padding-top: 4px;
}

.invoice-card--embedded:last-child {
  padding-bottom: 2px;
}

.record-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 50%;
}

.record-icon--blush {
  background: #fff2f3;
}

.record-icon--gray {
  background: #f2f3f5;
}

.record-icon-svg {
  width: 21px;
  height: 21px;
}

.record-copy {
  flex: 1;
  min-width: 0;
}

.record-name,
.record-amount,
.record-meta {
  display: block;
}

.record-name {
  color: #1a1a1a;
  font-size: 15.5px;
  font-weight: 700;
  line-height: 1.3;
}

.record-amount {
  margin: 4px 0 5px;
  color: #dc2430;
  font-size: 18px;
  font-weight: 800;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}

.record-meta {
  margin-top: 2px;
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.38;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.record-side {
  flex: none;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
  align-self: stretch;
  gap: 12px;
  padding: 2px 0;
}

.record-status {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  background: #f2f3f5;
  color: #666666;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.record-status.pending {
  background: #fff5e6;
  color: #c97a10;
}

.record-status.issued {
  background: #f2f3f5;
  color: #555555;
}

.record-status.failed {
  background: #fff2f3;
  color: #dc2430;
}

.record-chevron {
  color: #b4b4bc;
  font-size: 18px;
  line-height: 1;
}
</style>
