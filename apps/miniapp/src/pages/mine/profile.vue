<template>
  <view class="profile-page">
    <view class="prof-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="prof-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="prof-nav-back" aria-label="返回" @tap="goBack">
          <view class="prof-back-chevron" aria-hidden="true" />
        </button>
        <text class="prof-nav-title" role="heading">个人资料</text>
        <view class="prof-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="profile-body">
      <!-- 顶部头像与身份展示区 -->
      <view class="identity">
        <button
          class="avatar-trigger"
          aria-label="更换头像"
          :disabled="!canEdit || saving"
          @tap="chooseAvatar"
        >
          <view class="portrait">
            <image v-if="avatar" class="portrait-image" :src="avatar" mode="aspectFill" aria-hidden="true" />
            <image v-else class="portrait-fallback" src="/static/storefront/icons/profile-user-dark.svg" mode="aspectFit" aria-hidden="true" />
          </view>
          <view class="camera-badge" aria-hidden="true">
            <image class="camera-icon" src="/static/storefront/icons/profile-camera-red.svg" mode="aspectFit" />
          </view>
        </button>
        <text class="identity-name">{{ headerName }}</text>
        <text class="identity-hint">点击头像更换照片</text>
      </view>

      <!-- 加载中 / 未登录 / 失败态 -->
      <view v-if="loading || (!canEdit && !preview)" class="prof-card empty-panel">
        <text class="empty-title">{{ loading ? '正在读取个人资料…' : failed ? '资料暂时无法读取' : '请先登录' }}</text>
        <text v-if="!loading" class="empty-desc">{{ failed ? '请检查网络连接后重试' : '登录后即可编辑头像与个人资料' }}</text>
        <button v-if="!loading" class="profile-action" @tap="failed ? load() : goLogin()">
          {{ failed ? '重新加载' : '去登录' }}
        </button>
      </view>

      <!-- 正常资料表单 -->
      <template v-else>
        <view class="prof-card field-card">
          <button class="profile-row" @tap="editText('nickname')">
            <image class="row-icon" src="/static/storefront/icons/profile-user-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text class="field-label">昵称</text>
            <text class="field-value" :class="{ placeholder: !draft.nickname }">{{ draft.nickname || '未填写' }}</text>
            <view class="chevron-right" aria-hidden="true" />
          </button>

          <picker mode="selector" :range="genders" :value="genderIndex" @change="changeGender">
            <view class="profile-row">
              <image class="row-icon" src="/static/storefront/icons/profile-gender-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text class="field-label">性别</text>
              <text class="field-value" :class="{ placeholder: !draft.gender }">{{ draft.gender || '未填写' }}</text>
              <view class="chevron-right" aria-hidden="true" />
            </view>
          </picker>

          <picker mode="date" :value="draft.birthday" start="1900-01-01" :end="today" @change="changeBirthday">
            <view class="profile-row">
              <image class="row-icon" src="/static/storefront/icons/profile-calendar-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text class="field-label">出生日期</text>
              <text class="field-value" :class="{ placeholder: !draft.birthday }">{{ draft.birthday || '未填写' }}</text>
              <view class="chevron-right" aria-hidden="true" />
            </view>
          </picker>

          <!-- #ifdef MP-WEIXIN -->
          <picker mode="region" :value="draft.region ? draft.region.split(' · ') : []" @change="changeRegion">
            <view class="profile-row profile-row--last">
              <image class="row-icon" src="/static/storefront/icons/profile-pin-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text class="field-label">常住地区</text>
              <text class="field-value" :class="{ placeholder: !draft.region }">{{ draft.region || '未填写' }}</text>
              <view class="chevron-right" aria-hidden="true" />
            </view>
          </picker>
          <!-- #endif -->
          <!-- #ifndef MP-WEIXIN -->
          <button class="profile-row profile-row--last" @tap="editText('region')">
            <image class="row-icon" src="/static/storefront/icons/profile-pin-dark.svg" mode="aspectFit" aria-hidden="true" />
            <text class="field-label">常住地区</text>
            <text class="field-value" :class="{ placeholder: !draft.region }">{{ draft.region || '未填写' }}</text>
            <view class="chevron-right" aria-hidden="true" />
          </button>
          <!-- #endif -->
        </view>

        <!-- 个人简介独立卡片 -->
        <button class="prof-card bio-card" @tap="editText('bio')">
          <view class="bio-head">
            <view class="bio-title-wrap">
              <image class="row-icon" src="/static/storefront/icons/profile-bio-dark.svg" mode="aspectFit" aria-hidden="true" />
              <text class="field-label">个人简介</text>
            </view>
            <view class="chevron-right" aria-hidden="true" />
          </view>
          <text class="bio-value" :class="{ placeholder: !draft.bio }">{{ draft.bio || '未填写，点击补充个人简介' }}</text>
        </button>

        <!-- 主保存按钮 -->
        <button class="save-submit" :disabled="loading || saving || !canEdit" @tap="save">
          <text class="save-submit-text">{{ saving ? '保存中…' : '保存资料' }}</text>
        </button>

        <text v-if="preview && canEdit && !loading" class="profile-note">资料编辑预览，修改仅在当前页面显示。</text>
      </template>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { downloadConsumerPhoto, fetchMe, token, updateConsumerProfile, type ConsumerProfile } from '@/services/consumer'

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

const previewEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const access = ref(token())
const preview = computed(() => previewEnabled && !access.value)
const example = {
  nickname: '林小禾', gender: '男', birthday: '2002-08-16', region: '四川省 · 自贡市 · 富顺县',
  bio: '关注本地优质农产品，支持家乡好物。',
}
const empty = { nickname: '', gender: '', birthday: '', region: '', bio: '' }
const draft = ref(preview.value ? { ...example } : { ...empty })
const avatar = ref(preview.value ? '/static/storefront/mine/profile-avatar.jpg' : '')
const avatarDraft = ref('')
const headerName = ref(preview.value ? example.nickname : '个人资料')
const loading = ref(false)
const saving = ref(false)
const failed = ref(false)
const loaded = ref(false)
const canEdit = computed(() => preview.value || loaded.value)
const genders = ['不显示', '男', '女']
const genderIndex = computed(() => Math.max(0, genders.indexOf(draft.value.gender)))
const now = new Date()
const today = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-')
const labels = { nickname: '昵称', region: '常住地区', bio: '个人简介' }

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

function goLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }

async function load() {
  const current = token()
  if (access.value !== current) {
    access.value = current
    loaded.value = false
    draft.value = preview.value ? { ...example } : { ...empty }
    avatar.value = preview.value ? '/static/storefront/mine/profile-avatar.jpg' : ''
    avatarDraft.value = ''
    headerName.value = preview.value ? example.nickname : '个人资料'
  }
  if (!current || loaded.value || loading.value || saving.value) return
  loading.value = true
  failed.value = false
  try {
    const account = await fetchMe()
    if (current !== token()) return
    setProfile(account)
    loaded.value = true
    if (account.avatar_url) {
      const local = await downloadConsumerPhoto(account.avatar_url).catch(() => '')
      if (current === token() && !avatarDraft.value) avatar.value = local
    }
  } catch {
    failed.value = !!token()
  } finally {
    loading.value = false
  }
}

function setProfile(account: ConsumerProfile) {
  draft.value = {
    nickname: account.nickname,
    gender: account.gender || '',
    birthday: account.birthday || '',
    region: account.region || '',
    bio: account.bio || '',
  }
  headerName.value = account.nickname
}

function editText(field: keyof typeof labels) {
  uni.showModal({
    title: '编辑' + labels[field],
    editable: true,
    content: draft.value[field],
    placeholderText: '请输入' + labels[field],
    success(result) {
      if (result.confirm) draft.value[field] = (result.content || '').trim().slice(0, field === 'bio' ? 120 : 36)
    },
  })
}

function changeGender(event: { detail: { value: string | number } }) {
  const selected = genders[Number(event.detail.value)]
  draft.value.gender = selected === '不显示' ? '' : selected || ''
}

function changeBirthday(event: { detail: { value: string } }) {
  draft.value.birthday = event.detail.value
}

function changeRegion(event: { detail: { value: string[] } }) {
  draft.value.region = event.detail.value.join(' · ')
}

function chooseAvatar() {
  if (!canEdit.value || saving.value) return
  uni.chooseImage({
    count: 1,
    sizeType: ['compressed'],
    sourceType: ['album'],
    success(result) {
      const path = Array.isArray(result.tempFilePaths) ? result.tempFilePaths[0] : result.tempFilePaths
      if (path) {
        avatarDraft.value = path
        avatar.value = path
      }
    },
  })
}

async function save() {
  if (saving.value || loading.value || !canEdit.value) return
  const name = draft.value.nickname.trim()
  if (!name) return uni.showToast({ title: '请填写昵称', icon: 'none' })
  if (preview.value) {
    headerName.value = name
    return uni.showToast({ title: '预览已更新', icon: 'none' })
  }
  const current = token()
  if (!current || access.value !== current) return void load()
  saving.value = true
  const { gender, birthday, region, bio } = draft.value
  try {
    const saved = await updateConsumerProfile(
      { nickname: name, gender: gender || null, birthday: birthday || null, region: region || null, bio: bio || null },
      avatarDraft.value,
    )
    if (current !== token()) return
    setProfile(saved)
    avatarDraft.value = ''
    uni.showToast({ title: '个人资料已保存', icon: 'success' })
  } catch (reason) {
    if (current === token()) uni.showToast({ title: reason instanceof Error ? reason.message : '保存失败，请重试', icon: 'none' })
  } finally {
    saving.value = false
  }
}

onShow(() => { void load() })
</script>

<style scoped src="./profile.css"></style>
