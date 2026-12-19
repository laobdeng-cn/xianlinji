<template>
  <view class="settings-page" :class="{ dark, 'font-large': preferences.font === 'large', 'font-extra-large': preferences.font === 'extra-large' }">
    <view class="set-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="set-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="set-nav-back" aria-label="返回" @tap="goBack">
          <view class="set-back-chevron" aria-hidden="true" />
        </button>
        <text class="set-nav-title" role="heading">设置</text>
        <view class="set-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <view class="settings-body">
      <!-- 账号身份卡片 -->
      <view class="set-card identity-card">
        <view class="identity-avatar">
          <image
            v-if="profileAvatar || (preview && !signedIn)"
            class="avatar-photo"
            :src="profileAvatar || '/static/storefront/mine/profile-avatar.jpg'"
            mode="aspectFill"
            aria-hidden="true"
          />
          <image v-else class="avatar-fallback" src="/static/storefront/icons/profile-user-dark.png" mode="aspectFit" aria-hidden="true" />
        </view>
        <view class="identity-copy">
          <view class="identity-top">
            <text class="identity-name">{{ displayName }}</text>
            <text class="identity-badge" :class="{ muted: !signedIn }">
              {{ profile ? '已登录' : signedIn ? '加载中' : '未登录' }}
            </text>
          </view>
          <text v-if="profileError" class="identity-detail error" role="status">{{ profileError }}</text>
          <text v-else class="identity-detail">{{ signedIn ? '自戎贡耕消费者账号' : '登录后查看账户和订单' }}</text>
        </view>
        <button class="profile-pill" @tap="openProfile">
          <text class="profile-pill-text">{{ signedIn ? '个人资料' : '去登录' }}</text>
          <view class="pill-chevron" aria-hidden="true" />
        </button>
      </view>

      <!-- 分组设置卡片 -->
      <view v-for="section in sections" :key="section.key" :id="'settings-' + section.key" class="section-block">
        <text v-if="section.title" class="section-heading" role="heading">{{ section.title }}</text>
        <view class="set-card group-card">
          <template v-for="(item, idx) in section.items" :key="item.key">
            <!-- 消息通知开关行 -->
            <view
              v-if="isInboxKey(item.key)"
              class="settings-row switch-row"
              :class="{ 'settings-row--last': idx === section.items.length - 1 }"
            >
              <image class="row-icon" :src="iconPath(item.icon)" mode="aspectFit" aria-hidden="true" />
              <view class="row-copy">
                <text class="row-title">{{ item.label }}</text>
                <text v-if="item.description" class="row-description">{{ item.description }}</text>
              </view>
              <button
                v-if="signedIn"
                class="toggle-switch"
                :class="{ on: !!(messagePrefs && messagePrefs[item.key]), disabled: !messagePrefs || savingMessages }"
                role="switch"
                :aria-checked="!!(messagePrefs && messagePrefs[item.key])"
                :aria-label="item.label"
                :disabled="!messagePrefs || savingMessages"
                @tap="toggleInbox(item.key)"
              >
                <view class="toggle-thumb" aria-hidden="true" />
              </button>
              <button v-else class="mini-login-pill" @tap="openLogin">去登录</button>
            </view>

            <!-- 订单角标开关行 -->
            <view
              v-else-if="item.key === 'orderBadges'"
              class="settings-row switch-row"
              :class="{ 'settings-row--last': idx === section.items.length - 1 }"
            >
              <image class="row-icon" :src="iconPath(item.icon)" mode="aspectFit" aria-hidden="true" />
              <view class="row-copy">
                <text class="row-title">{{ item.label }}</text>
                <text class="row-description">在「我的」显示待处理订单角标</text>
              </view>
              <button
                class="toggle-switch"
                :class="{ on: preferences.orderBadges }"
                role="switch"
                :aria-checked="preferences.orderBadges"
                aria-label="订单角标"
                @tap="toggleOrderBadges"
              >
                <view class="toggle-thumb" aria-hidden="true" />
              </button>
            </view>

            <!-- 普通跳转 / 选择器行 -->
            <button
              v-else
              class="settings-row"
              :class="{ 'settings-row--last': idx === section.items.length - 1 }"
              :open-type="nativeOpenType(item.key)"
              @tap="openItem(item.key)"
            >
              <text v-if="item.key === 'font'" class="font-glyph" aria-hidden="true">Aa</text>
              <image v-else class="row-icon" :src="iconPath(item.icon)" mode="aspectFit" aria-hidden="true" />
              <view class="row-copy">
                <text class="row-title">{{ item.label }}</text>
                <text v-if="item.description" class="row-description">{{ item.description }}</text>
              </view>
              <text v-if="valueLabels[item.key]" class="row-value">{{ valueLabels[item.key] }}</text>
              <view class="row-chevron" aria-hidden="true" />
            </button>
          </template>
        </view>
      </view>

      <!-- 底部退出登录 / 登录自戎贡耕 -->
      <view class="settings-footer">
        <button class="sign-out" :class="{ primary: !signedIn }" @tap="signedIn ? confirmLogout() : openLogin()">
          <text class="sign-out-text">{{ signedIn ? '退出登录' : '登录自戎贡耕' }}</text>
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import { downloadConsumerPhoto, fetchMe, isLoggedIn, logout, token, type ConsumerProfile } from '@/services/consumer'
import { fetchMessagePreferences, updateMessagePreferences, type MessageCategory, type MessagePreferences } from '@/services/notifications'
import { securityHome } from '@/services/security-preview'
import { openPolicy } from '@/services/policies'
import { readPreferences, savePreferences, type SettingsFont, type SettingsTheme } from '@/services/settings'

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

