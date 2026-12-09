import type { LiveStatus } from './live'

export type ReadinessStatus = 'passed' | 'blocked' | 'manual'
export type ReadinessAction = 'store' | 'connection' | 'live' | 'orders' | 'refunds' | 'period' | 'alerts'

export interface TrialStore { id: string; name: string }
export interface ReadinessCheck {
  id: string
  title: string
  status: ReadinessStatus
  detail: string
  action: ReadinessAction
  checkpoint?: string | null
}
export interface ManualAcceptance {
  id: string
  title: string
  instructions: string
  status: ReadinessStatus
  scope: string | null
  result: { id: string; note: string; actor: string | null; at: string } | null
}
export interface ReadinessResult {
  store: TrialStore & { appid: string | null }
  scenes: { id: string; title: string; status: LiveStatus }[]
  session_id: string | null
  period_id: string | null
  day: string
  latest_day: string
  as_of: string
  automatic: ReadinessCheck[]
  manual: ManualAcceptance[]
  summary: Record<ReadinessStatus, number>
  status: ReadinessStatus
}

export interface AcceptanceRecord {
  kind: string
  status: ReadinessStatus
  scope: string
  expected_id: string | null
  note: string
}
