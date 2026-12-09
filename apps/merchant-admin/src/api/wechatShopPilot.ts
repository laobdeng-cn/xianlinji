import type { LiveStatus } from './live'
import type { ManualAcceptance, ReadinessCheck } from './wechatShopReadiness'

export type PilotAction = 'preview' | 'open' | 'pause'
export type PilotState = 'preview' | 'open' | 'paused'

export interface PilotEvent {
  revision: number
  state: PilotState
  store_id: string | null
  store_name: string
  session_id: string | null
  session_title: string
  day: string
  note: string
  actor: string | null
  at: string
  products: { product_id: string; shop_product_id: string; shop_sku_id: string }[]
}

export interface PilotWorkbench {
  revision: number
  current: PilotEvent | null
  history: PilotEvent[]
  as_of: string
  tester_count: number
  watch: {
    eligible: boolean
    status: LiveStatus
    health: ReadinessCheck[]
    manual: ManualAcceptance[]
    period_id: string | null
    appid: string | null
    metrics: { orders: number; paid_orders: number; gross_cents: number; refund_cents: number }
  } | null
}

export interface PilotDecision {
  action: PilotAction
  revision: number
  note: string
  store_id?: string
  session_id?: string
  day?: string
}
