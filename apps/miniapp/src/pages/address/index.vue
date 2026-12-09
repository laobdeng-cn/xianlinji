<template>
  <view class="address-page">
    <view class="addr-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="addr-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="addr-nav-back" aria-label="返回" @tap="goBack">
          <view class="addr-back-chevron" aria-hidden="true" />
        </button>
        <text class="addr-nav-title" role="heading">收货地址</text>
        <view class="addr-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="address-body">
      <!-- 骨架加载态 -->
      <view v-if="loading" class="skeleton-list" aria-label="正在加载收货地址">
        <view class="addr-card skeleton-card">
          <view class="skel-line skel-line--md" />
          <view class="skel-line skel-line--lg" />
          <view class="skel-line skel-line--sm" />
        </view>
        <view class="addr-card skeleton-card">
          <view class="skel-line skel-line--md" />
          <view class="skel-line skel-line--lg" />
          <view class="skel-line skel-line--sm" />
        </view>
      </view>

      <!-- 未登录态 -->
      <view v-else-if="needsLogin" class="addr-card empty-panel">
        <image class="empty-icon" src="/static/storefront/icons/profile-pin-dark.svg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">请先登录</text>
        <text class="empty-note">登录后即可管理您的常用收货地址</text>
        <button class="state-button" @tap="openLogin">去登录</button>
      </view>

      <!-- 加载失败态 -->
      <view v-else-if="error" class="addr-card empty-panel">
        <image class="empty-icon" src="/static/storefront/icons/profile-pin-dark.svg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">收货地址加载失败</text>
        <text class="empty-note">{{ error }}</text>
        <button class="state-button" @tap="load">重新加载</button>
      </view>

      <!-- 空列表态 -->
      <view v-else-if="!addresses.length" class="addr-card empty-panel">
        <image class="empty-icon" src="/static/storefront/icons/region-pin-red.svg" mode="aspectFit" aria-hidden="true" />
        <text class="empty-title">尚未添加收货地址</text>
        <text class="empty-note">添加收货地址后可查看配送方式和费用</text>
      </view>

      <!-- 地址卡片列表 -->
      <view v-else class="address-list">
        <view v-for="address in addresses" :key="address.id" class="addr-card address-card">
          <view class="address-main">
            <view class="pin-col">
              <image
                class="pin-icon"
                :class="{ muted: !address.is_default }"
                :src="address.is_default ? '/static/storefront/icons/region-pin-red.svg' : '/static/storefront/icons/profile-pin-dark.svg'"
                mode="aspectFit"
                aria-hidden="true"
              />
            </view>
            <view class="address-copy">
              <view class="recipient">
                <text class="recipient-name">{{ address.recipient_name }}</text>
                <text class="recipient-phone">{{ formatPhone(address.recipient_phone) }}</text>
                <text v-if="address.is_default" class="default-tag">默认</text>
              </view>
              <text class="address-location">{{ displayAddress(address) }}</text>
            </view>
          </view>

          <view class="address-footer">
            <button
              class="default-toggle"
              :class="{ active: address.is_default }"
              :disabled="address.is_default || !!busyId"
              :aria-label="address.is_default ? '已设为默认' : '设为默认地址 ' + address.recipient_name"
              @tap="setDefaultAddress(address)"
            >
              <view class="radio-circle" :class="{ checked: address.is_default }" aria-hidden="true" />
              <text class="default-toggle-text">
                {{ settingDefault === address.id ? '设置中…' : address.is_default ? '已设为默认' : '设为默认' }}
              </text>
            </button>

            <view class="address-actions">
              <button
                class="card-action"
                :aria-label="'编辑 ' + address.recipient_name"
                :disabled="!!busyId"
                @tap="edit(address.id)"
              >
                <image class="action-icon" src="/static/storefront/icons/addr-edit.svg" mode="aspectFit" aria-hidden="true" />
                <text class="action-text">编辑</text>
              </button>
              <view class="action-sep" aria-hidden="true" />
              <button
                class="card-action card-action--delete"
                :aria-label="'删除 ' + address.recipient_name"
                :disabled="!!busyId"
                @tap="remove(address.id)"
              >
                <image class="action-icon" src="/static/storefront/icons/addr-trash.svg" mode="aspectFit" aria-hidden="true" />
                <text class="action-text">{{ deleting === address.id ? '处理中…' : '删除' }}</text>
              </button>
            </view>
          </view>
        </view>
      </view>
    </view>

    <!-- 底部固定新增栏 -->
    <view class="addr-footer">
      <text v-if="atLimit" class="limit-note">最多保存 {{ addressLimit }} 个收货地址</text>
      <view class="addr-footer-btns">
        <!-- #ifdef MP-WEIXIN -->
        <button
          class="import-wechat-btn"
          :disabled="loading || needsLogin || !!busyId || importing || atLimit"
          @tap="importWechatAddress"
        >
          {{ importing ? '导入中…' : '微信导入' }}
        </button>
        <!-- #endif -->
        <button
          class="add-submit"
          :class="{ 'is-disabled': loading || needsLogin || !!busyId || importing || atLimit }"
          :disabled="loading || needsLogin || !!busyId || importing || atLimit"
          @tap="edit('')"
        >
          <text class="add-plus" aria-hidden="true">＋</text>
          <text class="add-label">新增收货地址</text>
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { addAddress, ConsumerApiError, deleteAddress, fetchAddresses, isLoggedIn, updateAddress, type Address } from '@/services/consumer'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

