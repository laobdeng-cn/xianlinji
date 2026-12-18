import { request } from './consumer'
import { orderLogisticsUrl } from './order-logistics'
import { detailPreviewId } from './order-list-demo'

export type MessageCategory = 'order' | 'offers' | 'live' | 'system'

export interface InboxMessage {
  id: string
  category: MessageCategory
  icon: string
  title: string
  body: string
  time: number
  url?: string
  action?: string
  product?: { title: string; photo?: string }
}

export const demoInboxEnabled = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
export const marketDay = 24 * 60 * 60 * 1000
const marketOffset = 8 * 60 * 60 * 1000
const inboxPath = '/api/v1/consumer/inbox'
export type MessagePreferences = Record<MessageCategory, boolean>
export type UnreadCounts = Record<MessageCategory, number>
export const emptyUnread: UnreadCounts = { order:0, offers:0, live:0, system:0 }
const messageIcons = { order:'mine-orders', offers:'inbox-ticket', live:'inbox-video', system:'inbox-megaphone' }

interface MessageRow {
  id: string; category: MessageCategory; title: string; body: string
  target: string | null; created_at: string; read_at: string | null
}
export function fetchInbox(category: MessageCategory | 'all' = 'all', unread = false, offset = 0, limit = 25) {
  return request<{ items: MessageRow[]; unread: UnreadCounts; has_more: boolean }>('GET', inboxPath
    + '?limit=' + limit + '&offset=' + offset + '&unread=' + unread + (category === 'all' ? '' : '&category=' + category))
}
export function toInboxMessage(row: MessageRow): InboxMessage {
  return { id:row.id, category:row.category, icon:messageIcons[row.category], title:row.title, body:row.body,
    time:Date.parse(row.created_at), url:row.target || undefined }
}
export function markInboxRead(id: string) { return request<void>('PUT', inboxPath + '/messages/' + encodeURIComponent(id) + '/read') }
export function markAllInboxRead(category: MessageCategory | 'all' = 'all') {
  const qs = category === 'all' ? '' : '?category=' + encodeURIComponent(category)
  return request<{ marked: number; unread: UnreadCounts }>('PUT', inboxPath + '/read-all' + qs)
}
export function fetchMessagePreferences() { return request<MessagePreferences>('GET', inboxPath + '/preferences') }
export function updateMessagePreferences(values: MessagePreferences) {
  return request<MessagePreferences>('PUT', inboxPath + '/preferences', values)
}

export type SubscribeScene = 'order_shipped' | 'refund_updated' | 'live_started'
export interface SubscribeAuthItem {
  scene: SubscribeScene
  template_id: string
  remaining_count: number
  updated_at: string
}
export function fetchSubscribeAuth() {
  return request<{ items: SubscribeAuthItem[] }>('GET', inboxPath + '/subscribe-auth')
}
export function saveSubscribeAuth(grants: { scene: SubscribeScene; template_id: string; accepted?: boolean }[]) {
  return request<{ items: SubscribeAuthItem[] }>('POST', inboxPath + '/subscribe-auth', { grants })
}

const subscribeTemplateIds: Record<SubscribeScene, string> = {
  order_shipped: (import.meta.env.VITE_WECHAT_SUBSCRIBE_TPL_ORDER_SHIPPED || '').trim(),
  refund_updated: (import.meta.env.VITE_WECHAT_SUBSCRIBE_TPL_REFUND_UPDATED || '').trim(),
  live_started: (import.meta.env.VITE_WECHAT_SUBSCRIBE_TPL_LIVE_STARTED || '').trim(),
}

export function canRequestWechatSubscribe(scenes: SubscribeScene[]): boolean {
  // #ifdef MP-WEIXIN
  if (typeof uni === 'undefined' || typeof uni.requestSubscribeMessage !== 'function') return false
  return scenes.some(scene => subscribeTemplateIds[scene].length >= 6)
  // #endif
  // #ifndef MP-WEIXIN
  void scenes
  return false
  // #endif
}

