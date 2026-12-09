import { DEMO_REVIEW_PRODUCT, DEMO_REVIEW_STORE, type Review, type ReviewTarget } from './reviews'

const root = '/static/storefront/'
export const reviewSampleImages = [
  root + 'sample-strawberry.jpg', root + 'sample-strawberry-detail.jpg',
  root + 'strawberry-gallery-banner.jpg',
]
export const reviewSampleStore = {
  name: '城郊绿源家庭农场', image: root + 'sample-farm.jpg', description: '自家种植 · 产地直发 · 当季新鲜',
}
export const reviewSampleTarget: ReviewTarget = {
  id: 'berry-review', orderId: 'sample-4', orderNumber: 'DEMO202611220001', storeOrderId: 'sample-4',
  storeId: DEMO_REVIEW_STORE, storeName: reviewSampleStore.name, productId: DEMO_REVIEW_PRODUCT,
  name: '富顺生态草莓（奶油香甜 现摘现发）', unit: '500g/盒', price: '39.90',
  image: reviewSampleImages[0], orderedAt: '2026-11-22T11:30:00+08:00', completedAt: '2026-11-25T11:30:00+08:00',
}

export const reviewExamples: Review[] = [
  {
    target: { ...reviewSampleTarget, id: 'showcase-berry-1', storeOrderId: 'showcase-1' },
    author: '清风小草莓', avatar: root + 'home/strawberry-live.jpg', anonymous: false,
    createdAt: '2026-11-24T09:18:00+08:00', score: 5, service: { delivery: 5, service: 5, packing: 5 },
    comment: '草莓特别新鲜！果个均匀，果香浓郁，奶油香甜。包装也很用心，没有压坏，强烈推荐！',
    images: reviewSampleImages, tags: ['新鲜度高', '口感香甜', '包装很好'],
    reply: '感谢您的认可与分享！我们坚持产地直发、现摘现发，欢迎下次再来。', helpful: 68, sample: true,
  },
  {
    target: { ...reviewSampleTarget, id: 'showcase-berry-2', storeOrderId: 'showcase-2' },
    author: '山野闲人', avatar: root + 'mine/rural-landscape.jpg', anonymous: false,
    createdAt: '2026-11-23T16:37:00+08:00', score: 5, service: { delivery: 5, service: 5, packing: 5 },
    comment: '果子大又甜，汁水足，和描述的一样。物流也很快，隔天就收到了，完全没有磕碰。',
    images: [reviewSampleImages[2], reviewSampleImages[0]], tags: ['口感香甜', '物流很快'],
    reply: '感谢您的好评！让您收到新鲜美味的草莓是我们的动力，期待再次光临。', helpful: 41, sample: true,
  },
  {
    target: { ...reviewSampleTarget, id: 'showcase-berry-3', storeOrderId: 'showcase-3' },
    author: '橘子汽水', avatar: root + 'mine/profile-avatar.jpg', anonymous: false,
    createdAt: '2026-11-22T11:05:00+08:00', score: 4, service: { delivery: 5, service: 5, packing: 4 },
    comment: '果子新鲜，酸甜适中。商家详细介绍了冷藏保存的方法，吃着很放心。',
    images: [], tags: ['新鲜度高', '服务周到'], helpful: 16, sample: true,
  },
  {
    target: { ...reviewSampleTarget, id: 'showcase-berry-4', storeOrderId: 'showcase-4' },
    author: '匿名用户', anonymous: true, createdAt: '2026-11-20T12:01:00+08:00',
    score: 3, service: { delivery: 4, service: 5, packing: 4 }, comment: '味道不错，大小比预期稍有差异。',
    images: [], tags: [], helpful: 2, sample: true,
  },
]
