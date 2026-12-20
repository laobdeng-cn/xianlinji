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
  <main class="login-page merchant-login">
    <section class="merchant-login-visual" aria-label="自戎贡耕商家中心">
      <div class="merchant-login-brand">
        <span class="brand-icon"><AppIcon name="basket" :size="20" /></span>
        <strong>自戎贡耕</strong>
      </div>
      <div class="merchant-login-intro">
        <span class="merchant-login-badge">本地农产品电商 · 产地直供</span>
        <h1>商家中心</h1>
        <p>把新鲜好物，送到邻里餐桌。一站式管理订单履约、商品库存、店铺优惠券与直播带货。</p>
      </div>
      <div class="merchant-login-tags">
        <span>订单履约</span>
        <span>商品库存</span>
        <span>直播推广</span>
        <span>店铺优惠券</span>
      </div>
    </section>
    <section class="login-form-area">
      <div class="login-card">
        <div class="form-brand">
          <span class="brand-icon"><AppIcon name="basket" :size="20" /></span>
          <div>
            <strong>自戎贡耕</strong>
            <small>商家中心</small>
          </div>
        </div>
        <h2>商家登录</h2>
        <p class="login-subtitle">请使用店铺管理员账号登录工作台。</p>
        <form @submit.prevent="submit">
          <label class="login-label" for="merchant-email">登录邮箱</label>
          <div class="login-input">
            <AppIcon name="users" :size="17" />
            <input id="merchant-email" v-model="email" type="email" autocomplete="username" placeholder="请输入管理员邮箱" required />
          </div>
          <label class="login-label" for="merchant-password">登录密码</label>
          <div class="login-input">
            <AppIcon name="shield" :size="17" />
            <input id="merchant-password" v-model="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" placeholder="请输入管理员密码" required />
            <button type="button" :aria-pressed="showPassword" @click="showPassword = !showPassword">{{ showPassword ? '隐藏' : '显示' }}</button>
          </div>
          <p v-if="error" class="login-error" role="alert">{{ error }}</p>
          <button class="login-submit" :disabled="loading" type="submit">
            {{ loading ? '正在验证…' : '安全登录' }}<AppIcon name="arrow" :size="17" />
          </button>
        </form>
        <div class="review-entry">
          <RouterLink to="/platform-review">平台资质审核员入口 <AppIcon name="chevron" :size="14" /></RouterLink>
        </div>
      </div>
    </section>
  </main>
</template>

<style scoped>
.merchant-login { min-height: 100vh; grid-template-columns: minmax(0, 1.04fr) minmax(0, 0.96fr); background: #f5f5f7; }
.form-brand { display: flex; align-items: center; gap: 11px; margin-bottom: 24px; }
.form-brand strong { display: block; color: #1a1a1a; font-size: 20px; font-weight: 800; line-height: 1.1; }
.form-brand small { display: block; color: #8c8c8c; font-size: 11px; margin-top: 3px; }
.login-input svg { flex: none; color: #8c8c8c; margin-right: 9px; }

.merchant-login-visual {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 560px;
  padding: clamp(28px, 4.5vw, 64px);
  color: #ffffff;
  background-color: #1a1215;
  background-image:
    linear-gradient(145deg, rgba(20, 14, 17, 0.88) 0%, rgba(86, 16, 26, 0.74) 55%, rgba(220, 36, 48, 0.48) 100%),
    url('../assets/merchant-login-harvest.jpg');
  background-position: center, 66% bottom;
  background-size: cover;
  background-repeat: no-repeat;
}
.merchant-login-brand { display: flex; align-items: center; gap: 11px; font-size: 20px; font-weight: 800; letter-spacing: 0.04em; }
.merchant-login-intro { max-width: 460px; margin: auto 0; padding: 36px 0; }
.merchant-login-badge {
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.14);
  border: 1px solid rgba(255, 255, 255, 0.22);
  color: #ffe7e9;
  font-size: 12px;
  font-weight: 600;
}
.merchant-login-intro h1 { margin: 18px 0 12px; font-size: clamp(34px, 3.8vw, 52px); font-weight: 830; line-height: 1.15; letter-spacing: -0.02em; }
.merchant-login-intro p { margin: 0; color: rgba(255, 240, 242, 0.88); font-size: 14px; line-height: 1.75; }
.merchant-login-tags { display: flex; flex-wrap: wrap; gap: 8px; }
.merchant-login-tags span { padding: 6px 12px; border-radius: 999px; background: rgba(255, 255, 255, 0.1); border: 1px solid rgba(255, 255, 255, 0.16); font-size: 12px; color: #ffffff; }

.merchant-login .login-form-area { background: #f5f5f7; }
.merchant-login .login-card { width: min(100%, 420px); background: #ffffff; border: 1px solid #ececf1; border-radius: 20px; padding: 34px 32px; box-shadow: 0 14px 40px rgba(15, 23, 42, 0.06); }
.merchant-login .login-card h2 { margin: 0 0 6px; font-size: 24px; color: #1a1a1a; letter-spacing: -0.02em; }
.merchant-login .login-subtitle { color: #666666; margin: 0 0 24px; font-size: 13px; }
.merchant-login .login-label { color: #33333b; margin-top: 16px; font-size: 13px; }
.merchant-login .login-input { height: 46px; border: 1px solid #e2e3ea; border-radius: 11px; background: #ffffff; }
.merchant-login .login-input:focus-within { border-color: #dc2430; box-shadow: 0 0 0 3px rgba(220, 36, 48, 0.1); }
.merchant-login .login-input input { color: #1a1a1a; }
.merchant-login .login-input input:focus-visible { outline: none; }
.merchant-login .login-input input::placeholder { color: #9a9aa6; }
.merchant-login .login-input button { color: #dc2430; }
.merchant-login .login-submit { min-height: 46px; border: 0; border-radius: 999px; background: linear-gradient(100deg, #eb323f 0%, #d41c2b 100%); box-shadow: 0 8px 18px rgba(220, 36, 48, 0.24); }
.merchant-login .login-submit:hover:not(:disabled) { filter: brightness(0.95); }
.merchant-login .review-entry { margin-top: 22px; }
.merchant-login .review-entry a { color: #666666; display: inline-flex; align-items: center; gap: 4px; font-size: 13px; }
.merchant-login .review-entry a:hover { color: #dc2430; }

@media (max-width: 850px) {
  .merchant-login { display: block; }
  .merchant-login-visual { min-height: 220px; padding: 24px; }
  .merchant-login-intro { padding: 18px 0 12px; }
  .merchant-login-intro h1 { font-size: 28px; }
  .merchant-login-tags { display: none; }
}
</style>
