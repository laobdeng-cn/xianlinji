import { createRouter, createWebHistory } from 'vue-router'
import { merchantSession } from '../api/merchant'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/login', name: 'login', component: () => import('../views/LoginView.vue'), meta: { title: '商家登录' } },
    { path: '/', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '工作台' } },
    { path: '/products', name: 'products', component: () => import('../views/ProductsView.vue'), meta: { title: '商品管理' } },
    { path: '/inventory', name: 'inventory', component: () => import('../views/InventoryView.vue'), meta: { title: '库存管理' } },
    { path: '/store', name: 'store', component: () => import('../views/StoreView.vue'), meta: { title: '店铺信息' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach((to) => {
  if (to.name !== 'login' && !merchantSession.token) return { name: 'login', query: { redirect: to.fullPath } }
  if (to.name === 'login' && merchantSession.token) return { name: 'dashboard' }
})

export default router
