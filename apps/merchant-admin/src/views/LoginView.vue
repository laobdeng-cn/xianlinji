<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { RouterLink } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { ApiError, clearAccessToken, merchantApi, merchantSession, setAccessToken } from '../api/merchant'

const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const showPassword = ref(false)
const loading = ref(false)
const error = ref('')

async function submit() {
  if (!email.value.trim() || !password.value) { error.value = '请输入登录邮箱和密码。'; return }
  loading.value = true
  error.value = ''
  try {
    const result = await merchantApi.login(email.value.trim().toLowerCase(), password.value)
    setAccessToken(result.access_token)
    merchantSession.profile = await merchantApi.me()
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    await router.replace(redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/')
  } catch (reason) {
    // A successful token exchange followed by a failed profile request must not leave a half-session.
    clearAccessToken()
    error.value = reason instanceof ApiError ? reason.message : '登录失败，请稍后重试。'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page"><section class="login-scene"><div class="login-scene-inner"><div class="login-scene-brand"><span><AppIcon name="leaf" :size="29" /></span><strong>鲜邻集</strong></div><h1>本地农产品<br />商家工作台</h1><p>在一个工作台管理商品、库存、发货与售后。</p></div></section>
    <section class="login-form-area"><div class="login-card"><h2>商家登录</h2><p class="login-subtitle">请使用商家管理账号登录。</p>
      <form @submit.prevent="submit"><label class="login-label" for="merchant-email">登录邮箱</label><div class="login-input"><input id="merchant-email" v-model="email" type="email" autocomplete="username" placeholder="请输入管理员邮箱" required /></div><label class="login-label" for="merchant-password">登录密码</label><div class="login-input"><input id="merchant-password" v-model="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" placeholder="请输入管理员密码" required /><button type="button" @click="showPassword = !showPassword">{{ showPassword ? '隐藏' : '显示' }}</button></div>
        <p v-if="error" class="login-error" role="alert">{{ error }}</p><button class="login-submit" :disabled="loading" type="submit">{{ loading ? '正在验证...' : '安全登录' }}<AppIcon name="arrow" :size="18" /></button>
      </form><div class="login-note"><AppIcon name="info" :size="18" /><span>管理员账号由已有商家店铺通过本地初始化命令配置，不开放自助注册。</span></div>
    <div class="review-entry"><RouterLink to="/platform-review">平台资质审核员入口 →</RouterLink></div></div></section>
  </div>
</template>
