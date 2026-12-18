<template>
  <view class="coupon-ticket" :class="[ticketVariant, { muted }]">
    <view class="ticket-stub">
      <text class="ticket-badge">{{ coupon.badge }}</text>
      <view class="ticket-amount">
        <text v-if="coupon.amount" class="currency">¥</text>
        <text class="numeral">{{ coupon.amount || coupon.rate }}</text>
        <text v-if="coupon.rate" class="currency currency--unit">折</text>
      </view>
      <text class="ticket-threshold">{{ coupon.cap ? '最高减 ¥' + coupon.cap : coupon.threshold <= 0 ? '无门槛可用' : '满' + coupon.threshold + '可用' }}</text>
      <view class="stub-notch stub-notch--top" aria-hidden="true" />
      <view class="stub-notch stub-notch--bottom" aria-hidden="true" />
    </view>

    <view class="ticket-info">
      <view class="ticket-copy">
        <text class="ticket-name">{{ coupon.title }}</text>
        <text class="ticket-description">{{ benefit }}</text>
        <view v-if="showTags && coupon.tags?.length" class="ticket-tags">
          <text v-for="tag in coupon.tags" :key="tag" class="ticket-tag">{{ tag }}</text>
        </view>
        <text v-if="showDates" class="ticket-period">有效期 {{ periodText }}</text>
      </view>
      <button
        v-if="action"
        class="ticket-action"
        :class="{ 'ticket-outline': restrained, 'ticket-muted': muted }"
        :disabled="disabled"
        :aria-label="action + ' ' + coupon.title"
        @tap="$emit('action')"
      >
        {{ action }}
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { formatCouponDate, type Coupon } from '@/services/coupons-ui'

const props = withDefaults(defineProps<{
  coupon: Coupon
  benefit: string
  action?: string
  muted?: boolean
  restrained?: boolean
  disabled?: boolean
  showTags?: boolean
  showDates?: boolean
}>(), { showDates: true })

defineEmits<{ (event: 'action'): void }>()

const ticketVariant = computed(() => {
  if (props.muted) return 'variant-muted'
  if (props.coupon.kind === 'discount' || props.coupon.kind === 'shop' || props.coupon.tone === 'orange') {
    return 'variant-warm'
  }
  if (props.coupon.kind === 'new' || props.coupon.tone === 'rose' || props.coupon.scope === 'fresh') {
    return 'variant-blush'
  }
  return 'variant-crimson'
})

const periodText = computed(() => {
  const start = formatCouponDate(props.coupon.start)
  const end = formatCouponDate(props.coupon.end)
  const sameYear = start.slice(0, 5) === end.slice(0, 5) && start.length === 10 && end.length === 10
  return sameYear ? `${start.slice(5)} – ${end.slice(5)}` : `${start} – ${end}`
})
</script>

