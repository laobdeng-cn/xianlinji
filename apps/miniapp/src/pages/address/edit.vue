<template>
  <view class="addr-edit-page">
    <view class="edit-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="edit-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="edit-nav-back" aria-label="返回" @tap="goBack">
          <view class="edit-back-chevron" aria-hidden="true" />
        </button>
        <text class="edit-nav-title" role="heading">{{ id ? '编辑收货地址' : '新增收货地址' }}</text>
        <view class="edit-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="edit-body">
      <view v-if="loading" class="edit-card skeleton-card" aria-label="正在加载收货地址">
        <view class="skel-line skel-line--md" />
        <view class="skel-line skel-line--lg" />
        <view class="skel-line skel-line--lg" />
      </view>

      <view v-else-if="loadError" class="edit-card empty-panel">
        <text class="empty-title">收货地址加载失败</text>
        <text class="empty-note">{{ loadError }}</text>
        <button class="retry-button" @tap="loadAddress">重新加载</button>
      </view>

      <template v-else>
        <view class="edit-card address-form">
          <view class="form-row">
            <text class="field-label">收货人</text>
            <input
              v-model="form.recipient_name"
              class="field-input"
              aria-label="收货人"
              placeholder="请输入收货人姓名"
              placeholder-class="field-placeholder"
              :maxlength="80"
              :disabled="saving"
            />
          </view>

          <view class="form-row">
            <text class="field-label">联系电话</text>
            <input
              v-model="form.recipient_phone"
              class="field-input"
              aria-label="联系电话"
              placeholder="请输入手机号"
              placeholder-class="field-placeholder"
              type="text"
              inputmode="tel"
              :maxlength="32"
              :disabled="saving"
            />
          </view>

          <!-- #ifdef MP-WEIXIN -->
          <picker mode="region" :value="[form.province, form.city, form.district]" :disabled="saving" @change="pickRegion">
            <view class="form-row region-row" aria-label="所在地区">
              <text class="field-label">所在地区</text>
              <text class="region-value" :class="{ placeholder: !regionLabel }">{{ regionLabel || '请选择省、市、区县' }}</text>
              <view class="chevron-right" aria-hidden="true" />
            </view>
          </picker>
          <!-- #endif -->
          <!-- #ifndef MP-WEIXIN -->
          <button
            class="form-row region-row region-button"
            :aria-expanded="showRegionFields"
            :disabled="saving"
            @tap="showRegionFields = !showRegionFields"
          >
            <text class="field-label">所在地区</text>
            <text class="region-value" :class="{ placeholder: !regionLabel }">{{ regionLabel || '请选择省、市、区县' }}</text>
            <view class="chevron-right" :class="{ open: showRegionFields }" aria-hidden="true" />
          </button>
          <view v-if="showRegionFields" class="region-fields">
            <input
              v-model="form.province"
              class="region-sub-input"
              aria-label="省份"
              placeholder="省份"
              placeholder-class="field-placeholder"
              :maxlength="80"
              :disabled="saving"
            />
            <input
              v-model="form.city"
              class="region-sub-input"
              aria-label="城市"
              placeholder="城市"
              placeholder-class="field-placeholder"
              :maxlength="80"
              :disabled="saving"
            />
            <input
              v-model="form.district"
              class="region-sub-input"
              aria-label="区县"
              placeholder="区县"
              placeholder-class="field-placeholder"
              :maxlength="80"
              :disabled="saving"
            />
          </view>
          <!-- #endif -->

          <view class="detail-row">
            <text class="field-label detail-label">详细地址</text>
            <textarea
              v-model="form.detail"
              class="detail-textarea"
              aria-label="详细地址"
              placeholder="街道、门牌号、楼栋、单元室等"
              placeholder-class="field-placeholder"
              :maxlength="255"
              :show-confirm-bar="false"
              :disabled="saving"
            />
          </view>
        </view>

        <view class="edit-card default-card">
          <view class="default-copy">
            <text class="field-label">设为默认收货地址</text>
            <text class="default-hint">下单时优先使用该地址</text>
          </view>
          <button
            class="toggle-switch"
            :class="{ on: form.is_default, disabled: saving }"
            role="switch"
            :aria-checked="form.is_default"
            aria-label="设为默认地址"
            :disabled="saving"
            @tap="toggleDefault"
          >
            <view class="toggle-thumb" aria-hidden="true" />
          </button>
        </view>
      </template>
    </view>

    <view class="edit-footer">
      <text v-if="formError" class="form-error" role="alert">{{ formError }}</text>
      <button
        class="save-submit"
        :class="{ 'is-disabled': loading || saving || !!loadError }"
        :disabled="loading || saving || !!loadError"
        @tap="save"
      >
        <text class="save-label">{{ saving ? '保存中…' : '保存地址' }}</text>
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, getCurrentInstance, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { addAddress, fetchAddresses, updateAddress, type AddressForm } from '@/services/consumer'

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

