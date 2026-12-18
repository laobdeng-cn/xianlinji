<template>
  <view v-if="open" class="concierge-mask" @tap.self="emit('close')">
    <view class="concierge-sheet" @tap.stop>
      <view class="sheet-head">
        <view class="sheet-badge">
          <text class="sheet-dot" aria-hidden="true" />
          <text class="sheet-badge-text">自戎贡耕 · 1对1专属服务</text>
        </view>
        <button class="sheet-close" aria-label="关闭" @tap="emit('close')">✕</button>
      </view>

      <text class="sheet-title">{{ displayName }}</text>
      <text class="sheet-sub">私域会员专属选品顾问、礼盒定制、发货加急与售后直通通道，服务时间 08:30 – 22:00。</text>

      <view class="contact-card">
        <view class="contact-row">
          <text class="contact-label">专属微信号</text>
          <text class="contact-value">{{ displayWechat }}</text>
        </view>
        <view class="contact-row">
          <text class="contact-label">会员专线</text>
          <text class="contact-value">{{ displayPhone }}</text>
        </view>
      </view>

      <view class="sheet-actions">
        <button class="sheet-primary" @tap="copyWechat">一键复制管家微信号</button>
        <!-- #ifdef MP-WEIXIN -->
        <button class="sheet-outline" open-type="contact">微信在线咨询管家</button>
        <!-- #endif -->
        <button class="sheet-outline" @tap="callPhone">拨打专属服务热线</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  open: boolean
  name?: string | null
  wechat?: string | null
  phone?: string | null
}>(), {
  name: '',
  wechat: '',
  phone: '',
})

const emit = defineEmits<{ (e: 'close'): void }>()

const displayName = computed(() => props.name?.trim() || '自戎贡耕 · 专属会员管家')
const displayWechat = computed(() => props.wechat?.trim() || 'ZRGG_VIP_01')
const displayPhone = computed(() => props.phone?.trim() || '400-880-2026')

function copyWechat() {
  uni.setClipboardData({
    data: displayWechat.value,
    success: () => uni.showToast({ title: '已复制管家微信号，去微信添加即可', icon: 'none', duration: 2200 }),
  })
}

function callPhone() {
  uni.makePhoneCall({
    phoneNumber: displayPhone.value.replace(/[^0-9+]/g, ''),
    fail: () => {
      uni.setClipboardData({
        data: displayPhone.value,
        success: () => uni.showToast({ title: '已复制专属服务热线', icon: 'none' }),
      })
    },
  })
}
</script>

<style scoped>
.concierge-mask {
  position: fixed;
  inset: 0;
  z-index: 80;
  background: rgba(12, 10, 9, 0.62);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: flex-end;
  justify-content: center;
}
.concierge-sheet {
  width: 100%;
  max-width: 760px;
  border-radius: 22px 22px 0 0;
  padding: 20px 18px calc(22px + env(safe-area-inset-bottom));
  background: linear-gradient(165deg, #1b1714 0%, #261e18 65%, #161311 100%);
  border-top: 1px solid rgba(232, 195, 130, 0.32);
  color: #f8f1e5;
}
.sheet-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}
.sheet-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(232, 195, 130, 0.16);
  border: 1px solid rgba(232, 195, 130, 0.35);
}
.sheet-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #e8c382;
}
.sheet-badge-text {
  font-size: 11px;
  font-weight: 700;
  color: #f5d8a2;
}
.sheet-close {
  width: 30px;
  height: 30px;
  line-height: 30px;
  padding: 0;
  margin: 0;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
  color: #fff;
  font-size: 14px;
}
.sheet-title {
  display: block;
  font-size: 20px;
  font-weight: 800;
  color: #fff8ed;
  margin-bottom: 6px;
}
.sheet-sub {
  display: block;
  font-size: 13px;
  line-height: 1.6;
  color: rgba(248, 241, 229, 0.72);
  margin-bottom: 14px;
}
.contact-card {
  border-radius: 14px;
  padding: 12px 14px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(232, 195, 130, 0.22);
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 16px;
}
.contact-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.contact-label {
  font-size: 13px;
  color: rgba(248, 241, 229, 0.65);
}
.contact-value {
  font-family: ui-monospace, SFMono-Regular, monospace;
  font-size: 15px;
  font-weight: 700;
  color: #f5d8a2;
}
.sheet-actions {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.sheet-primary {
  width: 100%;
  height: 46px;
  line-height: 46px;
  margin: 0;
  border-radius: 12px;
  background: linear-gradient(135deg, #e02e3a 0%, #c81926 100%);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}
.sheet-outline {
  width: 100%;
  height: 42px;
  line-height: 42px;
  margin: 0;
  border-radius: 12px;
  background: rgba(232, 195, 130, 0.12);
  border: 1px solid rgba(232, 195, 130, 0.35);
  color: #f5d8a2;
  font-size: 14px;
  font-weight: 600;
}
</style>
