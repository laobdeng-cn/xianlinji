import { reactive } from 'vue'

export type ToastKind = 'success' | 'error' | 'info'

export interface ToastItem {
  id: number
  message: string
  kind: ToastKind
}

let nextId = 1

export const toastState = reactive<{ items: ToastItem[] }>({
  items: [],
})

export function dismissToast(id: number) {
  const index = toastState.items.findIndex(item => item.id === id)
  if (index >= 0) toastState.items.splice(index, 1)
}

export function pushToast(message: string, kind: ToastKind = 'success', durationMs = 3200) {
  const text = message.trim()
  if (!text) return
  const id = nextId++
  toastState.items.push({ id, message: text, kind })
  if (toastState.items.length > 4) toastState.items.shift()
  if (durationMs > 0 && typeof window !== 'undefined') {
    window.setTimeout(() => dismissToast(id), durationMs)
  }
}
