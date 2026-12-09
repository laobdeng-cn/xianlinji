import { prepareWechatPayment, type ConsumerOrder } from './consumer'

export function paymentPageUrl(orderId: string) { return '/pages/payment/index?id=' + encodeURIComponent(orderId) }
export const paymentPreviewUrl = '/pages/payment/index?preview=1'
export type PaymentResult = 'pending' | 'unconfirmed' | 'success' | 'failure' | 'expired' | 'cancelled'
export type PaymentAttempt = 'unconfirmed' | 'failed' | null

export function paymentResult(order?: Pick<ConsumerOrder, 'status' | 'payment_pending_confirmation'>, attempt: PaymentAttempt = null): PaymentResult {
  const status = order?.status
  if (status === 'paid') return 'success'
  if (status === 'cancelled' || status === 'expired') return status
  if (order?.payment_pending_confirmation || attempt === 'unconfirmed') return 'unconfirmed'
  return attempt === 'failed' ? 'failure' : 'pending'
}

export function paymentSeconds(expiresAt: string, now: number) {
  const time = Date.parse(expiresAt)
  return Number.isFinite(time) ? Math.max(0, Math.ceil((time - now) / 1000)) : null
}
export function paymentCountdown(seconds: number) {
  return [Math.floor(seconds / 60), seconds % 60].map(value => String(value).padStart(2,'0')).join(':')
}

export async function requestOrderPayment(orderId: string): Promise<'completed' | 'cancelled' | 'unconfirmed'> {
  // #ifdef MP-WEIXIN
  const params = await prepareWechatPayment(orderId)
  return new Promise(resolve => uni.requestPayment({
    provider:'wxpay', timeStamp:params.timeStamp, nonceStr:params.nonceStr, package:params.package,
    signType:params.signType, paySign:params.paySign,
    success: () => resolve('completed'),
    fail: failure => resolve(/\bcancel\b/i.test(failure.errMsg || '') ? 'cancelled' : 'unconfirmed'),
  }))
  // #endif
  // #ifndef MP-WEIXIN
  throw new Error('请在微信小程序内完成支付')
  // #endif
}
