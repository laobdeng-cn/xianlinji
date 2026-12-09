import { liveTime, type LiveSession } from './live'

export type LiveTopic = 'recommended' | 'seasonal' | 'origin' | 'farm' | 'support'
export const liveHallPreview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'

export const liveTopics = [
  { key: 'recommended', label: '直播推荐', icon: 'live-hall-flame' },
  { key: 'seasonal', label: '当季上新', icon: 'live-hall-sprout' },
  { key: 'origin', label: '产地直供', icon: 'live-hall-origin' },
  { key: 'farm', label: '农场专场', icon: 'live-hall-crown' },
  { key: 'support', label: '助农直播', icon: 'live-hall-farmer' },
] as const

export interface HallRoom extends LiveSession {
  sample?: { photo: string; audience?: string; topics: LiveTopic[]; product?: HallProduct }
}

export interface HallProduct {
  id: string
  name: string
  photo: string
  price: string
  listPrice?: string | null
  shop?: boolean
}

const topicPatterns: Record<Exclude<LiveTopic, 'recommended'>, RegExp> = {
  seasonal: /当季|时令|上新|鲜果|蔬菜|采摘|新米/,
  origin: /产地|直供|农场|果园|采摘/,
  farm: /农场|果园|农家|种植|养殖|散养/,
  support: /助农|帮扶|乡村振兴/,
}

export function matchesLiveTopic(room: HallRoom, topic: LiveTopic) {
  if (topic === 'recommended') return true
  if (room.sample) return room.sample.topics.includes(topic)
  return topicPatterns[topic].test([room.title, room.description, room.store_name].join(' '))
}

export function upcomingTime(date: string | null) {
  const time = liveTime(date)
  return time ? Number(time.slice(5, 7)) + '月' + Number(time.slice(8, 10)) + '日 ' + time.slice(11) + ' 开播' : '开播时间待定'
}

export function sampleLiveRooms(now = Date.now()): HallRoom[] {
  const day = 86400000
  const chinaTomorrow = Math.floor((now + 8 * 3600000) / day) * day + day - 8 * 3600000
  const root = '/static/storefront/'
  type RoomData = Pick<LiveSession, 'id' | 'store_name' | 'title' | 'description' | 'status'> & {
    sample: NonNullable<HallRoom['sample']>; scheduled_at?: string
  }
  const samples: RoomData[] = [
    { id: 'sample-strawberry', store_name: '富顺青禾农场', title: '富顺草莓现摘现发', description: '走进草莓园，看当日鲜果采摘。',
      status: 'live', sample: {
        photo: root + 'home/strawberry-live.jpg', audience: '1.8万人观看', topics: ['seasonal', 'origin', 'farm'],
        product: { id: 'sample-berries', name: '富顺生态草莓 500g', photo: root + 'sample-strawberry.jpg', price: '39.90', listPrice: '49.90' },
      } },
    { id: 'sample-oranges', store_name: '城郊绿源家庭农场', title: '富顺脐橙采摘季', description: '果园直采，跟着主播认识当季鲜橙。',
      status: 'live', sample: { photo: root + 'home/orchard-live.jpg', audience: '6129人观看', topics: ['seasonal', 'origin', 'farm'] } },
    { id: 'sample-vegetables', store_name: '富顺生态农场', title: '农家时令蔬菜专场', description: '走进本地菜园，看看当天采收的蔬菜。',
      status: 'live', sample: { photo: root + 'live/vegetable-host.jpg', audience: '4230人观看', topics: ['seasonal', 'origin', 'farm', 'support'] } },
    { id: 'sample-chickens', store_name: '富顺山地农场', title: '农家散养土鸡专场', description: '山地散养 · 跟主播逛农场',
      status: 'scheduled', scheduled_at: new Date(chinaTomorrow + 19.5 * 3600000).toISOString(),
      sample: { photo: root + 'live/farm-chickens.jpg', topics: ['origin', 'farm', 'support'] } },
    { id: 'sample-rice', store_name: '稻香农庄', title: '富顺优质大米新米上市', description: '当季新米 · 稻田见闻',
      status: 'scheduled', scheduled_at: new Date(chinaTomorrow + day + 20 * 3600000).toISOString(),
      sample: { photo: root + 'live/new-rice.jpg', topics: ['seasonal', 'origin', 'farm'] } },
  ]
  return samples.map(row => ({
    ...row, store_id: row.id, scheduled_at: row.scheduled_at ?? null, started_at: null,
    ended_at: null, featured_product_id: row.sample.product?.id ?? null,
  }))
}
