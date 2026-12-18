<template>
  <view class="terms-page ui-page ui-reading-page">
    <AccountPageHeader :title="pageTitle" banner />
    <view class="terms-content">
      <view class="document-card">
        <template v-if="document">
          <text class="document-title" role="heading">{{ document.title }}</text>
          <view class="document-meta">
            <text>版本 {{ document.version }}</text>
            <text>生效 {{ effectiveLabel }}</text>
          </view>
          <text class="document-body">{{ document.body }}</text>
        </template>
        <template v-else>
          <text class="document-title" role="heading">{{ pageTitle }}</text>
          <text class="document-state" role="status">{{ loading ? '正在加载…' : failed ? '暂时无法读取该版本' : '正式版本尚未发布' }}</text>
          <button v-if="failed" class="privacy-link" @tap="load">重新加载</button>
        </template>
        <button v-if="kind === 'privacy'" class="privacy-link" @tap="openNativePrivacy">
          查看微信隐私保护指引 <MarketIcon name="chevron" :size="18" />
        </button>
        <button v-if="document && !version && signedIn" class="privacy-link" @tap="reviewConsent">
          查看协议确认状态 <MarketIcon name="chevron" :size="18" />
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import { fetchConsumerPolicies, fetchConsumerPolicy, isLoggedIn, type ConsumerPolicyDocument, type ConsumerPolicyKind } from '@/services/consumer'
import { openNativePrivacy } from '@/services/policies'

const kind = ref<ConsumerPolicyKind>('terms')
const version = ref('')
const document = ref<ConsumerPolicyDocument>()
const signedIn = ref(false)
const loading = ref(false)
const failed = ref(false)
const pageTitle = computed(() => kind.value === 'privacy' ? '隐私指引' : '用户协议')
const effectiveLabel = computed(() => document.value
  ? new Date(Date.parse(document.value.effective_at) + 8 * 60 * 60 * 1000).toISOString().slice(0, 10) : '')

async function load() {
  if (loading.value) return
  loading.value = true
  failed.value = false
  try {
    document.value = version.value
      ? await fetchConsumerPolicy(kind.value, version.value)
      : (await fetchConsumerPolicies()).find(item => item.kind === kind.value)
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
}

function reviewConsent() { uni.navigateTo({ url: '/pages/auth/login?policy=1' }) }

onLoad(params => {
  kind.value = params?.kind === 'privacy' ? 'privacy' : 'terms'
  if (typeof params?.version === 'string') version.value = params.version
  void load()
})
onShow(() => { signedIn.value = isLoggedIn() })
</script>

<style scoped>
.terms-page { --ui-header-background: #f5f5f7; min-height: 100vh; background: #f5f5f7; color: #18181b; }
.terms-content { position: relative; padding: 8px var(--ui-gutter) calc(18px + var(--ui-safe-bottom)); }
.document-card { padding: var(--ui-card-pad); border-radius: 16px; border: 1px solid #ececf0; background: #fff; box-shadow: 0 2px 10px rgba(24, 24, 27, 0.04); }
.document-title { display: block; color: #18181b; font-size: clamp(20px, 5.4vw, 28px); font-weight: 800; line-height: 1.25; }
.document-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; margin-top: 8px; color: #6b7280; font-size: 12px; }
.privacy-link { display: flex; align-items: center; gap: 4px; min-height: 44px; margin: 4px 0 0; padding: 0; border: 0; background: transparent; color: #dc2430; font-size: 14px; line-height: 1.4; font-weight: 700; text-align: left; }
.privacy-link::after { border: 0; }
.document-body { display: block; margin-top: 16px; font-size: 14px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.document-state { display: block; margin: 14px 0; color: #6b7280; }
</style>