const id = ref('')
const checkout = ref(false)
const page = getCurrentInstance()?.proxy as { getOpenerEventChannel?: () => { emit: (name: string, id: string) => void } } | undefined
const loading = ref(false)
const saving = ref(false)
const loadError = ref('')
const formError = ref('')
const showRegionFields = ref(false)
const form = reactive<AddressForm>({
  recipient_name: '', recipient_phone: '', province: '', city: '', district: '', detail: '', is_default: false,
})
const regionLabel = computed(() => [...new Set([form.province, form.city, form.district].filter(Boolean))].join(' · '))
watch(form, () => { formError.value = '' })

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.redirectTo({ url: '/pages/address/index' })
}

function pickRegion(event: { detail: { value: string[] } }) {
  const [province, city, district] = event.detail.value
  if (province && city && district) Object.assign(form, { province, city, district })
}

function toggleDefault() {
  if (saving.value) return
  form.is_default = !form.is_default
}

async function loadAddress() {
  loadError.value = ''
  loading.value = true
  try {
    const address = (await fetchAddresses()).find(item => item.id === id.value)
    if (!address) {
      loadError.value = '此地址已不存在，请返回地址列表。'
      return
    }
    const { id: _id, ...fields } = address
    Object.assign(form, fields)
  } catch (reason) {
    loadError.value = reason instanceof Error ? reason.message : '请稍后重试'
  } finally {
    loading.value = false
  }
}

onLoad(params => {
  id.value = typeof params?.id === 'string' ? params.id : ''
  checkout.value = params?.checkout === '1'
  if (!id.value) return
  void loadAddress()
})

function validate(address: AddressForm) {
  if (!address.recipient_name) return '请输入收货人姓名'
  if (!/^\+?[0-9][0-9 -]{6,30}$/.test(address.recipient_phone)) return '请输入有效的联系电话'
  if (!address.province || !address.city || !address.district) {
    showRegionFields.value = true
    return '请填写完整的省、市和区县'
  }
  if (address.detail.length < 3) return '请填写至少 3 个字的详细地址'
  return ''
}

async function save() {
  if (loading.value || saving.value || loadError.value) return
  const address: AddressForm = {
    recipient_name: form.recipient_name.trim(),
    recipient_phone: form.recipient_phone.trim(),
    province: form.province.trim(),
    city: form.city.trim(),
    district: form.district.trim(),
    detail: form.detail.trim(),
    is_default: form.is_default,
  }
  formError.value = validate(address)
  if (formError.value) return

  saving.value = true
  try {
    const saved = id.value ? await updateAddress(id.value, address) : await addAddress(address)
    if (checkout.value) page?.getOpenerEventChannel?.()?.emit('checkoutAddressSaved', saved.id)
    uni.showToast({ title: '地址已保存', icon: 'success' })
    uni.navigateBack({ delta: 1, fail: () => uni.redirectTo({ url: '/pages/address/index' }) })
  } catch (reason) {
    formError.value = reason instanceof Error ? reason.message : '保存失败，请重试'
  } finally {
    saving.value = false
  }
}
</script>

<style scoped src="./edit.css"></style>
