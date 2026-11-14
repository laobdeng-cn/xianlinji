import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'dashboard', component: () => import('../views/DashboardView.vue'), meta: { title: '工作台' } },
    { path: '/products', name: 'products', component: () => import('../views/ProductsView.vue'), meta: { title: '商品管理' } },
    { path: '/store', name: 'store', component: () => import('../views/StoreView.vue'), meta: { title: '店铺信息' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

export default router
