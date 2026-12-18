import { createRouter, createWebHistory } from 'vue-router'
import { merchantSession } from '../api/merchant'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { title: '商家登录' } },
    { path: '/platform-login', redirect: '/platform-review' },
    { path: '/', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '工作台' } },
    { path: '/live/:sessionId/shop-report', name: 'live-shop-report', component: () => import('../views/WechatShopLiveReportView.vue'), meta: { title: '微信小店直播复盘' } },
    { path: '/live/shop-comparison', name: 'live-shop-comparison', component: () => import('../views/WechatShopLiveCompareView.vue'), meta: { title: '微信小店直播跨场次对比' } },
    { path: '/live', name: 'live', component: () => import('../views/MerchantLiveView.vue'), meta: { title: '直播带货' } },
    { path: '/orders/:id', name: 'order-detail', component: () => import('../views/OrderDetailView.vue'), meta: { title: '订单详情' } },
    { path: '/orders', name: 'orders', component: () => import('../views/OrdersView.vue'), meta: { title: '订单管理' } },
    { path: '/wechat-shop-fund-periods', name: 'wechat-shop-fund-periods', component: () => import('../views/WechatShopPeriodView.vue'), meta: { title: '小店账期汇总' } },
    { path: '/wechat-shop-settlement', name: 'wechat-shop-settlement', component: () => import('../views/WechatShopSettlementView.vue'), meta: { title: '小店结算对账' } },
    { path: '/wechat-shop-orders', name: 'wechat-shop-orders', component: () => import('../views/WechatShopTradeView.vue'), meta: { title: '微信小店订单' } },
    { path: '/wechat-shop-operations', name: 'wechat-shop-operations', component: () => import('../views/WechatShopOperationsView.vue'), meta: { title: '微信小店试运营工作台' } },
    { path: '/wechat-shop-operations/alerts', name: 'wechat-shop-alerts', component: () => import('../views/WechatShopAlertsView.vue'), meta: { title: '微信小店异常告警' } },
    { path: '/wechat-shop-operations/readiness', name: 'wechat-shop-readiness', component: () => import('../views/WechatShopReadinessView.vue'), meta: { title: '微信小店试运营上线检查' } },
    { path: '/fulfillment', name: 'fulfillment', component: () => import('../views/OrdersView.vue'), meta: { title: '配送履约' } },
    { path: '/delivery-settings', name: 'delivery-settings', component: () => import('../views/DeliverySettingsView.vue'), meta: { title: '配送设置' } },
    { path: '/products', name: 'products', component: () => import('../views/ProductsView.vue'), meta: { title: '商品管理' } },
    { path: '/products/:id/batches', name: 'product-batches', component: () => import('../views/ProductBatchesView.vue'), meta: { title: '商品产地与批次' } },
    { path: '/consumer-reviews', name: 'consumer-reviews', component: () => import('../views/ConsumerReviewsView.vue'), meta: { title: '消费者评价' } },
    { path: '/order-invoices', name: 'order-invoices', component: () => import('../views/MerchantInvoicesView.vue'), meta: { title: '订单开票' } },
    { path: '/affiliate', name: 'affiliate', component: () => import('../views/MerchantAffiliateView.vue'), meta: { title: '商品推广' } },
    { path: '/coupons', name: 'merchant-coupons', component: () => import('../views/MerchantCouponsView.vue'), meta: { title: '店铺优惠券' } },
    { path: '/inventory', name: 'inventory', component: () => import('../views/InventoryView.vue'), meta: { title: '库存管理' } },
    { path: '/store', name: 'store', component: () => import('../views/StoreView.vue'), meta: { title: '店铺装修' } },
    { path: '/qualification', name: 'qualification', component: () => import('../views/QualificationView.vue'), meta: { title: '资质认证' } },
    { path: '/platform-analytics', name: 'platform-analytics', component: () => import('../views/PlatformAnalyticsView.vue'), meta: { title: '平台运营分析' } },
    { path: '/platform-membership', name: 'platform-membership', component: () => import('../views/PlatformMembershipView.vue'), meta: { title: '私域会员与邀请' } },
    { path: '/platform-storefront', name: 'platform-storefront', component: () => import('../views/PlatformStorefrontView.vue'), meta: { title: '首页运营与上线自检' } },
    { path: '/platform-refunds', name: 'platform-refunds', component: () => import('../views/RefundWorkbenchView.vue'), meta: { title: '退款售后' } },
    { path: '/platform-trade-bills', name: 'platform-trade-bills', component: () => import('../views/PlatformTradeBillsView.vue'), meta: { title: '交易账单对账' } },
    { path: '/platform-fund-bills', name: 'platform-fund-bills', component: () => import('../views/PlatformFundBillsView.vue'), meta: { title: '资金账单对账' } },
    { path: '/platform-payments', name: 'platform-payments', component: () => import('../views/PaymentInvestigationsView.vue'), meta: { title: '支付异常对账' } },
    { path: '/platform-wechat-shipping', name: 'platform-wechat-shipping', component: () => import('../views/PlatformWechatShippingView.vue'), meta: { title: '微信发货同步' } },
    { path: '/platform-affiliate', name: 'platform-affiliate', component: () => import('../views/PlatformAffiliateView.vue'), meta: { title: '平台分销管理' } },
    { path: '/platform-live/:sessionId/shop-report', name: 'platform-live-shop-report', component: () => import('../views/WechatShopLiveReportView.vue'), props: { platform: true }, meta: { title: '微信小店直播复盘' } },
    { path: '/platform-live/shop-comparison', name: 'platform-live-shop-comparison', component: () => import('../views/WechatShopLiveCompareView.vue'), props: { platform: true }, meta: { title: '微信小店直播跨场次对比' } },
    { path: '/platform-live', name: 'platform-live', component: () => import('../views/PlatformLiveView.vue'), meta: { title: '直播场次报表' } },
    { path: '/platform-wechat-shop-fund-periods', name: 'platform-wechat-shop-fund-periods', component: () => import('../views/WechatShopPeriodView.vue'), props: { platform: true }, meta: { title: '小店账期汇总' } },
    { path: '/platform-wechat-shop-settlement', name: 'platform-wechat-shop-settlement', component: () => import('../views/WechatShopSettlementView.vue'), props: { platform: true }, meta: { title: '小店结算对账' } },
    { path: '/platform-wechat-shop-orders', name: 'platform-wechat-shop-orders', component: () => import('../views/WechatShopTradeView.vue'), props: { platform: true }, meta: { title: '微信小店订单' } },
    { path: '/platform-wechat-shop-operations', name: 'platform-wechat-shop-operations', component: () => import('../views/WechatShopOperationsView.vue'), props: { platform: true }, meta: { title: '微信小店试运营工作台' } },
    { path: '/platform-wechat-shop-operations/alerts', name: 'platform-wechat-shop-alerts', component: () => import('../views/WechatShopAlertsView.vue'), props: { platform: true }, meta: { title: '微信小店异常告警' } },
    { path: '/platform-wechat-shop-operations/readiness', name: 'platform-wechat-shop-readiness', component: () => import('../views/WechatShopReadinessView.vue'), props: { platform: true }, meta: { title: '微信小店试运营上线检查' } },
    { path: '/platform-wechat-shop-operations/pilot', name: 'platform-wechat-shop-pilot', component: () => import('../views/WechatShopPilotView.vue'), meta: { title: '首店灰度与值守' } },
    { path: '/platform-withdrawals', name: 'platform-withdrawals', component: () => import('../views/PlatformWithdrawalsView.vue'), meta: { title: '佣金提现审核' } },
    { path: '/platform-review', name: 'platform-review', component: () => import('../views/PlatformReviewView.vue'), meta: { title: '平台资质审核' } },
    { path: '/platform-product-batches', name: 'platform-product-batches', component: () => import('../views/ProductBatchesView.vue'), props: { platform: true }, meta: { title: '产地批次审核' } },
    { path: '/platform-announcements', name: 'platform-announcements', component: () => import('../views/PlatformAnnouncementsView.vue'), meta: { title: '站内公告' } },
    { path: '/platform-coupons', name: 'platform-coupons', component: () => import('../views/PlatformCouponsView.vue'), meta: { title: '平台优惠券' } },
    { path: '/platform-feedback', name: 'platform-feedback', component: () => import('../views/PlatformFeedbackView.vue'), meta: { title: '消费者反馈工单' } },
    { path: '/platform-consumer-reviews', name: 'platform-consumer-reviews', component: () => import('../views/ConsumerReviewsView.vue'), props:{ platform:true }, meta: { title: '消费者评价审核' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (typeof to.name === 'string' && to.name.startsWith('platform-')) return
  if (to.name !== 'login' && !merchantSession.token) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.name === 'login' && merchantSession.token) return { name: 'dashboard' }
})

router.afterEach((to) => {
  if (typeof document === 'undefined') return
  const pageTitle = typeof to.meta.title === 'string' ? to.meta.title : '工作台'
  const isPlatform = typeof to.name === 'string' && to.name.startsWith('platform-')
  document.title = `${pageTitle} · 自戎贡耕${isPlatform ? '平台运营中心' : '商家中心'}`
})

export default router
