import { ref } from 'vue'
import type { Product, Store } from './api'
import { request, token } from './consumer'

export type LibraryKind = 'favorite' | 'store_follow' | 'live_follow' | 'history'
export interface LibraryItem {
  id: string
  label: string
  saved_at: string
  product: Product | null
  store: Store | null
  live_id: string | null
  live_status: string | null
}

const path = (kind: LibraryKind, id?: string) => '/api/v1/consumer/library/' + kind + (id ? '/' + encodeURIComponent(id) : '')
export function fetchLibrary(kind: LibraryKind, cursor?: string, categoryId?: string) {
  const params = [kind === 'history' ? 'limit=48' : 'limit=20']
  if (cursor) params.push('cursor=' + encodeURIComponent(cursor))
  if (categoryId) params.push('category_id=' + encodeURIComponent(categoryId))
  return request<{ items: LibraryItem[]; total: number; next_cursor: string | null }>('GET', path(kind) + '?' + params.join('&'))
}

export function saveLibraryItem(kind: LibraryKind, id: string, saved = true) {
  return request<void>(saved ? 'PUT' : 'DELETE', path(kind, id))
}

export function clearRemoteHistory() { return request<void>('DELETE', path('history')) }
export function libraryLogin() { uni.navigateTo({ url: '/pages/auth/login' }) }
export function libraryError(reason: unknown) {
  return reason instanceof Error ? reason.message : '操作失败，请重试'
}

export function useLibraryToggle(kind: LibraryKind, target: () => string | undefined) {
  const saved = ref(false)
  const changing = ref(false)
  let generation = 0
  async function refresh() {
    const current = ++generation
    const access = token()
    const id = target()
    saved.value = false
    if (!access || !id) { changing.value = false; return }
    changing.value = true
    try {
      const result = await request<{ saved: boolean }>('GET', path(kind, id))
      if (current === generation && access === token()) saved.value = result.saved
    } catch {
      // The primary page and its public content can load offline.
    } finally {
      if (current === generation) changing.value = false
    }
  }
  async function toggle() {
    const access = token()
    if (!access) return libraryLogin()
    const id = target()
    if (!id || changing.value) return
    const next = !saved.value
    changing.value = true
    try {
      await saveLibraryItem(kind, id, next)
      if (access === token() && id === target()) saved.value = next
    } catch (reason) {
      uni.showToast({ title: libraryError(reason), icon: 'none' })
    } finally {
      changing.value = false
    }
  }
  return { saved, changing, refresh, toggle }
}

export function useLibraryList(kind: () => LibraryKind, category: () => string | undefined = () => undefined) {
  const records = ref<LibraryItem[]>([])
  const total = ref(0)
  const more = ref<string>()
  const busy = ref(false)
  const error = ref('')
  let generation = 0
  async function load(append = false) {
    if (append && (busy.value || !more.value)) return
    const current = ++generation
    if (!append) { records.value = []; total.value = 0; more.value = undefined }
    error.value = ''
    busy.value = false
    const access = token()
    if (!access) return
    busy.value = true
    try {
      const result = await fetchLibrary(kind(), more.value, category())
      if (current !== generation || access !== token()) return
      records.value = append ? [...records.value, ...result.items] : result.items
      total.value = result.total
      more.value = result.next_cursor || undefined
    } catch (reason) {
      if (current === generation && access === token()) error.value = libraryError(reason)
    } finally {
      if (current === generation) busy.value = false
    }
  }
  return { records, total, more, busy, error, load }
}
