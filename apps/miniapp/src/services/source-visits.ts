const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
type Visit = { token: string; expires: number; visitedAt: number }
type VisitProof = { token: string | null; expires_at: string | null }

export function makeVisitTracker(storageKey: string, register: (productId: string, sourceId: string) => Promise<VisitProof>) {
  const inFlight = new Map<string, Promise<void>>()
  let lastClick = 0

  function currentVisits(): Record<string, Visit> {
    try {
      const stored = uni.getStorageSync(storageKey)
      if (!stored || typeof stored !== 'object') return {}
      return Object.fromEntries(Object.entries(stored as Record<string, Visit>).filter(([id, visit]) =>
        UUID_PATTERN.test(id) && typeof visit?.token === 'string' && visit.expires > Date.now()))
    } catch {
      return {}
    }
  }

  function capture(productId: string, sourceId: string) {
    if (!UUID_PATTERN.test(productId) || !UUID_PATTERN.test(sourceId)) return
    const visitedAt = lastClick = Math.max(Date.now(), lastClick + 1)
    const previous = inFlight.get(productId)
    const request = register(productId, sourceId).then(({ token, expires_at }) => {
      if (!token || !expires_at) return
      const visits = currentVisits()
      if ((visits[productId]?.visitedAt ?? 0) > visitedAt) return
      visits[productId] = { token, expires: Date.parse(expires_at), visitedAt }
      // Keep the most recent valid visits on devices with a large browsing history.
      uni.setStorageSync(storageKey, Object.fromEntries(
        Object.entries(visits).sort((left, right) => right[1].visitedAt - left[1].visitedAt).slice(0, 100),
      ))
    }).catch(() => {
      // Browsing and checkout remain available if attribution cannot be recorded.
    })
    const pending = Promise.all([previous, request]).then(() => {
      if (inFlight.get(productId) === pending) inFlight.delete(productId)
    })
    inFlight.set(productId, pending)
  }

  async function tokens(productIds: string[]): Promise<Record<string, string>> {
    await Promise.all(productIds.map(id => inFlight.get(id)))
    const visits = currentVisits()
    return Object.fromEntries(productIds.filter(id => visits[id]).map(id => [id, visits[id].token]))
  }
  return { capture, tokens }
}