<style scoped>
.coupon-ticket {
  display: grid;
  grid-template-columns: clamp(94px, 28.5%, 116px) minmax(0, 1fr);
  min-height: 106px;
  overflow: hidden;
  border-radius: 16px;
  background: #ffffff;
  color: #1a1a1a;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}

.ticket-stub {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 5px;
  min-width: 0;
  padding: 12px 10px 12px 8px;
  text-align: center;
}

.ticket-stub::after {
  content: '';
  position: absolute;
  top: 8px;
  right: -1px;
  bottom: 8px;
  width: 5px;
  background: radial-gradient(circle at 100% 4px, #ffffff 2.4px, transparent 2.8px) 0 0 / 5px 8px repeat-y;
  pointer-events: none;
}

.stub-notch {
  position: absolute;
  right: -6px;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #f5f5f7;
  z-index: 2;
  pointer-events: none;
}

.stub-notch--top {
  top: -6px;
}

.stub-notch--bottom {
  bottom: -6px;
}

/* 主力正红渐变票根 */
.coupon-ticket.variant-crimson .ticket-stub {
  background: linear-gradient(155deg, #ee3b45 0%, #dc2430 58%, #c61926 100%);
  color: #ffffff;
}

.coupon-ticket.variant-crimson .ticket-badge {
  background: rgba(255, 255, 255, 0.22);
  border: 1px solid rgba(255, 255, 255, 0.34);
  color: #ffffff;
}

.coupon-ticket.variant-crimson .ticket-threshold {
  color: rgba(255, 255, 255, 0.92);
}

/* 柔粉浅底票根（新人 / 品类） */
.coupon-ticket.variant-blush .ticket-stub {
  background: linear-gradient(160deg, #fff1f3 0%, #fde2e6 100%);
  color: #dc2430;
}

.coupon-ticket.variant-blush .ticket-badge {
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid #f0b7c0;
  color: #c8222f;
}

.coupon-ticket.variant-blush .ticket-threshold {
  color: #aa2e39;
}

/* 暖浅橘粉票根（折扣 / 店铺） */
.coupon-ticket.variant-warm .ticket-stub {
  background: linear-gradient(160deg, #fff5ef 0%, #fceae0 100%);
  color: #d92b2b;
}

.coupon-ticket.variant-warm .ticket-badge {
  background: rgba(255, 255, 255, 0.92);
  border: 1px solid #efc2b2;
  color: #bd4028;
}

.coupon-ticket.variant-warm .ticket-threshold {
  color: #a63d28;
}

/* 已使用 / 已过期 / 不可用灰态票根 */
.coupon-ticket.variant-muted .ticket-stub {
  background: linear-gradient(160deg, #f1f2f5 0%, #e7e9ee 100%);
  color: #8c8c8c;
}

.coupon-ticket.variant-muted .ticket-badge {
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid #d7dae0;
  color: #8c8c8c;
}

.coupon-ticket.variant-muted .ticket-threshold {
  color: #999999;
}

.ticket-badge {
  max-width: 100%;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ticket-amount {
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 1px;
  white-space: nowrap;
  font-weight: 800;
  line-height: 1;
}

.numeral {
  font-size: clamp(27px, 8vw, 34px);
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}

.currency {
  font-size: 15px;
  font-weight: 700;
}

.currency--unit {
  margin-left: 1px;
  font-size: 14px;
}

.ticket-threshold {
  font-size: 11px;
  font-weight: 500;
  line-height: 1.25;
  white-space: nowrap;
}

.ticket-info {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
  padding: 13px 14px 13px 13px;
}

.ticket-copy {
  flex: 1;
  min-width: 0;
}

.ticket-name,
.ticket-description,
.ticket-period {
  display: block;
}

.ticket-name {
  color: #1a1a1a;
  font-size: 15.5px;
  font-weight: 700;
  line-height: 1.32;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.coupon-ticket.muted .ticket-name {
  color: #6e6e73;
}

.ticket-description {
  margin-top: 5px;
  color: #666666;
  font-size: 12.5px;
  line-height: 1.38;
  overflow-wrap: anywhere;
}

.coupon-ticket.muted .ticket-description {
  color: #999999;
}

.ticket-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}

.ticket-tag {
  padding: 1px 6px;
  border-radius: 999px;
  background: #fff2f3;
  color: #c9202d;
  font-size: 10.5px;
  font-weight: 500;
  line-height: 1.35;
}

.coupon-ticket.muted .ticket-tag {
  background: #f2f3f5;
  color: #8c8c8c;
}

.ticket-period {
  margin-top: 4px;
  color: #8c8c8c;
  font-size: 12px;
  line-height: 1.35;
  font-variant-numeric: tabular-nums;
}

.ticket-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  height: 30px;
  margin: 0;
  padding: 0 13px;
  border: 1px solid transparent;
  border-radius: 999px;
  background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%);
  color: #ffffff;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1;
  white-space: nowrap;
}

.ticket-action::after {
  border: 0;
}

.ticket-action.ticket-outline {
  border-color: #e4959d;
  background: #ffffff;
  color: #dc2430;
}

.ticket-action.ticket-outline[disabled] {
  border-color: #f2c2c8;
  background: #fff5f6;
  color: #c74b56;
}

.ticket-action.ticket-muted,
.ticket-action[disabled]:not(.ticket-outline) {
  border-color: transparent;
  background: #f2f3f5;
  color: #999999;
}

@media (max-width: 349px) {
  .coupon-ticket {
    grid-template-columns: 88px minmax(0, 1fr);
  }
  .ticket-info {
    flex-wrap: wrap;
    justify-content: flex-end;
    padding: 11px 10px;
  }
  .ticket-copy {
    flex-basis: 100%;
  }
  .ticket-action {
    height: 28px;
    padding: 0 11px;
    font-size: 12px;
  }
}
</style>
