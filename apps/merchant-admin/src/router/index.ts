import { createRouter, createWebHistory } from 'vue-router'
import { merchantSession } from '../api/merchant'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { title: '商家登录' } },
    { path: '/', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '工作台' } },
    { path: '/orders/:id', name: 'order-detail', component: () => import('../views/OrderDetailView.vue'), meta: { title: '订单详情' } },
    { path: '/orders', name: 'orders', component: () => import('../views/OrdersView.vue'), meta: { title: '订单管理' } },
    { path: '/fulfillment', name: 'fulfillment', component: () => import('../views/OrdersView.vue'), meta: { title: '配送履约' } },
    { path: '/products', name: 'products', component: () => import('../views/ProductsView.vue'), meta: { title: '商品管理' } },
    { path: '/inventory', name: 'inventory', component: () => import('../views/InventoryView.vue'), meta: { title: '库存管理' } },
    { path: '/store', name: 'store', component: () => import('../views/StoreView.vue'), meta: { title: '店铺信息' } },
    { path: '/qualification', name: 'qualification', component: () => import('../views/QualificationView.vue'), meta: { title: '资质认证' } },
    { path: '/platform-analytics', name: 'platform-analytics', component: () => import('../views/PlatformAnalyticsView.vue'), meta: { title: '平台运营分析' } },
    { path: '/platform-refunds', name: 'platform-refunds', component: () => import('../views/RefundWorkbenchView.vue'), meta: { title: '退款售后' } },
    { path: '/platform-payments', name: 'platform-payments', component: () => import('../views/PaymentInvestigationsView.vue'), meta: { title: '支付异常对账' } },
    { path: '/platform-review', name: 'platform-review', component: () => import('../views/PlatformReviewView.vue'), meta: { title: '平台资质审核' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (to.name === 'platform-review' || to.name === 'platform-payments' || to.name === 'platform-refunds' || to.name === 'platform-analytics') return
  if (to.name !== 'login' && !merchantSession.token) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.name === 'login' && merchantSession.token) return { name: 'dashboard' }
})

export default router
