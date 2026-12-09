import { ConsumerApiError, newRequestId, request, token } from './consumer'
import { replayIdPattern, type ReplayEntry } from './live-replay'

const visitorKey = 'xianlinji:replay-visitor:v1'
let fallbackVisitor = ''

function guestIdentifier() {
  try {
    const stored = uni.getStorageSync(visitorKey)
    if (typeof stored === 'string' && replayIdPattern.test(stored)) return stored
    fallbackVisitor ||= newRequestId()
    uni.setStorageSync(visitorKey, fallbackVisitor)
  } catch {
    fallbackVisitor ||= newRequestId()
  }
  return fallbackVisitor
}

export function createReplayViewing(row: ReplayEntry, access: string) {
  const play_id = newRequestId()
  const guest_id = access ? undefined : guestIdentifier()
  const url = '/api/v1/live/replays/' + encodeURIComponent(row.id) + '/viewing'
  const headers = access ? { Authorization: 'Bearer ' + access } : undefined
  const durationMs = row.duration_seconds * 1000
  let anchor: { position: number; at: number } | undefined
  let playedMs = 0
  let ended = false
  let proof = ''
  let uploadedMs = 0
  let uploadedEnd = false
  let inFlight = false
  let queued = false
  let retryAfter = 0
  let consecutiveFailures = 0
  let rejected = false

  async function flush() {
    if (!proof || rejected || token() !== access || inFlight || Date.now() < retryAfter) return
    // Whole snapshots let the server collapse duplicates and arrival out of order.
    while (queued && token() === access) {
      queued = false
      const played = Math.floor(Math.min(durationMs, playedMs))
      const finished = ended
      if (played < 250 || (played <= uploadedMs && finished === uploadedEnd)) continue
      inFlight = true
      try {
        await request<void>('POST', url, { play_id, guest_id, grant: proof, played_ms: played, ended: finished }, false, 5000, headers)
        uploadedMs = played
        uploadedEnd = finished
        retryAfter = 0
        consecutiveFailures = 0
      } catch (reason) {
        const status = reason instanceof ConsumerApiError ? reason.status : 0
        if (status >= 400 && status < 500 && status !== 403 && status !== 429) {
          rejected = true
          queued = false
          break
        }
        queued = true
        retryAfter = Date.now() + 3000
        if (status !== 403 && consecutiveFailures++ < 2) setTimeout(() => { void flush() }, 3100)
        break
      } finally {
        inFlight = false
      }
    }
  }

  function sample() {
    queued = true
    void flush()
  }
  function track(position: number, rate: number) {
    const at = Date.now()
    if (!anchor) {
      anchor = { position, at }
      return
    }
    const movement = position - anchor.position
    const elapsed = Math.max(0, at - anchor.at) / 1000
    if (movement > 0 && movement <= Math.min(3, elapsed * rate + 0.3)) playedMs += movement * 1000
    anchor = { position, at }
    if ((!uploadedMs && playedMs >= 250) || (uploadedMs < 10000 && playedMs >= 10000) || queued) sample()
  }

  return {
    access, recording: row.recording_id,
    get ended() { return ended },
    resume(grant: string, position: number) {
      if (grant !== proof) retryAfter = 0
      proof = grant
      anchor = { position, at: Date.now() }
      if (queued) void flush()
    },
    tick: track,
    pause() {
      anchor = undefined
      if (!ended) sample()
    },
    finish(position: number, rate: number) {
      if (ended) return
      if (anchor) track(position, rate)
      ended = true
      anchor = undefined
      sample()
    },
  }
}
