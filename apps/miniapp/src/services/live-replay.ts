import type { Product } from './api'
import { ConsumerApiError, request } from './consumer'

export const replayListUrl = '/pages/replay/index'
export function replayDetailUrl(id: string) { return '/pages/replay/detail?id=' + encodeURIComponent(id) }

const path = '/api/v1/live/replays'
export const replayIdPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export const replayTopics = ['农产直供', '产地溯源', '种养科普', '活动专场'] as const
export type ReplayTopic = typeof replayTopics[number]

export interface ReplayEntry {
  id: string
  recording_id: string
  store_id: string
  store_name: string
  title: string
  description: string
  topic: ReplayTopic
  cover_url: string
  started_at: string | null
  ended_at: string
  duration_seconds: number
  expires_at: string
}
export interface ReplayDetail extends ReplayEntry {
  server_time: string
  products: Product[]
  unavailable_product_count: number
}
interface ReplayPage { items: ReplayEntry[]; total: number; next_cursor: string | null }
export interface PlaybackGrant { playback_url: string; expires_at: string; server_time: string; grant: string; recording_id: string }

export function fetchReplays({ limit = 12, cursor, topic = '', q = '', ids }: {
  limit?: number; cursor?: string; topic?: ReplayTopic | ''; q?: string; ids?: string[]
} = {}) {
  if (ids && !ids.length) return Promise.resolve<ReplayPage>({ items: [], total: 0, next_cursor: null })
  const parts = ['limit=' + limit]
  if (cursor) parts.push('cursor=' + encodeURIComponent(cursor))
  if (topic) parts.push('topic=' + encodeURIComponent(topic))
  if (q) parts.push('q=' + encodeURIComponent(q))
  if (ids) parts.push(...ids.map(id => 'ids=' + encodeURIComponent(id)))
  return request<ReplayPage>('GET', path + '?' + parts.join('&'), undefined, false)
}
export function fetchReplay(id: string) {
  if (!replayIdPattern.test(id)) return Promise.reject(new ConsumerApiError(404, '回放不存在或已失效'))
  return request<ReplayDetail>('GET', path + '/' + encodeURIComponent(id), undefined, false)
}
export function issueReplayPlayback(id: string) {
  return request<PlaybackGrant>('POST', path + '/' + encodeURIComponent(id) + '/playback', undefined, false)
}
export function replayIsUnavailable(reason: unknown) {
  return reason instanceof ConsumerApiError && reason.status === 404
}

export function replayDate(row: ReplayEntry) {
  const stamp = Date.parse(row.started_at || row.ended_at)
  return Number.isFinite(stamp) ? new Date(stamp + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' ') : ''
}

export function replayDuration(seconds: number) {
  const value = Number.isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0
  const hours = Math.floor(value / 3600)
  const minutes = Math.floor(value / 60) % 60
  const rest = value % 60
  return [...(hours ? [hours] : []), minutes, rest].map(item => String(item).padStart(2, '0')).join(':')
}

export interface ReplayWatch { seconds: number; finished: boolean }
