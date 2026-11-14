<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { merchantApi, merchantSession, type MerchantStore } from '../api/merchant'
import AppIcon from '../components/AppIcon.vue'
import { RouterLink } from 'vue-router'

const stores = ref<MerchantStore[]>([])
const selectedId = ref('')
const loading = ref(true)
const error = ref('')
const selectedStore = computed(() => stores.value.find((store) => store.id === selectedId.value) ?? stores.value[0] ?? null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const profile = await merchantApi.me()
    merchantSession.profile = profile
    stores.value = profile.stores
    if (!stores.value.some((store) => store.id === selectedId.value)) selectedId.value = stores.value[0]?.id ?? ''
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '店铺信息加载失败。'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="page-flow"><div class="page-heading"><div><span class="eyebrow">STORE PROFILE · 店铺档案</span><h1>店铺信息</h1><p>您的农场名片，让本地邻居更了解每一份新鲜的来源。</p></div><RouterLink to="/qualification" class="data-badge"><span class="data-indicator" />{{ merchantSession.profile?.qualification_status === 'approved' ? '资质审核已通过' : merchantSession.profile?.qualification_status === 'pending' ? '资质审核中' : merchantSession.profile?.qualification_status === 'rejected' ? '资质审核未通过' : '尚未资质认证' }} →</RouterLink></div>
    <div v-if="error" class="alert-error"><AppIcon name="info" /><span>{{ error }}</span><button @click="load">重试</button></div>
    <div v-if="loading" class="panel state-placeholder">正在加载店铺资料...</div>
    <div v-else-if="selectedStore" class="store-layout">
      <div class="store-main"><section class="panel store-intro"><div class="store-hero"><span class="store-hero-badge">FRESH · LOCAL · GOOD</span><div class="store-hero-art">🥬 <span>🥕</span> 🍓</div></div><div class="store-identity"><div class="store-avatar">青</div><div class="store-name"><h2>{{ selectedStore.name }}</h2><p>{{ selectedStore.slug }}</p></div><span class="status-pill" :class="{ 'status-pill--muted': selectedStore.status !== 'active' }"><span />{{ selectedStore.status === 'active' ? '正常营业' : '暂停营业' }}</span></div><p class="store-description">{{ selectedStore.description || '尚未填写店铺介绍。' }}</p></section>
      <section class="panel store-details"><div class="panel-header"><div><span class="section-kicker">STORE DETAILS</span><h3>基础资料</h3></div><span class="coming-soon-chip">只读展示</span></div><dl class="detail-grid"><div><dt>店铺名称</dt><dd>{{ selectedStore.name }}</dd></div><div><dt>店铺标识</dt><dd>{{ selectedStore.slug }}</dd></div><div><dt>所在省份</dt><dd>{{ selectedStore.province || '未填写' }}</dd></div><div><dt>所在城市</dt><dd>{{ selectedStore.city || '未填写' }}</dd></div><div><dt>所在区县</dt><dd>{{ selectedStore.district || '未填写' }}</dd></div><div><dt>详细地址</dt><dd>{{ selectedStore.address_line || '未填写' }}</dd></div></dl><div class="detail-hint"><AppIcon name="info" :size="18" /><span>店铺资料来自商家管理 API。资质认证请前往 <RouterLink to="/qualification" class="text-link">资质认证中心</RouterLink>，店铺资料编辑将在后续阶段开放。</span></div></section></div>
      <aside class="store-aside"><section class="panel store-side-card"><div class="panel-header"><div><span class="section-kicker">STORE STATUS</span><h3>营业信息</h3></div></div><div class="store-status-banner"><span class="store-status-icon"><AppIcon name="check" :size="26" /></span><div><strong>{{ selectedStore.status === 'active' && merchantSession.profile?.qualification_status === 'approved' ? '店铺正常展示' : '店铺暂不对外展示' }}</strong><small>同时校验店铺营业状态和商家资质认证状态</small></div></div><div class="store-info-row"><span>商家归属</span><strong>已关联商家</strong></div><div class="store-info-row"><span>经营区域</span><strong>{{ selectedStore.district || selectedStore.city || '待填写' }}</strong></div><div class="store-info-row"><span>店铺封面</span><strong>{{ selectedStore.cover_url ? '已配置' : '待上传' }}</strong></div></section><section class="panel next-up-card"><div class="next-up-icon"><AppIcon name="sparkle" :size="24" /></div><h3>把店铺经营得更好</h3><p>可以先完成 <RouterLink class="text-link" to="/qualification">资质认证</RouterLink>，店铺装修、营业时间和配送范围管理将在后续开放。</p><span>部分功能规划中</span></section></aside>
    </div>
    <div v-else class="panel state-placeholder">暂无可展示店铺。请先执行演示数据初始化。</div>
    <p class="page-footnote">演示页面不会提交任何修改；目前公开接口仅返回符合上架条件的店铺。</p>
  </div>
</template>