const addressLimit = 10
const addresses = ref<Address[]>([])
const loading = ref(true)
const needsLogin = ref(false)
const error = ref('')
const deleting = ref('')
const settingDefault = ref('')
const importing = ref(false)
const busyId = computed(() => deleting.value || settingDefault.value)
const atLimit = computed(() => addresses.value.length >= addressLimit)
let promptedLogin = false

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

function openLogin() {
  promptedLogin = true
  uni.navigateTo({ url: '/pages/auth/login' })
}

async function load() {
  error.value = ''
  needsLogin.value = !isLoggedIn()
  if (needsLogin.value) {
    addresses.value = []
    loading.value = false
    if (!promptedLogin) openLogin()
    return
  }

  loading.value = true
  promptedLogin = false
  try {
    addresses.value = await fetchAddresses()
  } catch (reason) {
    if (reason instanceof ConsumerApiError && reason.status === 401) {
      addresses.value = []
      needsLogin.value = true
      openLogin()
    } else {
      error.value = reason instanceof Error ? reason.message : '请稍后重试'
    }
  } finally {
    loading.value = false
  }
}

function edit(id: string) {
  uni.navigateTo({ url: '/pages/address/edit' + (id ? '?id=' + encodeURIComponent(id) : '') })
}

function displayAddress(address: Address) {
  const region = [...new Set([address.province, address.city, address.district].filter(Boolean))]
  return [...region, address.detail].join(' ')
}

function formatPhone(phone: string) {
  const clean = phone.replace(/\s+/g, '')
  if (/^1\d{10}$/.test(clean)) return `${clean.slice(0, 3)} ${clean.slice(3, 7)} ${clean.slice(7)}`
  return phone
}

async function setDefaultAddress(address: Address) {
  if (address.is_default || busyId.value) return
  settingDefault.value = address.id
  try {
    await updateAddress(address.id, {
      recipient_name: address.recipient_name,
      recipient_phone: address.recipient_phone,
      province: address.province,
      city: address.city,
      district: address.district,
      detail: address.detail,
      is_default: true,
    })
    uni.showToast({ title: '已设为默认地址', icon: 'success' })
    await load()
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '设置失败，请重试', icon: 'none' })
  } finally {
    settingDefault.value = ''
  }
}

function remove(id: string) {
  if (busyId.value) return
  deleting.value = id
  uni.showModal({
    title: '删除地址',
    content: '确认删除这个收货地址？',
    confirmText: '删除',
    success: async result => {
      try {
        if (!result.confirm) return
        await deleteAddress(id)
        uni.showToast({ title: '地址已删除', icon: 'success' })
        await load()
      } catch (reason) {
        uni.showToast({ title: reason instanceof Error ? reason.message : '删除失败', icon: 'none' })
      } finally {
        deleting.value = ''
      }
    },
    fail: () => { deleting.value = '' },
  })
}

onShow(load)

// #ifdef MP-WEIXIN
async function importWechatAddress() {
  if (importing.value || atLimit.value) return
  importing.value = true
  try {
    const picked = await new Promise<UniApp.ChooseAddressRes | null>((resolve) => {
      uni.chooseAddress({
        success: res => resolve(res),
        fail: () => resolve(null),
      })
    })
    if (!picked) return
    const phone = (picked.telNumber || '').replace(/\D+/g, '')
    await addAddress({
      recipient_name: (picked.userName || '').trim() || '收货人',
      recipient_phone: phone || picked.telNumber || '',
      province: (picked.provinceName || '').trim(),
      city: (picked.cityName || '').trim(),
      district: (picked.countyName || '').trim(),
      detail: (picked.detailInfo || '').trim(),
      is_default: addresses.value.length === 0,
    })
    uni.showToast({ title: '已导入微信收货地址', icon: 'success' })
    await load()
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '导入失败，请手动新增', icon: 'none' })
  } finally {
    importing.value = false
  }
}
// #endif
</script>

<style scoped src="./index.css"></style>
