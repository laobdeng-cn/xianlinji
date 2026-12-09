import { request } from './qualification'

export interface BatchContent { code: string; origin: string; growing: string; harvested_on: string | null }
export interface TraceBatch extends BatchContent { id: string }
export type BatchStatus = 'draft' | 'pending' | 'published' | 'rejected' | 'withdrawn'
export interface BatchRecord extends TraceBatch { product_id: string; product_name: string; status: BatchStatus; review_note: string | null }
export type ShipmentBatches = Record<string, Record<string, number>>
const productPath = (id: string) => '/products/' + encodeURIComponent(id) + '/batches'
const platformPath = '/product-batches'
export const productTraceApi = {
  mine: (id: string) => request<{ product_name: string; items: BatchRecord[] }>(productPath(id), 'merchant'),
  save: (id: string, batch: BatchContent, batchId = '') => request<BatchRecord>(productPath(id) + (batchId ? '/' + batchId : ''), 'merchant', {
    method: batchId ? 'PUT' : 'POST', body: JSON.stringify(batch),
  }),
  transition: (id: string, batchId: string, action: 'submit' | 'withdraw') => request<BatchRecord>(productPath(id) + '/' + batchId + '/status', 'merchant', {
    method: 'POST', body: JSON.stringify({ action }),
  }),
  queue: (status: Exclude<BatchStatus, 'draft'>, offset: number) => request<{ items: BatchRecord[]; total: number }>(platformPath + '?status=' + status + '&offset=' + offset, 'platform'),
  review: (id: string, decision: Exclude<BatchStatus, 'draft' | 'pending'>, note: string) => request<BatchRecord>(platformPath + '/' + id + '/review', 'platform', {
    method: 'POST', body: JSON.stringify({ decision, note }),
  }),
}
