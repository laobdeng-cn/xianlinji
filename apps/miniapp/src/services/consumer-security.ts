import { replaceAuthToken, request, token } from './consumer'

export type SessionProvider = 'wechat' | 'phone' | 'dev' | 'preview'
export interface ConsumerSessionItem {
  token_id: string
  provider: SessionProvider
  device_label: string
  ip_hint: string | null
  created_at: string
  expires_at: string
  revoked_at: string | null
  is_current: boolean
  is_active: boolean
}

export interface ConsumerSecurityEventItem {
  id: string
  event_type: string
  detail: string
  ip_hint: string | null
  created_at: string
}

export type FeedbackCategory = 'order' | 'delivery' | 'after_sale' | 'invoice' | 'account' | 'suggestion' | 'other'
export type FeedbackStatus = 'open' | 'replied' | 'closed'

export interface ConsumerFeedbackItem {
  id: string
  user_id: string
  category: FeedbackCategory
  content: string
  contact: string | null
  order_id: string | null
  status: FeedbackStatus
  platform_reply: string | null
  replied_at: string | null
  created_at: string
}

export const providerLabels: Record<SessionProvider, string> = {
  wechat: '微信登录',
  phone: '手机号登录',
  preview: '预览体验',
  dev: '开发测试',
}

export const securityEventLabels: Record<string, string> = {
  login_wechat: '微信登录',
  login_phone: '手机号登录',
  login_preview: '体验登录',
  login_dev: '测试登录',
  logout: '退出登录',
  session_revoked: '下线设备',
  revoke_other_sessions: '下线其他设备',
  phone_bound: '绑定手机号',
  phone_changed: '更换手机号',
}

export const feedbackCategoryOptions: { id: FeedbackCategory; label: string }[] = [
  { id: 'order', label: '订单问题' },
  { id: 'delivery', label: '配送物流' },
  { id: 'after_sale', label: '售后退款' },
  { id: 'invoice', label: '发票相关' },
  { id: 'account', label: '账号安全' },
  { id: 'suggestion', label: '产品建议' },
  { id: 'other', label: '其他问题' },
]

export const feedbackStatusLabels: Record<FeedbackStatus, string> = {
  open: '处理中',
  replied: '已回复',
  closed: '已完结',
}

export function formatBeijingTime(value: string): string {
  const ts = Date.parse(value)
  if (!Number.isFinite(ts)) return value
  return new Date(ts + 8 * 60 * 60 * 1000).toISOString().slice(0, 16).replace('T', ' ')
}

export function fetchConsumerSessions(limit = 20) {
  return request<{ items: ConsumerSessionItem[]; current_token_id: string }>(
    'GET',
    '/api/v1/consumer/security/sessions?limit=' + encodeURIComponent(String(limit)),
  )
}

export function revokeConsumerSession(tokenId: string) {
  return request<void>('DELETE', '/api/v1/consumer/security/sessions/' + encodeURIComponent(tokenId))
}

export async function revokeOtherConsumerSessions() {
  const access = token()
  const result = await request<{ access_token: string; expires_in: number; revoked_count: number }>(
    'POST',
    '/api/v1/consumer/security/sessions/revoke-others',
  )
  if (token() === access && result.access_token) {
    replaceAuthToken(result.access_token)
  }
  return result
}

export function fetchSecurityEvents(limit = 20, offset = 0) {
  return request<{ items: ConsumerSecurityEventItem[]; has_more: boolean }>(
    'GET',
    '/api/v1/consumer/security/events?limit=' + encodeURIComponent(String(limit)) + '&offset=' + encodeURIComponent(String(offset)),
  )
}

export function fetchConsumerFeedback(limit = 20, offset = 0) {
  return request<{ items: ConsumerFeedbackItem[]; has_more: boolean }>(
    'GET',
    '/api/v1/consumer/feedback?limit=' + encodeURIComponent(String(limit)) + '&offset=' + encodeURIComponent(String(offset)),
  )
}

export function submitConsumerFeedback(payload: {
  category: FeedbackCategory
  content: string
  contact?: string
  order_id?: string
}) {
  return request<ConsumerFeedbackItem>('POST', '/api/v1/consumer/feedback', payload)
}
