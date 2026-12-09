import { registerPromotionVisit } from './consumer'
import { makeVisitTracker } from './source-visits'

export const { capture: capturePromotion, tokens: promotionTokens } =
  makeVisitTracker('xianlinji:promotion-visits:v1', registerPromotionVisit)