const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
type SettingKey = 'security' | 'orderBadges' | MessageCategory
  | 'cache' | 'video' | 'font' | 'theme' | 'images' | 'about' | 'feedback' | 'contact' | 'privacy' | 'terms'

interface SettingRow {
  key: SettingKey
  label: string
  icon: string
  description?: string
}

const sections: { key: string; title: string; items: SettingRow[] }[] = [
  {
    key: 'security',
    title: '',
    items: [
      { key: 'security', label: '账号与安全', icon: 'set-shield.png', description: '手机号、密码与登录设备' },
    ],
  },
  {
    key: 'notifications',
    title: '消息通知',
    items: [
      { key: 'order', label: '订单状态通知', icon: 'set-bell.png', description: '付款、发货、收货与售后' },
      { key: 'live', label: '直播提醒', icon: 'set-video.png', description: '已关注店铺的开播消息' },
      { key: 'offers', label: '活动与优惠', icon: 'set-megaphone.png', description: '站内促销活动' },
      { key: 'system', label: '系统消息', icon: 'set-chat.png', description: '站内公告与服务通知' },
    ],
  },
  {
    key: 'general',
    title: '通用设置',
    items: [
      { key: 'cache', label: '清除缓存', icon: 'set-broom.png' },
      { key: 'orderBadges', label: '订单角标', icon: 'set-clipboard.png' },
      { key: 'font', label: '字体大小', icon: '' },
      { key: 'theme', label: '深色模式', icon: 'set-moon.png' },
      { key: 'video', label: '视频播放设置', icon: 'set-play.png' },
      { key: 'images', label: '移动网络下自动加载图片', icon: 'set-wifi.png' },
    ],
  },
  {
    key: 'support',
    title: '关于与支持',
    items: [
      { key: 'about', label: '关于自戎贡耕', icon: 'set-info.png' },
      { key: 'feedback', label: '意见反馈', icon: 'profile-bio-dark.png' },
      { key: 'contact', label: '联系客服', icon: 'set-headset.png' },
      { key: 'privacy', label: '隐私政策', icon: 'set-shield.png' },
      { key: 'terms', label: '用户协议', icon: 'set-clipboard.png' },
    ],
  },
]

const fontOptions: Record<SettingsFont, string> = { standard: '标准', large: '大', 'extra-large': '特大' }
const themeOptions: Record<SettingsTheme, string> = { system: '跟随系统', light: '浅色', dark: '深色' }
const notices: Partial<Record<SettingKey, string>> = {
  cache: '当前没有可手动清理的缓存。',
  video: '直播通过微信播放，播放行为由微信管理。',
  images: '当前按页面需要加载商品和店铺图片，暂未开放移动网络图片开关。',
  feedback: '请在微信小程序内打开意见反馈。',
  contact: '请在微信小程序内打开在线客服。',
}

const rows = sections.flatMap(section => section.items)
const preferences = ref(readPreferences())
const signedIn = ref(false)
const profile = ref<ConsumerProfile | null>(null)
const profileAvatar = ref('')
const profileError = ref('')
const systemDark = ref(false)
const versionLabel = ref('')
const messagePrefs = ref<MessagePreferences>()
const savingMessages = ref(false)
let requestVersion = 0

const displayName = computed(() => signedIn.value ? profile.value?.nickname || '自戎贡耕用户' : '登录自戎贡耕')
const dark = computed(() => preferences.value.theme === 'dark'
  || (preferences.value.theme === 'system' && systemDark.value))

const valueLabels = computed<Partial<Record<SettingKey, string>>>(() => ({
  cache: '暂无可清理',
  video: '由微信管理',
  font: '本页 · ' + fontOptions[preferences.value.font],
  theme: '本页 · ' + themeOptions[preferences.value.theme],
  images: '暂未开放',
  about: versionLabel.value,
}))

function iconPath(file: string) {
  return '/static/storefront/icons/' + file
}

function goBack() {
  if (getCurrentPages().length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/mine/index' })
}

function notice(title: string, content: string) {
  uni.showModal({ title, content, showCancel: false })
}

function openLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }

async function loadProfile() {
  const version = ++requestVersion
  signedIn.value = isLoggedIn()
  const access = token()
  profile.value = null
  profileAvatar.value = ''
  profileError.value = ''
  messagePrefs.value = undefined
  if (!signedIn.value) return
  void fetchMessagePreferences().then(values => {
    if (version === requestVersion && access === token()) messagePrefs.value = values
  }).catch(() => {})
  try {
    const account = await fetchMe()
    if (version !== requestVersion || access !== token()) return
    profile.value = account
    if (account.avatar_url) void downloadConsumerPhoto(account.avatar_url).then(path => {
      if (version === requestVersion && access === token()) profileAvatar.value = path
    }).catch(() => {})
  } catch {
    if (version !== requestVersion) return
    signedIn.value = isLoggedIn()
    if (signedIn.value) profileError.value = '资料加载失败，可在个人资料页重试'
  }
}

function openProfile() {
  if (!isLoggedIn()) return openLogin()
  uni.navigateTo({ url: '/pages/mine/profile' })
}

function confirmLogout() {
  uni.showModal({
    title: '退出登录',
    content: '确认退出当前消费者账号？',
    async success(result) {
      if (!result.confirm) return
      try {
        await logout()
        void loadProfile()
        uni.showToast({ title: '已退出登录', icon: 'success' })
      } catch {
        uni.showToast({ title: '退出失败，请重试', icon: 'none' })
      }
    },
  })
}

function syncNav() {
  uni.setNavigationBarColor({
    frontColor: dark.value ? '#ffffff' : '#000000',
    backgroundColor: dark.value ? '#111114' : '#f5f5f7',
  })
}

function updatePreferences(next: Partial<typeof preferences.value>) {
  const updated = { ...preferences.value, ...next }
  try {
    savePreferences(updated)
    preferences.value = updated
    if (next.theme) syncNav()
  } catch {
    uni.showToast({ title: '保存失败，请重试', icon: 'none' })
  }
}

function toggleOrderBadges() {
  updatePreferences({ orderBadges: !preferences.value.orderBadges })
}

function isInboxKey(key: SettingKey): key is MessageCategory {
  return key === 'order' || key === 'live' || key === 'offers' || key === 'system'
}

async function toggleInbox(key: MessageCategory) {
  if (!messagePrefs.value || savingMessages.value) return
  const previous = messagePrefs.value
  const nextVal = !previous[key]
  const account = token()
  savingMessages.value = true
  messagePrefs.value = { ...previous, [key]: nextVal }
  try {
    const result = await updateMessagePreferences(messagePrefs.value)
    if (account === token()) messagePrefs.value = result
  } catch {
    if (account === token()) {
      messagePrefs.value = previous
      uni.showToast({ title: '保存通知设置失败', icon: 'none' })
    }
  } finally {
    savingMessages.value = false
  }
}

function choosePreference<K extends 'font' | 'theme'>(key: K, options: Record<typeof preferences.value[K], string>) {
  const choices = (Object.keys(options) as Array<typeof preferences.value[K]>)
  uni.showActionSheet({
    itemList: choices.map(choice => options[choice]),
    success(result) {
      const choice = choices[result.tapIndex]
      if (choice) updatePreferences({ [key]: choice })
    },
  })
}

function nativeOpenType(key: SettingKey): 'feedback' | 'contact' | undefined {
  // #ifdef MP-WEIXIN
  if (key === 'contact' || key === 'feedback') return key
  // #endif
  return undefined
}

function openItem(key: SettingKey) {
  if (key === 'security') return uni.navigateTo({ url: securityHome })
  if (key === 'font') return choosePreference('font', fontOptions)
  if (key === 'theme') return choosePreference('theme', themeOptions)
  if (key === 'privacy' || key === 'terms') return openPolicy(key)
  if (key === 'about') return notice('关于自戎贡耕', ['自戎贡耕 · 本地农产与直播带货', versionLabel.value].filter(Boolean).join('\n'))
  if (nativeOpenType(key)) return
  const content = notices[key]
  const row = rows.find(item => item.key === key)
  if (content && row) notice(row.label, content)
}

onLoad(() => {
  // #ifdef MP-WEIXIN
  const info = uni.getAccountInfoSync?.()?.miniProgram
  if (info?.version) versionLabel.value = '当前版本 v' + info.version
  else if (info?.envVersion === 'develop') versionLabel.value = '开发版'
  else if (info?.envVersion === 'trial') versionLabel.value = '体验版'
  // #endif
})

onShow(() => {
  const app = uni.getAppBaseInfo?.()
  systemDark.value = (app?.theme || app?.hostTheme) === 'dark'
  // #ifdef H5
  systemDark.value = typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches
  // #endif
  syncNav()
  void loadProfile()
})
</script>

<style scoped src="./settings.css"></style>
