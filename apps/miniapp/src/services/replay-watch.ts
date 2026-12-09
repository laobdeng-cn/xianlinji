import { ConsumerApiError, newRequestId, request, token } from './consumer'
import { fetchReplays, replayIdPattern, type ReplayEntry, type ReplayTopic, type ReplayWatch } from './live-replay'

const historyPath = '/api/v1/consumer/replays/history'
const guestKey = 'xianlinji:replay-watch:v1'
const guestLimit = 48

export type ReplayAvailability = 'playable' | 'updated' | 'withdrawn' | 'expired' | 'unavailable'
export interface WatchedReplay {
  id: string
  title: string
  store_name: string
  topic: ReplayTopic | null
  availability: ReplayAvailability
  watch: ReplayWatch | null
  replay: ReplayEntry | null
}
interface WatchPage { items: WatchedReplay[]; next_cursor: string | null }
type WatchFilters = { cursor?: string; topic: ReplayTopic | ''; q: string }

export function fetchAccountWatchHistory({ cursor, topic, q }: WatchFilters) {
  const parts = ['limit=12']
  if (cursor) parts.push('cursor=' + encodeURIComponent(cursor))
  if (topic) parts.push('topic=' + encodeURIComponent(topic))
  if (q) parts.push('q=' + encodeURIComponent(q))
  return request<WatchPage>('GET', historyPath + '?' + parts.join('&'))
}

type LocalWatch = ReplayWatch & Partial<Pick<ReplayEntry, 'recording_id' | 'title' | 'store_name' | 'topic'>>

export function readGuestWatches(): Record<string, LocalWatch> {
  const watches: Record<string, LocalWatch> = {}
  try {
    const saved: unknown = uni.getStorageSync(guestKey)
    if (!saved || typeof saved !== 'object') return watches
    for (const [id, item] of Object.entries(saved as Record<string, LocalWatch>).slice(-guestLimit)) {
      if (replayIdPattern.test(id) && item && Number.isFinite(item.seconds) && item.seconds >= 0) {
        watches[id] = { ...item, finished: item.finished === true }
      }
    }
  } catch { /* Storage may be unavailable on this device. */ }
  return watches
}

export function guestProgress(row: ReplayEntry, item: LocalWatch | undefined) {
  return item && (!item.recording_id || item.recording_id === row.recording_id) ? item : undefined
}

export function saveGuestWatch(row: ReplayEntry, watch: ReplayWatch) {
  const saved = readGuestWatches()
  delete saved[row.id]
  saved[row.id] = { ...watch, recording_id: row.recording_id, title: row.title, store_name: row.store_name, topic: row.topic }
  try {
    uni.setStorageSync(guestKey, Object.fromEntries(Object.entries(saved).slice(-guestLimit)))
  } catch { /* Playback remains available when storage is full. */ }
}

export async function fetchGuestWatchHistory({ topic, q }: WatchFilters): Promise<WatchPage> {
  const saved = readGuestWatches()
  const ids = Object.keys(saved).reverse()
  const feed = await fetchReplays({ ids, limit: guestLimit })
  const available = new Map(feed.items.map(item => [item.id, item]))
  const items: WatchedReplay[] = ids.map(id => {
    const local = saved[id]!
    const replay = available.get(id) ?? null
    return {
      id, replay, title: replay?.title ?? local.title ?? '直播回放', store_name: replay?.store_name ?? local.store_name ?? '',
      topic: replay?.topic ?? local.topic ?? null,
      watch: replay ? guestProgress(replay, local) ?? null : null,
      availability: replay ? (guestProgress(replay, local) ? 'playable' : 'updated') : 'unavailable',
    }
  })
  const keyword = q.toLowerCase()
  return { items: items.filter(item => (!topic || item.topic === topic)
    && (!keyword || [item.title, item.store_name, item.topic].some(value => value?.toLowerCase().includes(keyword)))),
    next_cursor: null }
}

interface WatchState { revision: number; recording_id: string; watch: ReplayWatch | null }
interface WatchMutation extends ReplayWatch { operation_id: string; expected_revision: number; recording_id: string }
type WatchFeedback = 'failed' | 'conflict' | ''

function sameWatch(a: ReplayWatch | null | undefined, b: ReplayWatch) {
  return a?.seconds === b.seconds && a.finished === b.finished
}

export function createAccountWatch(row: ReplayEntry, access: string, feedback: (value: WatchFeedback) => void) {
  const path = '/api/v1/consumer/replays/' + encodeURIComponent(row.id) + '/watch'
  const sameSession = () => token() === access
  let state: WatchState | undefined
  let queued: ReplayWatch | undefined
  let retry: WatchMutation | undefined
  let writing: Promise<void> | undefined
  let conflicted = false
  let synchronized = false

  async function writeQueued() {
    while (state && (retry || queued) && sameSession() && !conflicted) {
      if (!retry && queued && sameWatch(state.watch, queued)) {
        queued = undefined
        return
      }
      const sample = retry ?? { ...queued!, operation_id: newRequestId(), expected_revision: state.revision, recording_id: row.recording_id }
      if (!retry) queued = undefined
      try {
        const result = await request<WatchState & { applied: boolean }>('PUT', path, sample)
        if (!sameSession()) return
        retry = undefined
        if (!result.applied || result.recording_id !== row.recording_id) {
          conflicted = true
          queued = undefined
          feedback('conflict')
          return
        }
        state = result
        feedback('')
      } catch (reason) {
        if (!sameSession()) return
        if (reason instanceof ConsumerApiError && reason.status === 404) {
          queued = retry = undefined
          return
        }
        retry = sample
        feedback('failed')
        return
      }
    }
  }

  function flush() {
    return writing ??= writeQueued().finally(() => { writing = undefined })
  }

  return {
    access, recording: row.recording_id,
    async restore() {
      synchronized = false
      await writing
      if (retry && sameSession()) await flush()
      if (!sameSession()) return null
      if (retry) throw new Error('账号进度待同步')
      const result = await request<WatchState>('GET', path)
      if (!sameSession()) return null
      state = result.recording_id === row.recording_id ? result : undefined
      conflicted = !state
      synchronized = !!state
      feedback(state ? '' : 'conflict')
      return state?.watch ?? null
    },
    save(sample: ReplayWatch) {
      if (!sameSession() || !state || !synchronized || conflicted) return
      if (!sameWatch(queued, sample) && (writing || retry || !sameWatch(state.watch, sample))) queued = sample
      if (queued || retry) void flush()
    },
  }
}
