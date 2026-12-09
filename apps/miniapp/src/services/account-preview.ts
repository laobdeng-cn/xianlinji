const photos = '/static/storefront/'

const strawberry = photos + 'sample-strawberry.jpg'
const orange = photos + 'home/orange-hero.jpg'
const chicken = photos + 'live/farm-chickens.jpg'
const rice = photos + 'live/new-rice.jpg'
const bokchoy = photos + 'sample-bokchoy.jpg'
const bacon = photos + 'mine/account-smoked-pork.jpg'
const countryside = photos + 'mine/account-fields.jpg'
const orchard = photos + 'sample-orchard.jpg'
const strawberryHost = photos + 'home/strawberry-live.jpg'
const orchardHost = photos + 'home/orchard-live.jpg'

export const accountPreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'

export const favoriteCategories = ['全部', '蔬菜水果', '粮油副食', '肉禽蛋品', '特色农产'] as const
export type FavoriteCategory = typeof favoriteCategories[number]
export type FavoriteKind = 'product' | 'live' | 'store' | 'article'

export interface FavoriteExample {
  id: string
  kind: FavoriteKind
  category?: FavoriteCategory
  title: string
  description: string
  image: string
  tag: string
  tone?: 'amber' | 'brown'
  price?: string
  oldPrice?: string
}

export const favoriteExamples: FavoriteExample[] = [
  { id: 'strawberry', kind: 'product', category: '蔬菜水果', title: '富顺生态草莓（奶油香甜 现摘现发）', description: '本地种植 · 自然成熟 · 现摘现发', image: strawberry, tag: '当季鲜果', price: '39.90', oldPrice: '49.90' },
  { id: 'orange', kind: 'product', category: '蔬菜水果', title: '富顺脐橙（果园直发 甜多汁）', description: '树上自然成熟 · 果肉饱满', image: orange, tag: '爆款推荐', tone: 'amber', price: '29.90', oldPrice: '35.90' },
  { id: 'chicken', kind: 'product', category: '肉禽蛋品', title: '农家散养土鸡（走地鸡）', description: '山林散养 · 肉质紧实', image: chicken, tag: '散养土鸡', tone: 'brown', price: '128.00' },
  { id: 'rice', kind: 'product', category: '粮油副食', title: '富顺优质大米（新米现碾）', description: '当季新米 · 颗粒饱满 · 产地直供', image: rice, tag: '新米上市', price: '59.90', oldPrice: '69.90' },
  { id: 'bokchoy', kind: 'product', category: '蔬菜水果', title: '新鲜小青菜（当日采摘）', description: '农家种植 · 鲜脆爽口', image: bokchoy, tag: '当季青菜', price: '5.90', oldPrice: '7.90' },
  { id: 'bacon', kind: 'product', category: '特色农产', title: '富顺土猪腊肉（传统烟熏）', description: '农家土猪 · 传统工艺 · 风味地道', image: bacon, tag: '本地特产', tone: 'brown', price: '89.90', oldPrice: '99.90' },
  { id: 'live-strawberry', kind: 'live', title: '草莓今天开摘', description: '青禾农场 · 产地好物直播', image: strawberryHost, tag: '场次示例' },
  { id: 'live-orange', kind: 'live', title: '走进山谷果园', description: '山谷果园 · 农场探访', image: orchardHost, tag: '场次示例' },
  { id: 'store-farm', kind: 'store', title: '青禾农场', description: '自家种植 · 时令农产', image: countryside, tag: '农场店铺' },
  { id: 'store-orchard', kind: 'store', title: '山谷果园', description: '当季水果 · 果园采摘', image: orchard, tag: '本地果园' },
  { id: 'article-rice', kind: 'article', title: '一碗新米从哪里来', description: '从稻田到粮仓的采收记录', image: rice, tag: '农场故事' },
]

export type FollowKind = 'store' | 'host' | 'person'

export interface FollowExample {
  id: string
  kind: FollowKind
  title: string
  audience: string
  description: string
  cover: string
  images: string[]
  tag?: string
  verified?: boolean
  live?: boolean
}

export const followExamples: FollowExample[] = [
  { id: 'farm', kind: 'store', title: '青禾农场', audience: '1.8万', description: '自家种植 · 生态农产 · 现摘现发', cover: countryside, images: [strawberry, orange, bokchoy], tag: '企业店铺', verified: true, live: true },
  { id: 'smokehouse', kind: 'store', title: '富顺山味馆', audience: '3.2万', description: '富顺特色 · 腊味土货 · 地道风味', cover: bacon, images: [bacon, chicken, rice], tag: '旗舰店', verified: true },
  { id: 'hill', kind: 'store', title: '狮市土鸡养殖场', audience: '6,729', description: '林下散养 · 走地土鸡 · 农家鲜蛋', cover: chicken, images: [chicken, photos + 'catalog-egg.png', countryside], tag: '自营农场', verified: true, live: true },
  { id: 'paddy', kind: 'store', title: '釜江大米直供', audience: '4,582', description: '本地优质稻米 · 新米现碾', cover: rice, images: [rice, countryside, photos + 'sample-corn.jpg'], tag: '产地直发', verified: true },
  { id: 'orchard', kind: 'store', title: '柑坳果园', audience: '1.1万', description: '现摘柑橘 · 清甜多汁 · 产地直发', cover: orchard, images: [orange, orchard, orchardHost], tag: '果园直发', verified: true, live: true },
  { id: 'host-berries', kind: 'host', title: '小禾说农场', audience: '2.6万', description: '田间直播 · 分享时令果蔬', cover: strawberryHost, images: [strawberryHost, strawberry], tag: '农产主播', live: true },
  { id: 'host-orchard', kind: 'host', title: '山谷果园周叔', audience: '8,465', description: '果园走访 · 当季采摘', cover: orchardHost, images: [orchardHost, orange], tag: '农产主播' },
  { id: 'account-grower', kind: 'person', title: '田间拾光', audience: '1,356', description: '记录家乡农场和四季好物', cover: photos + 'mine/profile-avatar.jpg', images: [countryside, bokchoy] },
]
