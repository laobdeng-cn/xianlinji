import { ApiError } from './merchant'
import { clearPlatformToken, platformSession } from './qualification'

export type ReportKind = 'daily' | 'stores' | 'products' | 'inventory'
export type DiagnosticCode = 'refund_review' | 'late_fulfillment' | 'out_of_stock'
  | 'low_stock' | 'low_conversion' | 'zero_sales'

export interface OperationsDiagnostics {
  items: {
    code: DiagnosticCode
    priority: 'high' | 'attention'
    count: number
    examples: {
      id: string
      name: string
      store_id: string
      store_name: string
      store_status: string
      value: number
    }[]
  }[]
  example_limit: number
  mature_order_hours: number
  fulfillment_grace_hours: number
  conversion: {
    created: number
    paid: number
    minimum_orders: number
    threshold_percent: number
    rate_percent: string | null
  }
  zero_sales: { elapsed_days: number; minimum_days: number }
}

export interface DetailFilters {
  start: string; end: string; low_stock_threshold: number; store_id?: string
}
export interface StoreChoice {id: string; name: string; status: string}
export interface DailyEntry {
  date:string; paid_orders:number; gmv:string; refund_count:number; refunds:string
}
export interface StoreResult {
  id:string; name:string; status:string
  created_suborders:number; cohort_paid_suborders:number
  cohort_conversion_percent:string|null; paid_suborders:number
  verified_gmv:string; verified_refunds:string; refund_success_count:number
  net_flow:string
}
export interface ProductResult {
  id:string; store_name:string; name:string; sku:string; status:string
  is_sellable:boolean; stock:number; paid_units:number
  verified_gmv:string; avg_daily_paid_units:string
  estimated_stock_cover_days:string|null
  risk:'not_sellable'|'out_of_stock'|'low_stock'|'no_paid_sales'|'normal'
}
export interface InsightsResponse {
  scope:{id:string|null;name:string;type:'platform'|'store'}
  window:{start:string;end:string;timezone:string;generated_at:string}
  conversion:{created_cohort:number;cohort_paid_as_of_now:number;rate_percent:string|null
    denominator:string;note:string}
  cash_flow:{paid_orders:number;verified_gmv:string;verified_refunds:string
    net_verified_flow:string;successful_refund_count:number;average_paid_order_value:string}
  daily:DailyEntry[]
  stores:{items:StoreResult[];limit:number}
  products:{items:ProductResult[];limit:number}
  inventory:{items:ProductResult[];limit:number;sellable_count:number;threshold:number;note:string}
  diagnostics?: OperationsDiagnostics
}
const params = (filter: DetailFilters) => new URLSearchParams({
  start: filter.start, end: filter.end,
  low_stock_threshold: String(filter.low_stock_threshold),
  ...(filter.store_id ? {store_id:filter.store_id} : {}),
})
async function get(path:string):Promise<Response>{
  const token=platformSession.token
  if(!token)throw new ApiError(401,'请先登录平台审核员账户')
  let res:Response
  try{
    res=await fetch('/api/v1/platform/analytics/'+path,{
      headers:{Authorization:'Bearer '+token,Accept:'application/json'},
      cache:'no-store',
    })
  }catch{throw new ApiError(0,'网络连接异常，请检查网络或稍后重试')}
  if(!res.ok){
    const detail=await res.json().catch(()=>({})) as {detail?:unknown}
    if(res.status===401){clearPlatformToken();window.dispatchEvent(new Event('platform-auth-expired'))}
    throw new ApiError(res.status,typeof detail.detail==='string'?detail.detail:'经营报表请求失败')
  }
  return res
}
export const analyticsDetailApi={
  stores:async(q='')=>(await (await get('stores?'+new URLSearchParams({q,limit:'100'}))).json()) as {items:StoreChoice[];limit:number},
  insights:async(filter:DetailFilters)=>(await (await get('insights?'+params(filter))).json()) as InsightsResponse,
  download:async(kind:ReportKind, filter:DetailFilters)=>{
    const response=await get('export/'+kind+'.csv?'+params(filter))
    const url=URL.createObjectURL(await response.blob())
    try{
      const link=document.createElement('a')
      link.href=url
      link.download=`zironggonggeng-${kind}-${filter.store_id||'all'}-${filter.start}-${filter.end}.csv`
      link.click()
    }finally{
      window.setTimeout(()=>URL.revokeObjectURL(url),4000)
    }
  },
}