/** Prompt WeChat subscribe message authorization on mp-weixin inside a user tap gesture; fail-safe no-op elsewhere. */
export async function requestWechatSubscribe(scenes: SubscribeScene[]): Promise<number> {
  // #ifdef MP-WEIXIN
  const pairs = scenes
    .map(scene => ({ scene, template_id: subscribeTemplateIds[scene] }))
    .filter(item => item.template_id.length >= 6)
  if (!pairs.length || typeof uni === 'undefined' || typeof uni.requestSubscribeMessage !== 'function') return 0
  try {
    const result = await new Promise<Record<string, string>>((resolve) => {
      uni.requestSubscribeMessage({
        tmplIds: pairs.map(item => item.template_id),
        success: res => resolve((res || {}) as unknown as Record<string, string>),
        fail: () => resolve({}),
      })
    })
    const accepted = pairs
      .filter(item => result[item.template_id] === 'accept')
      .map(item => ({ scene: item.scene, template_id: item.template_id, accepted: true }))
    if (!accepted.length) return 0
    await saveSubscribeAuth(accepted)
    return accepted.length
  } catch {
    return 0
  }
  // #endif
  // #ifndef MP-WEIXIN
  void scenes
  return 0
  // #endif
}

export function returnToInbox() {
  const open = () => uni.redirectTo({ url:'/pages/mine/notifications' })
  if (getCurrentPages().slice(-2, -1)[0]?.route === 'pages/mine/notifications') uni.navigateBack({ fail:open })
  else open()
}

export function marketDate(time: number) { return new Date(time + marketOffset).toISOString() }

function storageKey(owner: string) { return 'xianlinji:read-messages:v1:' + owner }

export function readMessageIds(owner: string): Set<string> {
  const ids = new Set(owner === 'demo' ? ['demo:live', 'demo:completed', 'demo:bulletin', 'demo:refund'] : [])
  try {
    const saved: unknown = uni.getStorageSync(storageKey(owner))
    if (Array.isArray(saved)) {
      for (const id of saved) if (typeof id === 'string') ids.add(id)
    }
  } catch {
    // An unavailable local store should never prevent loading the inbox.
  }
  return ids
}

export function markMessageRead(owner: string, id: string): Set<string> {
  const ids = readMessageIds(owner)
  if (ids.has(id)) return ids
  ids.add(id)
  uni.setStorageSync(storageKey(owner), [...ids].slice(-1000))
  return ids
}

export function demoMessages(now = Date.now()): InboxMessage[] {
  const midnight = Date.parse(marketDate(now).slice(0, 10) + 'T00:00:00+08:00')
  const today = (hour: number, minute: number) => midnight + (hour * 60 + minute) * 60000
  return [
    { id: 'demo:shipped', category: 'order', icon: 'truck', title: '订单已发货', time: today(9, 58),
      body: '您的本地草莓订单已发货。点击查看示例订单的物流详情和配送进度。',
      url: orderLogisticsUrl(detailPreviewId, 'demo-berry'), action:'查看物流',
      product: { title: '本地生态草莓 500g ×1', photo: '/static/storefront/sample-strawberry.jpg' } },
    { id: 'demo:offer', category: 'offers', icon: 'inbox-ticket', title: '直播专属优惠券', time: today(9, 30),
      body: '直播间优惠券示例，满99减10。正式优惠以实际活动为准。', action: '查看优惠' },
    { id: 'demo:live', category: 'live', icon: 'inbox-video', title: '直播开始提醒', time: today(8, 0),
      body: '【青禾农场】跟着主播走进果园，了解当季鲜果与采摘过程。点击查看自戎贡耕当前的直播场次。', url: '/pages/live/index' },
    { id: 'demo:completed', category: 'order', icon: 'inbox-check', title: '订单已完成', time: today(18, 24) - marketDay,
      body: '您的土鸡蛋订单已完成，可前往查看订单列表。', url:'/pages/orders/index?preview=1', action:'查看订单',
      product: { title: '农家散养土鸡蛋 30枚 ×1', photo: '/static/storefront/catalog-egg.png' } },
    { id: 'demo:bulletin', category: 'system', icon: 'inbox-megaphone', title: '平台公告', time: today(10, 12) - marketDay,
      body: '关于冬季生鲜配送时效的温馨提示。' },
    { id: 'demo:refund', category: 'order', icon: 'home-headset', title: '售后进度更新', time: today(16, 7) - 2 * marketDay,
      body: '您的退款申请已审核通过。点击查看售后示例，实际退款状态以订单详情为准。', url:'/pages/after-sale/index?preview=1' },
  ]
}
