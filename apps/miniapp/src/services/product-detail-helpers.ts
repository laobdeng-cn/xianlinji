function lineKey(productId: string, specId?: string | null): string {
  return specId ? `${productId}:${specId}` : productId
}

export interface CartQuantityLineLike {
  productId: string
  specId?: string | null
  quantity: number
}

/**
 * Returns the quantity already in cart for the exact (productId, specId) combination.
 * Fixes cross-spec false stock blocking where one SKU in cart blocked adding another SKU.
 */
export function cartQuantityForLine(
  items: readonly CartQuantityLineLike[],
  productId: string,
  specId?: string | null,
): number {
  const targetKey = lineKey(productId, specId)
  return items.reduce((sum, item) => (
    lineKey(item.productId, item.specId) === targetKey ? sum + item.quantity : sum
  ), 0)
}

/**
 * Finds the exact cart row matching (productId, specId) so entering from cart
 * for one SKU never inherits another SKU's quantity or stock status.
 */
export function findCartLineForEntry<T extends { productId: string; specId?: string | null }>(
  items: readonly T[],
  productId: string,
  specId?: string | null,
): T | undefined {
  const targetKey = lineKey(productId, specId)
  return items.find(row => lineKey(row.productId, row.specId) === targetKey)
}

/**
 * Evaluates detail-page add-to-cart result so partial or zero additions
 * never falsely toast full success.
 */
export function evaluateDetailAddResult(params: {
  requested: number
  added: number
  maxQuantity: number
  unitLabel: string
  specLabel?: string | null
}): { status: 'full' | 'partial' | 'none'; toastTitle: string; note: string } {
  const specHint = params.specLabel ? `该规格（${params.specLabel}）` : '该商品'
  if (params.added <= 0) {
    if (params.maxQuantity <= 0) {
      return {
        status: 'none',
        toastTitle: '库存不足或已售罄',
        note: `${specHint}当前暂无可买库存，请切换规格或稍后再看。`,
      }
    }
    return {
      status: 'none',
      toastTitle: '库存不足，请调整数量',
      note: `菜篮子中${specHint}已达可买上限（最多 ${params.maxQuantity} ${params.unitLabel}）。`,
    }
  }
  if (params.added < params.requested) {
    return {
      status: 'partial',
      toastTitle: `已按余量加入 ${params.added} ${params.unitLabel}`,
      note: `库存有限，仅新增 ${params.added} ${params.unitLabel}，菜篮子中${specHint}已达上限 ${params.maxQuantity} ${params.unitLabel}。`,
    }
  }
  return {
    status: 'full',
    toastTitle: '已加入菜篮子',
    note: '',
  }
}

export interface SheetSpecLike {
  id: string
  is_active?: boolean
  stock_quantity: number
}

/**
 * Resolves live-room SKU sheet selection without silently switching to a sibling spec
 * when the previously selected spec becomes inactive/removed or sold out.
 */
export function resolveSheetSpecSelection<T extends SheetSpecLike>(
  specs: readonly T[],
  selectedId?: string | null,
): { selected: T | null; invalidReason: 'unavailable' | 'soldout' | 'unselected' | null } {
  const active = specs.filter(s => s.is_active !== false)
  if (!selectedId) {
    return { selected: null, invalidReason: 'unselected' }
  }
  const matched = active.find(s => s.id === selectedId)
  if (!matched) {
    return { selected: null, invalidReason: 'unavailable' }
  }
  if (matched.stock_quantity < 1) {
    return { selected: matched, invalidReason: 'soldout' }
  }
  return { selected: matched, invalidReason: null }
}

/**
 * Resolves live-room add-to-cart UI feedback strictly from actual added vs requested quantities.
 */
export function resolveLiveCartAddResult(params: {
  requested: number
  added: number
  specLabel?: string | null
  unitLabel?: string
}): { status: 'full' | 'partial' | 'none'; ok: boolean; closeSheet: boolean; shouldRefresh: boolean; toastTitle: string } {
  const unit = params.unitLabel || '件'
  if (params.added <= 0) {
    return {
      status: 'none',
      ok: false,
      closeSheet: false,
      shouldRefresh: true,
      toastTitle: '库存不足或已售罄，请重新核对',
    }
  }
  if (params.added < params.requested) {
    return {
      status: 'partial',
      ok: false,
      closeSheet: false,
      shouldRefresh: true,
      toastTitle: `库存有限，仅加入 ${params.added} ${unit}`,
    }
  }
  const label = params.specLabel ? `${params.specLabel} × ${params.added}` : ''
  return {
    status: 'full',
    ok: true,
    closeSheet: true,
    shouldRefresh: false,
    toastTitle: label ? `已加入菜篮子：${label}` : '已加入菜篮子',
  }
}

/**
 * Problem-oriented after-sales prompt tailored to produce category without unverified blanket claims.
 */
export function afterSalesQuestionForProduct(name?: string | null): string {
  const text = (name || '').trim()
  if (!text) return '收货有问题？'
  if (/草莓|橙|橘|桔|柑|柚|桃|梨|苹果|李子|杏|葡萄|西瓜|甜瓜|哈密瓜|樱桃|车厘子|枇杷|芒果|荔枝|石榴|猕猴桃|奇异果|杨梅|龙眼|柠檬|鲜果|水果/.test(text)) {
    return '碰伤、坏果怎么办？'
  }
  if (/小白菜|青菜|大白菜|菠菜|生菜|油麦|空心菜|芹菜|韭菜|香菜|茼蒿|甘蓝|包菜|莲白|菜心|豌豆尖|叶菜|绿叶/.test(text)) {
    return '菜叶有损伤怎么办？'
  }
  if (/大米|菜籽油|花生油|食用油|面粉|挂面|粮油|五谷|杂粮|干货|红豆|绿豆|黑豆|黄豆|酱油|食醋|香油|腊肉|香肠/.test(text)) {
    return '破袋或漏油怎么办？'
  }
  return '收货有问题？'
}
