<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import { money } from '../api/catalog'
import {
  p2LocalApi,
  type GroupDeliveryMode,
  type GroupInquiryStatus,
  type GroupProcurementInquiry,
  type PickupPoint,
  type PickupReservation,
  type PickupReservationStatus,
  type PlatformPickupOrder,
  type PlatformReferralOverview,
  type Product,
  type Store,
} from '../api/p2Local'
import { pushToast } from '../utils/toast'

type TabKey = 'pickup' | 'group' | 'referrals'

const tab = ref<TabKey>('pickup')
const loading = ref(false)
const saving = ref(false)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)

const pickupPoints = ref<PickupPoint[]>([])
const reservations = ref<PickupReservation[]>([])
const pickupOrders = ref<PlatformPickupOrder[]>([])
const inquiries = ref<GroupProcurementInquiry[]>([])
const referralOverview = ref<PlatformReferralOverview>({
  total_active_members: 0,
  total_redemptions: 0,
  member_referred_count: 0,
  total_inviter_points: 0,
  leaderboard: [],
})
const stores = ref<Store[]>([])
const products = ref<Product[]>([])

// Filters
const quickVerifyCode = ref('')
const verifyingCode = ref(false)
const pickupOrderKeyword = ref('')
const pickupOrderStatusFilter = ref<'all' | 'awaiting_fulfillment' | 'completed'>('all')
const resKeyword = ref('')
const resStatusFilter = ref<'all' | PickupReservationStatus | 'manual_review'>('all')
const resTotal = ref(0)
const resManualReviewCount = ref(0)
const resOffset = ref(0)
const RES_PAGE_SIZE = 50
const resLoading = ref(false)
let resQuerySeq = 0
const inqKeyword = ref('')
const inqStatusFilter = ref<'all' | GroupInquiryStatus>('all')

// P2-1: Create / Edit pickup point
const pointForm = ref({
  store_id: '',
  name: '',
  district: '',
  address: '',
  pickup_hours: '每周三、周六 17:30-19:30',
  contact_name: '',
  contact_phone: '',
  note: '',
  sort_order: 0,
  is_active: true,
})

const editingPoint = ref<{
  id: string
  name: string
  district: string
  address: string
  pickup_hours: string
  contact_name: string
  contact_phone: string
  note: string
  sort_order: number
} | null>(null)

// P2-2: Edit / Quote inquiry & Issue cards modal
const editingInquiry = ref<{
  id: string
  org_name: string
  contact_summary: string
  status: GroupInquiryStatus
  admin_reply: string
} | null>(null)

const issuingInquiry = ref<{
  id: string
  org_name: string
  expected_quantity: number
  product_id: string
  product_spec_id: string
  batch_name: string
  count: number
  quantity: number
  expires_days: number
  generated_codes: string[]
} | null>(null)

const lastIssuedBatch = ref<{ org_name: string; batch_name: string; codes: string[] } | null>(null)

const resStatusMeta: Record<string, { label: string; cls: string }> = {
  reserved: { label: '待自提', cls: 'warn' },
  picked_up: { label: '已核销', cls: 'ok' },
  cancelled: { label: '已取消', cls: 'muted' },
  expired: { label: '已过期', cls: 'muted' },
}
function getResStatusMeta(status: string) {
  return resStatusMeta[status] || { label: status || '未知状态', cls: 'muted' }
}

const deliveryModeLabel: Record<GroupDeliveryMode, string> = {
  cards: '电子提货卡',
  pickup: '定点自提',
  delivery: '冷链配送',
}

const inquiryStatusMeta: Record<GroupInquiryStatus, { label: string; cls: string }> = {
  pending: { label: '待报价', cls: 'warn' },
  quoted: { label: '已报价', cls: 'info' },
  issued: { label: '已发卡', cls: 'ok' },
  closed: { label: '已关闭', cls: 'muted' },
}

const pendingReservationCount = computed(() =>
  reservations.value.filter(r => r.status === 'reserved').length,
)

function isPendingPickupOrder(row: PlatformPickupOrder): boolean {
  return (row.status === 'paid' || row.status === 'awaiting_fulfillment') && !row.pickup_verified_at
}

function pickupOrderStoreText(row: PlatformPickupOrder): string {
  if (Array.isArray(row.stores) && row.stores.length) return row.stores.join('、')
  return row.store_name || '—'
}

function pickupOrderWalletText(row: PlatformPickupOrder): string {
  if (row.wallet_applied_cents && row.wallet_applied_cents > 0) return walletYuanText(row.wallet_applied_cents)
  const yuanNum = Number(row.wallet_applied_yuan ?? 0)
  if (Number.isFinite(yuanNum) && yuanNum > 0) return money(yuanNum.toFixed(2))
  return ''
}

const pendingPickupOrderCount = computed(() =>
  pickupOrders.value.filter(o => isPendingPickupOrder(o)).length,
)

const pendingInquiryCount = computed(() =>
  inquiries.value.filter(i => i.status === 'pending').length,
)

function pickupOrderRecipientName(row: PlatformPickupOrder): string {
  return row.recipient?.name || row.recipient_name || row.contact_name || '—'
}

function pickupOrderRecipientPhone(row: PlatformPickupOrder): string {
  return row.recipient?.phone || row.recipient_phone || row.contact_phone || ''
}

function pickupOrderAmountText(row: PlatformPickupOrder): string {
  return money(row.charge_amount ?? row.total_amount ?? row.charge_yuan ?? '0.00')
}

function walletYuanText(cents?: number): string {
  const safe = Math.max(0, Math.round(Number(cents) || 0))
  return money(`${Math.floor(safe / 100)}.${String(safe % 100).padStart(2, '0')}`)
}

function pickupOrderPaymentLabel(method?: PlatformPickupOrder['payment_method']): string {
  if (method === 'wallet') return '储值余额支付'
  if (method === 'wallet_wechat') return '储值+微信'
  if (method === 'wechat') return '微信支付'
  return ''
}

function pickupOrderStatusMeta(row: PlatformPickupOrder): { label: string; cls: string } {
  if (row.pickup_verified_at || row.status === 'completed') return { label: '已核销', cls: 'ok' }
  if (row.status === 'paid' || row.status === 'awaiting_fulfillment') return { label: '待核销', cls: 'warn' }
  if (row.status === 'pending_payment') return { label: '待支付', cls: 'muted' }
  if (row.status === 'cancelled') return { label: '已取消', cls: 'muted' }
  if (row.status === 'expired') return { label: '已超时', cls: 'muted' }
  return { label: row.status, cls: 'muted' }
}

function canVerifyPickupOrder(row: PlatformPickupOrder): boolean {
  return isPendingPickupOrder(row) && Boolean(row.pickup_code)
}

const filteredPickupOrders = computed(() => {
  const q = pickupOrderKeyword.value.trim().toUpperCase()
  return pickupOrders.value.filter(row => {
    if (pickupOrderStatusFilter.value === 'awaiting_fulfillment' && !isPendingPickupOrder(row)) return false
    if (pickupOrderStatusFilter.value === 'completed' && !(row.pickup_verified_at || row.status === 'completed')) return false
    if (!q) return true
    return (
      (row.pickup_code || '').toUpperCase().includes(q) ||
      (row.pickup_point_name || '').toUpperCase().includes(q) ||
      pickupOrderStoreText(row).toUpperCase().includes(q) ||
      pickupOrderRecipientName(row).toUpperCase().includes(q) ||
      pickupOrderRecipientPhone(row).toUpperCase().includes(q) ||
      row.id.toUpperCase().includes(q)
    )
  })
})

const filteredReservations = computed(() => reservations.value)
const resPage = computed(() => Math.floor(resOffset.value / RES_PAGE_SIZE) + 1)
const resTotalPages = computed(() => Math.max(1, Math.ceil(resTotal.value / RES_PAGE_SIZE)))

async function loadReservations(resetOffset = false) {
  if (resetOffset) resOffset.value = 0
  const seq = ++resQuerySeq
  resLoading.value = true
  try {
    const isManualReview = resStatusFilter.value === 'manual_review'
    const rvRes = await p2LocalApi.listPickupReservations({
      status: isManualReview || resStatusFilter.value === 'all' ? undefined : resStatusFilter.value,
      stock_release_status: isManualReview ? 'manual_review' : undefined,
      q: resKeyword.value.trim() || undefined,
      limit: RES_PAGE_SIZE,
      offset: resOffset.value,
    })
    if (seq !== resQuerySeq) return
    reservations.value = rvRes.items
    resTotal.value = rvRes.total
    resManualReviewCount.value = rvRes.manual_review_count
  } catch (err) {
    if (seq !== resQuerySeq) return
    pushToast(err instanceof Error ? err.message : '加载自提预约失败', 'error')
  } finally {
    if (seq === resQuerySeq) resLoading.value = false
  }
}

function goResPage(delta: number) {
  const next = resOffset.value + delta * RES_PAGE_SIZE
  if (next < 0 || next >= resTotal.value) return
  resOffset.value = next
  void loadReservations(false)
}

watch(resStatusFilter, () => {
  void loadReservations(true)
})

const filteredInquiries = computed(() => {
  const q = inqKeyword.value.trim().toUpperCase()
  return inquiries.value.filter(row => {
    if (inqStatusFilter.value !== 'all' && row.status !== inqStatusFilter.value) return false
    if (!q) return true
    return (
      row.org_name.toUpperCase().includes(q) ||
      row.contact_name.toUpperCase().includes(q) ||
      row.contact_phone.toUpperCase().includes(q) ||
      (row.product_name || '').toUpperCase().includes(q)
    )
  })
})

const selectedIssueProduct = computed(() => {
  if (!issuingInquiry.value) return null
  return products.value.find(p => p.id === issuingInquiry.value!.product_id) ?? null
})

const selectedIssueSpecs = computed(() =>
  (selectedIssueProduct.value?.specs ?? []).filter(s => s.is_active),
)

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).formatToParts(d)
  const get = (type: string) => parts.find(p => p.type === type)?.value || ''
  return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
}

async function copyText(text: string, label = '卡号') {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
    } else {
      const area = document.createElement('textarea')
      area.value = text
      area.setAttribute('readonly', '')
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(area)
      if (!ok) throw new Error('浏览器拒绝复制')
    }
    pushToast(`已复制${label}`, 'success')
  } catch {
    pushToast(`复制失败，请手动选中复制：${text}`, 'error')
  }
}

async function loadAll() {
  loading.value = true
  try {
    const isManualReview = resStatusFilter.value === 'manual_review'
    const [ptRes, rvRes, poRes, inqRes, refRes, storeRes, prodRes] = await Promise.all([
      p2LocalApi.listPickupPoints(),
      p2LocalApi.listPickupReservations({
        status: isManualReview || resStatusFilter.value === 'all' ? undefined : resStatusFilter.value,
        stock_release_status: isManualReview ? 'manual_review' : undefined,
        q: resKeyword.value.trim() || undefined,
        limit: RES_PAGE_SIZE,
        offset: resOffset.value,
      }),
      p2LocalApi.listPlatformPickupOrders().catch(() => ({ items: [] as PlatformPickupOrder[] })),
      p2LocalApi.listGroupInquiries(),
      p2LocalApi.getReferralOverview(),
      p2LocalApi.listStores().catch(() => ({ items: [] as Store[], total: 0, limit: 100, offset: 0 })),
      p2LocalApi.listProducts().catch(() => ({ items: [] as Product[], total: 0, limit: 100, offset: 0 })),
    ])
    pickupPoints.value = ptRes.items
    reservations.value = rvRes.items
    resTotal.value = rvRes.total
    resManualReviewCount.value = rvRes.manual_review_count
    pickupOrders.value = poRes.items
    inquiries.value = inqRes.items
    referralOverview.value = refRes
    stores.value = storeRes.items
    products.value = prodRes.items

    if (!pointForm.value.store_id && stores.value.length > 0) {
      pointForm.value.store_id = stores.value[0]!.id
    }
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '加载自提、集采与推荐数据失败', 'error')
  } finally {
    loading.value = false
  }
}

// ---------- P2-1 Handlers ----------
async function createPickupPoint() {
  if (saving.value) return
  if (!pointForm.value.store_id) {
    pushToast('请选择所属店铺', 'error')
    return
  }
  const name = pointForm.value.name.trim()
  const address = pointForm.value.address.trim()
  if (!name || address.length < 2) {
    pushToast('请填写自提点名称与详细地址（至少 2 个字符）', 'error')
    return
  }
  saving.value = true
  try {
    await p2LocalApi.createPickupPoint({
      store_id: pointForm.value.store_id,
      name,
      district: pointForm.value.district.trim(),
      address,
      pickup_hours: pointForm.value.pickup_hours.trim() || '每周三、周六 17:30-19:30',
      contact_name: pointForm.value.contact_name.trim(),
      contact_phone: pointForm.value.contact_phone.trim(),
      note: pointForm.value.note.trim(),
      sort_order: Math.max(0, Math.min(1000, Math.floor(Number(pointForm.value.sort_order) || 0))),
      is_active: pointForm.value.is_active,
    })
    pointForm.value.name = ''
    pointForm.value.district = ''
    pointForm.value.address = ''
    pointForm.value.contact_name = ''
    pointForm.value.contact_phone = ''
    pointForm.value.note = ''
    pushToast('已新增本地自提点', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '新增自提点失败', 'error')
  } finally {
    saving.value = false
  }
}

function openEditPoint(row: PickupPoint) {
  editingPoint.value = {
    id: row.id,
    name: row.name,
    district: row.district || '',
    address: row.address,
    pickup_hours: row.pickup_hours || '',
    contact_name: row.contact_name || '',
    contact_phone: row.contact_phone || '',
    note: row.note || '',
    sort_order: row.sort_order,
  }
}

async function saveEditPoint() {
  if (!editingPoint.value || saving.value) return
  if (!editingPoint.value.name.trim() || editingPoint.value.address.trim().length < 2) {
    pushToast('请填写自提点名称与详细地址', 'error')
    return
  }
  saving.value = true
  try {
    await p2LocalApi.patchPickupPoint(editingPoint.value.id, {
      name: editingPoint.value.name.trim(),
      district: editingPoint.value.district.trim(),
      address: editingPoint.value.address.trim(),
      pickup_hours: editingPoint.value.pickup_hours.trim(),
      contact_name: editingPoint.value.contact_name.trim(),
      contact_phone: editingPoint.value.contact_phone.trim(),
      note: editingPoint.value.note.trim(),
      sort_order: Math.max(0, Math.min(1000, Math.floor(Number(editingPoint.value.sort_order) || 0))),
    })
    editingPoint.value = null
    pushToast('已更新自提点信息', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新自提点失败', 'error')
  } finally {
    saving.value = false
  }
}

async function togglePointActive(row: PickupPoint) {
  const nextActive = !row.is_active
  const accepted = await confirmDialog.value?.ask({
    title: nextActive ? '启用自提点' : '停用自提点',
    description: nextActive
      ? `确定重新启用「${row.name}」吗？启用后受邀成员可预约到点自提。`
      : `确定停用「${row.name}」吗？停用后将暂停新预约，已有待自提记录仍可核销。`,
    action: nextActive ? '确认启用' : '确认停用',
    destructive: !nextActive,
  })
  if (!accepted) return
  try {
    await p2LocalApi.patchPickupPoint(row.id, { is_active: nextActive })
    pushToast(`已${nextActive ? '启用' : '停用'}「${row.name}」`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '操作失败', 'error')
  }
}

async function verifyReservation(row: PickupReservation) {
  const accepted = await confirmDialog.value?.ask({
    title: '⚠️ 线下未付款预约 · 确认现场收款并核销',
    description: `核销码：${row.pickup_code} ｜ 取货人：${row.contact_name}（${row.contact_phone}） ｜ 商品：${row.product_name} × ${row.quantity} ｜ 现场应收金额：¥${row.total_yuan}。该单尚未线上付款，请确认已在现场足额收款后再交付！`,
    action: `确认已收 ¥${row.total_yuan} 并核销`,
    destructive: true,
  })
  if (!accepted) return
  try {
    await p2LocalApi.verifyPickupReservation(row.id, true)
    pushToast(`已确认现场收款并核销：${row.pickup_code}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '自提核销失败', 'error')
  }
}

async function submitQuickVerify() {
  const code = quickVerifyCode.value.trim().toUpperCase()
  if (!code || verifyingCode.value) return
  verifyingCode.value = true
  try {
    const preview = await p2LocalApi.previewPickupByCode(code)
    const isOffline = preview.requires_offline_payment_confirm
    const accepted = await confirmDialog.value?.ask({
      title: isOffline ? '⚠️ 线下未付款自提 · 现场收款确认' : '确认线上已付自提交付',
      description: [
        `核销码：${preview.pickup_code}`,
        `取货人：${preview.recipient_name}（${preview.recipient_phone}）`,
        `自提点：${preview.pickup_point_name}`,
        `商品明细：${preview.items_summary}`,
        isOffline ? `现场应收：¥${preview.total_amount}（尚未线上付款）` : `已线上实付：¥${preview.total_amount}`,
        preview.payment_notice,
      ].join(' ｜ '),
      action: isOffline ? `确认已现场收款 ¥${preview.total_amount} 并交付` : '确认已完成交付',
      destructive: isOffline,
    })
    if (!accepted) return
    const res = await p2LocalApi.verifyPickupByCode(code, isOffline)
    quickVerifyCode.value = ''
    const kindHint = res.kind === 'reservation' ? '自提预约单' : res.kind === 'order' ? '结算自提订单' : '核销码'
    pushToast(res.payment_notice || res.message || `${kindHint}核销成功：${res.pickup_code || code}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '核销码核销失败，请确认核销码是否正确', 'error')
  } finally {
    verifyingCode.value = false
  }
}

async function verifyPickupOrderRow(row: PlatformPickupOrder) {
  if (!row.pickup_code || verifyingCode.value) return
  const accepted = await confirmDialog.value?.ask({
    title: '确认核销结算自提订单',
    description: `请核对核销码 ${row.pickup_code}（${pickupOrderRecipientName(row)} · ${pickupOrderStoreText(row)} · ${pickupOrderAmountText(row)}）。确认已完成现场提货？`,
    action: '确认核销',
    destructive: false,
  })
  if (!accepted) return
  verifyingCode.value = true
  try {
    const res = await p2LocalApi.verifyPickupByCode(row.pickup_code)
    pushToast(res.message || `自提订单核销成功：${row.pickup_code}`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '自提订单核销失败', 'error')
  } finally {
    verifyingCode.value = false
  }
}

async function resolveManualStockReview(row: PickupReservation) {
  const accepted = await confirmDialog.value?.ask({
    title: '确认已完成历史预约人工核库',
    description: `预约码 ${row.pickup_code}（${row.product_name} × ${row.quantity}）因历史多规格未绑定原 SKU 未自动回库。请确认已手工核对商品库存后标记已处理？`,
    action: '标记已核库',
    destructive: false,
  })
  if (!accepted) return
  try {
    await p2LocalApi.resolveReservationStockReview(row.id, '平台人工核库确认')
    pushToast(`已标记 ${row.pickup_code} 完成人工核库`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '标记核库失败', 'error')
  }
}

// ---------- P2-2 Handlers ----------
function openEditInquiry(row: GroupProcurementInquiry) {
  editingInquiry.value = {
    id: row.id,
    org_name: row.org_name,
    contact_summary: `${row.contact_name}（${row.contact_phone}）`,
    status: row.status,
    admin_reply: row.admin_reply || '',
  }
}

async function saveEditInquiry() {
  if (!editingInquiry.value || saving.value) return
  saving.value = true
  try {
    await p2LocalApi.patchGroupInquiry(editingInquiry.value.id, {
      status: editingInquiry.value.status,
      admin_reply: editingInquiry.value.admin_reply.trim(),
    })
    editingInquiry.value = null
    pushToast('已更新集采报价与状态', 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '更新集采需求失败', 'error')
  } finally {
    saving.value = false
  }
}

function onIssueProductChange() {
  if (!issuingInquiry.value) return
  const defaultSpec = selectedIssueSpecs.value.find(s => s.is_default) ?? selectedIssueSpecs.value[0]
  issuingInquiry.value.product_spec_id = defaultSpec ? defaultSpec.id : ''
}

function openIssueCards(row: GroupProcurementInquiry) {
  const initialProductId = row.product_id || products.value[0]?.id || ''
  issuingInquiry.value = {
    id: row.id,
    org_name: row.org_name,
    expected_quantity: row.expected_quantity,
    product_id: initialProductId,
    product_spec_id: '',
    batch_name: `${row.org_name} · 集采电子提货卡`,
    count: Math.min(50, Math.max(1, row.expected_quantity || 5)),
    quantity: 1,
    expires_days: 180,
    generated_codes: [],
  }
  onIssueProductChange()
}

async function submitIssueCards() {
  if (!issuingInquiry.value || saving.value) return
  if (!issuingInquiry.value.product_id) {
    pushToast('请选择要绑定的提货商品', 'error')
    return
  }
  const batchName = issuingInquiry.value.batch_name.trim() || `${issuingInquiry.value.org_name} · 集采电子提货卡`
  saving.value = true
  try {
    const res = await p2LocalApi.issueCardsForInquiry(issuingInquiry.value.id, {
      product_id: issuingInquiry.value.product_id,
      product_spec_id: issuingInquiry.value.product_spec_id || null,
      batch_name: batchName,
      count: Math.max(1, Math.min(50, Math.floor(Number(issuingInquiry.value.count) || 1))),
      quantity: Math.max(1, Math.min(20, Math.floor(Number(issuingInquiry.value.quantity) || 1))),
      expires_days: Math.max(7, Math.min(1095, Math.floor(Number(issuingInquiry.value.expires_days) || 180))),
    })
    const codes = res.cards.map(c => c.card_code)
    issuingInquiry.value.generated_codes = codes
    lastIssuedBatch.value = {
      org_name: issuingInquiry.value.org_name,
      batch_name: res.inquiry.issued_batch_name || batchName,
      codes,
    }
    pushToast(`已为「${issuingInquiry.value.org_name}」生成 ${codes.length} 张提货卡`, 'success')
    await loadAll()
  } catch (err) {
    pushToast(err instanceof Error ? err.message : '一键生成提货卡失败', 'error')
  } finally {
    saving.value = false
  }
}

onMounted(loadAll)
</script>

<template>
  <section class="page-stack">
    <header class="page-head">
      <div class="head-copy">
        <h1>自提、集采与老带新</h1>
        <p class="muted">管理本地定点自提与到点核销、单位福利集采一键发卡，以及基于内部免费推荐邀请制的邻里推荐总览。</p>
      </div>
      <button type="button" class="btn-secondary" :disabled="loading" @click="loadAll">
        {{ loading ? '刷新中…' : '刷新数据' }}
      </button>
    </header>

    <div class="tab-bar" role="tablist" aria-label="本地熟人私域管理模块">
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'pickup'" :class="{ active: tab === 'pickup' }" @click="tab = 'pickup'">
        定点自提与核销（{{ pendingReservationCount + pendingPickupOrderCount }} 待核销）
      </button>
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'group'" :class="{ active: tab === 'group' }" @click="tab = 'group'">
        单位集采与一键发卡（{{ pendingInquiryCount }} 待报价）
      </button>
      <button type="button" role="tab" class="tab-btn" :aria-selected="tab === 'referrals'" :class="{ active: tab === 'referrals' }" @click="tab = 'referrals'">
        老带新推荐总览
      </button>
    </div>

    <!-- Tab 1: Local pickup points & reservation verification -->
    <template v-if="tab === 'pickup'">
      <section class="panel quick-verify-panel" aria-label="快捷核销码核销">
        <div class="quick-verify-copy">
          <h2>快捷核销码核销</h2>
          <span class="muted">兼容自提预约单与结算自提订单，输入 ZT-XXXXXX 一键核销</span>
        </div>
        <form class="quick-verify-form" @submit.prevent="submitQuickVerify">
          <input
            v-model="quickVerifyCode"
            class="filter-input quick-verify-input"
            maxlength="32"
            placeholder="输入核销码，如 ZT-XXXXXX"
            aria-label="快捷核销码"
            :disabled="verifyingCode"
          />
          <button type="submit" class="btn-primary" :disabled="verifyingCode || !quickVerifyCode.trim()">
            {{ verifyingCode ? '核销中…' : '一键核销' }}
          </button>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>新增本地自提点</h2>
          <span class="muted">启用中的自提点将同步开放给受邀免费成员预约免运费自提</span>
        </div>
        <form class="form-grid" @submit.prevent="createPickupPoint">
          <label class="field">
            <span>所属店铺</span>
            <select v-model="pointForm.store_id" required>
              <option value="" disabled>请选择店铺</option>
              <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
            </select>
          </label>
          <label class="field">
            <span>自提点名称</span>
            <input v-model="pointForm.name" maxlength="100" required placeholder="如 汇东邻里驿站" />
          </label>
          <label class="field">
            <span>所属片区（选填）</span>
            <input v-model="pointForm.district" maxlength="64" placeholder="如 自流井区 / 高新区" />
          </label>
          <label class="field">
            <span>详细地址</span>
            <input v-model="pointForm.address" maxlength="255" required placeholder="街道门牌及具体提货位置" />
          </label>
          <label class="field">
            <span>自提时段</span>
            <input v-model="pointForm.pickup_hours" maxlength="120" placeholder="如 每周三、周六 17:30-19:30" />
          </label>
          <label class="field">
            <span>站长 / 联系人</span>
            <input v-model="pointForm.contact_name" maxlength="64" placeholder="如 陈站长" />
          </label>
          <label class="field">
            <span>联系电话</span>
            <input v-model="pointForm.contact_phone" maxlength="32" placeholder="手机号或座机" />
          </label>
          <label class="field">
            <span>备注（选填）</span>
            <input v-model="pointForm.note" maxlength="200" placeholder="如 冷藏鲜果请当日取走" />
          </label>
          <label class="field">
            <span>排序权重（越小越靠前）</span>
            <input v-model.number="pointForm.sort_order" type="number" min="0" max="1000" />
          </label>
          <label class="field">
            <span>初始状态</span>
            <select v-model="pointForm.is_active">
              <option :value="true">立即启用</option>
              <option :value="false">暂不启用</option>
            </select>
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving || !stores.length">{{ saving ? '提交中…' : '+ 新增自提点' }}</button>
          </div>
        </form>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>自提点列表（{{ pickupPoints.length }}）</h2>
          <span class="muted">可随时编辑地址时段或暂停接待新预约</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>自提点 / 所属店铺</th>
                <th>地址与备注</th>
                <th>自提时段</th>
                <th>联系人</th>
                <th class="center">状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!pickupPoints.length">
                <td colspan="6" class="empty-cell">暂未配置自提点，请在上方表单新增。</td>
              </tr>
              <tr v-for="row in pickupPoints" :key="row.id">
                <td>
                  <strong class="cell-title">{{ row.name }}</strong>
                  <div class="cell-sub">{{ [row.district, row.store_name].filter(Boolean).join(' · ') }}</div>
                </td>
                <td class="wrap-cell">
                  <div>{{ row.address }}</div>
                  <div v-if="row.note" class="cell-sub">{{ row.note }}</div>
                </td>
                <td class="wrap-cell">{{ row.pickup_hours || '—' }}</td>
                <td>
                  <div>{{ row.contact_name || '—' }}</div>
                  <div v-if="row.contact_phone" class="cell-sub">{{ row.contact_phone }}</div>
                </td>
                <td class="center">
                  <span class="status-pill" :class="row.is_active ? 'ok' : 'muted'">{{ row.is_active ? '启用中' : '已停用' }}</span>
                  <div class="cell-sub">#{{ row.sort_order }}</div>
                </td>
                <td class="right">
                  <div class="row-actions">
                    <button type="button" class="btn-link" @click="openEditPoint(row)">编辑</button>
                    <button type="button" class="btn-link" :class="{ danger: row.is_active }" @click="togglePointActive(row)">
                      {{ row.is_active ? '停用' : '启用' }}
                    </button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="resTotal > RES_PAGE_SIZE" class="row-actions" style="justify-content: flex-end; margin-top: 12px;">
          <button type="button" class="btn-link" :disabled="resLoading || resOffset === 0" @click="goResPage(-1)">上一页</button>
          <span class="muted">第 {{ resPage }} / {{ resTotalPages }} 页（共 {{ resTotal }} 条）</span>
          <button type="button" class="btn-link" :disabled="resLoading || resOffset + RES_PAGE_SIZE >= resTotal" @click="goResPage(1)">下一页</button>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>结算自提订单（{{ pickupOrders.length }}）</h2>
          <div class="filter-bar">
            <input v-model="pickupOrderKeyword" class="filter-input" placeholder="搜核销码 / 门店 / 提货人 / 手机号 / 订单号" />
            <select v-model="pickupOrderStatusFilter" class="filter-select" aria-label="筛选自提订单状态">
              <option value="all">全部状态</option>
              <option value="awaiting_fulfillment">待核销</option>
              <option value="completed">已核销</option>
            </select>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table pickup-order-table">
            <colgroup>
              <col style="width: 15%" />
              <col style="width: 17%" />
              <col style="width: 13%" />
              <col style="width: 16%" />
              <col style="width: 15%" />
              <col style="width: 12%" />
              <col style="width: 12%" />
            </colgroup>
            <thead>
              <tr>
                <th>核销码</th>
                <th>自提点</th>
                <th>提货人</th>
                <th>门店</th>
                <th>金额 / 储值抵扣</th>
                <th class="center">订单状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!filteredPickupOrders.length">
                <td colspan="7" class="empty-cell">{{ pickupOrders.length ? '当前筛选条件下无匹配结算自提订单。' : '暂无结算自提订单。' }}</td>
              </tr>
              <tr v-for="row in filteredPickupOrders" :key="row.id">
                <td class="pickup-wrap">
                  <div v-if="row.pickup_code" class="code-cell code-cell-wrap">
                    <span class="mono-code">{{ row.pickup_code }}</span>
                    <button type="button" class="copy-mini" @click="copyText(row.pickup_code, '核销码')">复制</button>
                  </div>
                  <span v-else class="muted">待支付生成</span>
                </td>
                <td class="pickup-wrap">
                  <strong class="cell-title">{{ row.pickup_point_name || '—' }}</strong>
                  <div v-if="row.pickup_hours" class="cell-sub">{{ row.pickup_hours }}</div>
                  <div v-else-if="row.pickup_point_address" class="cell-sub">{{ row.pickup_point_address }}</div>
                </td>
                <td class="pickup-wrap">
                  <div>{{ pickupOrderRecipientName(row) }}</div>
                  <div v-if="pickupOrderRecipientPhone(row)" class="cell-sub">{{ pickupOrderRecipientPhone(row) }}</div>
                </td>
                <td class="pickup-wrap">
                  <strong class="cell-title">{{ pickupOrderStoreText(row) }}</strong>
                  <div class="cell-sub">单号 {{ row.id.slice(0, 8) }} · {{ fmtTime(row.created_at) }}</div>
                </td>
                <td class="pickup-wrap">
                  <strong>{{ pickupOrderAmountText(row) }}</strong>
                  <div v-if="pickupOrderWalletText(row)" class="cell-sub wallet-sub">
                    储值抵扣 {{ pickupOrderWalletText(row) }}
                  </div>
                  <div v-if="pickupOrderPaymentLabel(row.payment_method)" class="cell-sub">
                    <span class="pay-mini-tag" :class="row.payment_method">{{ pickupOrderPaymentLabel(row.payment_method) }}</span>
                  </div>
                </td>
                <td class="center pickup-wrap">
                  <span class="status-pill" :class="pickupOrderStatusMeta(row).cls">
                    {{ pickupOrderStatusMeta(row).label }}
                  </span>
                  <div v-if="row.pickup_verified_at" class="cell-sub">{{ fmtTime(row.pickup_verified_at) }}</div>
                </td>
                <td class="right pickup-wrap">
                  <button
                    v-if="canVerifyPickupOrder(row)"
                    type="button"
                    class="btn-link strong"
                    :disabled="verifyingCode"
                    @click="verifyPickupOrderRow(row)"
                  >
                    一键核销
                  </button>
                  <span v-else class="muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="resTotal > RES_PAGE_SIZE" class="row-actions" style="justify-content: flex-end; margin-top: 12px;">
          <button type="button" class="btn-link" :disabled="resLoading || resOffset === 0" @click="goResPage(-1)">上一页</button>
          <span class="muted">第 {{ resPage }} / {{ resTotalPages }} 页（共 {{ resTotal }} 条）</span>
          <button type="button" class="btn-link" :disabled="resLoading || resOffset + RES_PAGE_SIZE >= resTotal" @click="goResPage(1)">下一页</button>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>自提预约核销台账（共 {{ resTotal }} 笔{{ resManualReviewCount ? ` · 待人工核库 ${resManualReviewCount} 笔` : '' }}）</h2>
          <div class="filter-bar">
            <input
              v-model="resKeyword"
              class="filter-input"
              placeholder="搜核销码 ZT- / 手机号 / 联系人 / 商品"
              @keyup.enter="loadReservations(true)"
            />
            <button type="button" class="btn-link" :disabled="resLoading" @click="loadReservations(true)">查询</button>
            <select v-model="resStatusFilter" class="filter-select" aria-label="筛选自提状态">
              <option value="all">全部状态</option>
              <option value="reserved">待自提</option>
              <option value="picked_up">已核销</option>
              <option value="cancelled">已取消</option>
              <option value="expired">已过期</option>
              <option value="manual_review">待人工核库 ({{ resManualReviewCount }})</option>
            </select>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>核销码</th>
                <th>自提点 / 日期</th>
                <th>商品 / 数量</th>
                <th class="num">金额</th>
                <th>预约人 / 备注</th>
                <th class="center">状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!filteredReservations.length">
                <td colspan="7" class="empty-cell">{{ reservations.length ? '当前筛选条件下无匹配预约记录。' : '暂无自提预约记录。' }}</td>
              </tr>
              <tr v-for="row in filteredReservations" :key="row.id">
                <td>
                  <div class="code-cell">
                    <span class="mono-code">{{ row.pickup_code }}</span>
                    <button type="button" class="copy-mini" @click="copyText(row.pickup_code, '核销码')">复制</button>
                  </div>
                </td>
                <td class="wrap-cell">
                  <strong class="cell-title">{{ row.pickup_point_name }}</strong>
                  <div class="cell-sub">{{ row.pickup_date }}</div>
                </td>
                <td class="wrap-cell">
                  <strong class="cell-title">{{ row.product_name }}</strong>
                  <div class="cell-sub">¥{{ row.unit_price_yuan }} × {{ row.quantity }}</div>
                </td>
                <td class="num"><strong>¥{{ row.total_yuan }}</strong></td>
                <td class="wrap-cell">
                  <div>{{ row.contact_name }}</div>
                  <div class="cell-sub">{{ row.contact_phone }}</div>
                  <div v-if="row.note" class="cell-sub">{{ row.note }}</div>
                </td>
                <td class="center">
                  <span class="status-pill" :class="getResStatusMeta(row.status).cls">
                    {{ getResStatusMeta(row.status).label }}
                  </span>
                  <div v-if="row.stock_release_status === 'manual_review'" class="cell-sub">
                    <span class="status-pill warn">待人工核库</span>
                  </div>
                  <div v-if="row.picked_up_at" class="cell-sub">{{ fmtTime(row.picked_up_at) }}</div>
                </td>
                <td class="right">
                  <button v-if="row.status === 'reserved'" type="button" class="btn-link strong" @click="verifyReservation(row)">
                    确认自提核销
                  </button>
                  <button
                    v-else-if="row.stock_release_status === 'manual_review'"
                    type="button"
                    class="btn-link strong"
                    @click="resolveManualStockReview(row)"
                  >
                    标记已核库
                  </button>
                  <span v-else class="muted">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="resTotal > RES_PAGE_SIZE" class="row-actions" style="justify-content: flex-end; margin-top: 12px;">
          <button type="button" class="btn-link" :disabled="resLoading || resOffset === 0" @click="goResPage(-1)">上一页</button>
          <span class="muted">第 {{ resPage }} / {{ resTotalPages }} 页（共 {{ resTotal }} 条）</span>
          <button type="button" class="btn-link" :disabled="resLoading || resOffset + RES_PAGE_SIZE >= resTotal" @click="goResPage(1)">下一页</button>
        </div>
      </section>
    </template>

    <!-- Tab 2: Group procurement inquiries & 1-click card issuance -->
    <template v-else-if="tab === 'group'">
      <section v-if="lastIssuedBatch" class="panel latest-panel">
        <div class="latest-head">
          <strong>最近一次一键发卡：{{ lastIssuedBatch.org_name }}（{{ lastIssuedBatch.batch_name }}，共 {{ lastIssuedBatch.codes.length }} 张）</strong>
          <div class="row-actions">
            <button type="button" class="btn-link" @click="copyText(lastIssuedBatch.codes.join('\n'), '全部卡号')">一键复制全部卡号</button>
            <button type="button" class="btn-link muted-link" @click="lastIssuedBatch = null">收起</button>
          </div>
        </div>
        <div class="code-chips">
          <button v-for="code in lastIssuedBatch.codes" :key="code" type="button" class="code-chip" @click="copyText(code)">
            {{ code }}
          </button>
        </div>
      </section>

      <section class="panel">
        <div class="panel-head">
          <h2>单位集采需求台账（最近 100 条）</h2>
          <div class="filter-bar">
            <input v-model="inqKeyword" class="filter-input" placeholder="搜单位名称 / 联系人 / 手机号 / 商品" />
            <select v-model="inqStatusFilter" class="filter-select" aria-label="筛选集采状态">
              <option value="all">全部状态</option>
              <option value="pending">待报价</option>
              <option value="quoted">已报价</option>
              <option value="issued">已发卡</option>
              <option value="closed">已关闭</option>
            </select>
          </div>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th>单位名称</th>
                <th>联系人</th>
                <th>意向商品 / 份数</th>
                <th class="center">交付方式</th>
                <th>备注 / 报价回复</th>
                <th class="center">状态</th>
                <th class="right">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!filteredInquiries.length">
                <td colspan="7" class="empty-cell">{{ inquiries.length ? '当前筛选条件下无匹配需求单。' : '暂无单位福利集采申请。' }}</td>
              </tr>
              <tr v-for="row in filteredInquiries" :key="row.id">
                <td class="wrap-cell">
                  <strong class="cell-title">{{ row.org_name }}</strong>
                  <div class="cell-sub">{{ fmtTime(row.created_at) }}</div>
                </td>
                <td>
                  <div>{{ row.contact_name }}</div>
                  <div class="cell-sub">{{ row.contact_phone }}</div>
                </td>
                <td class="wrap-cell">
                  <strong class="cell-title">{{ row.product_name || '待沟通选品' }}</strong>
                  <div class="cell-sub">
                    预计 {{ row.expected_quantity }} 份{{ row.budget_note ? ` · ${row.budget_note}` : '' }}
                  </div>
                </td>
                <td class="center">
                  <span class="mode-tag">{{ deliveryModeLabel[row.delivery_mode] || row.delivery_mode }}</span>
                </td>
                <td class="wrap-cell">
                  <div v-if="row.note">{{ row.note }}</div>
                  <div v-if="row.admin_reply" class="cell-sub reply-text">回复：{{ row.admin_reply }}</div>
                  <span v-if="!row.note && !row.admin_reply" class="muted">—</span>
                </td>
                <td class="center">
                  <span class="status-pill" :class="inquiryStatusMeta[row.status].cls">
                    {{ inquiryStatusMeta[row.status].label }}
                  </span>
                  <div v-if="row.issued_card_count > 0" class="cell-sub">已发 {{ row.issued_card_count }} 张</div>
                </td>
                <td class="right">
                  <div class="row-actions">
                    <button type="button" class="btn-link" @click="openEditInquiry(row)">报价/状态</button>
                    <button type="button" class="btn-link strong" @click="openIssueCards(row)">一键转提货卡</button>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="resTotal > RES_PAGE_SIZE" class="row-actions" style="justify-content: flex-end; margin-top: 12px;">
          <button type="button" class="btn-link" :disabled="resLoading || resOffset === 0" @click="goResPage(-1)">上一页</button>
          <span class="muted">第 {{ resPage }} / {{ resTotalPages }} 页（共 {{ resTotal }} 条）</span>
          <button type="button" class="btn-link" :disabled="resLoading || resOffset + RES_PAGE_SIZE >= resTotal" @click="goResPage(1)">下一页</button>
        </div>
      </section>
    </template>

    <!-- Tab 3: Simple internal referral overview (NO tiers/levels) -->
    <template v-else>
      <div class="policy-note">
        自戎贡耕采用<strong>本地内部免费推荐邀请制</strong>，无收费门槛、无会员等级划分；以下仅按实际邀请开通人数与推荐获赠积分统计。
      </div>

      <div class="kpi-grid">
        <article class="kpi-card">
          <span class="kpi-label">有效免费会员总数</span>
          <strong class="kpi-value">{{ referralOverview.total_active_members }}</strong>
        </article>
        <article class="kpi-card kpi-ok">
          <span class="kpi-label">累计邀请开通数</span>
          <strong class="kpi-value">{{ referralOverview.total_redemptions }}</strong>
        </article>
        <article class="kpi-card kpi-info">
          <span class="kpi-label">邻里转介绍人数</span>
          <strong class="kpi-value">{{ referralOverview.member_referred_count }}</strong>
        </article>
        <article class="kpi-card kpi-accent">
          <span class="kpi-label">累计发放推荐积分</span>
          <strong class="kpi-value">{{ referralOverview.total_inviter_points }}</strong>
        </article>
      </div>

      <section class="panel">
        <div class="panel-head">
          <h2>内部推荐人排行榜（Top 15）</h2>
          <span class="muted">平台端展示真实成员名称，消费者端自动脱敏展示</span>
        </div>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th class="center">排名</th>
                <th>成员名称</th>
                <th class="num">累计邀请人数</th>
                <th class="num">累计获赠积分</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!referralOverview.leaderboard.length">
                <td colspan="4" class="empty-cell">暂无邻里推荐开通记录。</td>
              </tr>
              <tr v-for="row in referralOverview.leaderboard" :key="row.user_id">
                <td class="center">
                  <span class="rank-pill" :class="{ top: row.rank <= 3 }">#{{ row.rank }}</span>
                </td>
                <td><strong class="cell-title">{{ row.display_name }}</strong></td>
                <td class="num">{{ row.invited_count }} 人</td>
                <td class="num accent-text">{{ row.points_earned }} 积分</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="resTotal > RES_PAGE_SIZE" class="row-actions" style="justify-content: flex-end; margin-top: 12px;">
          <button type="button" class="btn-link" :disabled="resLoading || resOffset === 0" @click="goResPage(-1)">上一页</button>
          <span class="muted">第 {{ resPage }} / {{ resTotalPages }} 页（共 {{ resTotal }} 条）</span>
          <button type="button" class="btn-link" :disabled="resLoading || resOffset + RES_PAGE_SIZE >= resTotal" @click="goResPage(1)">下一页</button>
        </div>
      </section>
    </template>

    <!-- Edit Pickup Point Modal -->
    <div v-if="editingPoint" class="edit-backdrop" @click.self="editingPoint = null">
      <section class="edit-modal" role="dialog" aria-modal="true" aria-label="编辑自提点">
        <header class="edit-head">
          <h3>编辑自提点</h3>
          <button type="button" class="btn-secondary" @click="editingPoint = null">关闭</button>
        </header>
        <form class="form-grid" @submit.prevent="saveEditPoint">
          <label class="field">
            <span>自提点名称</span>
            <input v-model="editingPoint.name" maxlength="100" required />
          </label>
          <label class="field">
            <span>所属片区</span>
            <input v-model="editingPoint.district" maxlength="64" />
          </label>
          <label class="field">
            <span>详细地址</span>
            <input v-model="editingPoint.address" maxlength="255" required />
          </label>
          <label class="field">
            <span>自提时段</span>
            <input v-model="editingPoint.pickup_hours" maxlength="120" />
          </label>
          <label class="field">
            <span>联系人</span>
            <input v-model="editingPoint.contact_name" maxlength="64" />
          </label>
          <label class="field">
            <span>联系电话</span>
            <input v-model="editingPoint.contact_phone" maxlength="32" />
          </label>
          <label class="field">
            <span>备注</span>
            <input v-model="editingPoint.note" maxlength="200" />
          </label>
          <label class="field">
            <span>排序权重</span>
            <input v-model.number="editingPoint.sort_order" type="number" min="0" max="1000" />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存修改' }}</button>
          </div>
        </form>
      </section>
    </div>

    <!-- Quote / Update Inquiry Modal -->
    <div v-if="editingInquiry" class="edit-backdrop" @click.self="editingInquiry = null">
      <section class="edit-modal modal-narrow" role="dialog" aria-modal="true" aria-label="报价与更新状态">
        <header class="edit-head">
          <h3>报价 / 更新集采状态</h3>
          <button type="button" class="btn-secondary" @click="editingInquiry = null">关闭</button>
        </header>
        <p class="modal-summary">{{ editingInquiry.org_name }} · {{ editingInquiry.contact_summary }}</p>
        <form class="form-stack" @submit.prevent="saveEditInquiry">
          <label class="field">
            <span>当前状态</span>
            <select v-model="editingInquiry.status">
              <option value="pending">待报价</option>
              <option value="quoted">已报价</option>
              <option value="issued">已发卡</option>
              <option value="closed">已关闭</option>
            </select>
          </label>
          <label class="field">
            <span>报价说明 / 回复内容（最多 300 字）</span>
            <textarea v-model="editingInquiry.admin_reply" rows="4" maxlength="300" placeholder="填写团购单价、交付安排与联系确认事项" />
          </label>
          <div class="form-actions right-actions">
            <button type="submit" class="btn-primary" :disabled="saving">{{ saving ? '保存中…' : '保存回复' }}</button>
          </div>
        </form>
      </section>
    </div>

    <!-- 1-Click Issue Cards Modal -->
    <div v-if="issuingInquiry" class="edit-backdrop" @click.self="issuingInquiry = null">
      <section class="edit-modal" role="dialog" aria-modal="true" aria-label="一键转企业电子提货卡">
        <header class="edit-head">
          <h3>一键转电子提货卡</h3>
          <button type="button" class="btn-secondary" @click="issuingInquiry = null">完成并关闭</button>
        </header>
        <p class="modal-summary">
          单位：<strong>{{ issuingInquiry.org_name }}</strong>（意向数量：{{ issuingInquiry.expected_quantity }} 份）。生成后需求单将自动标记为「已发卡」。
        </p>

        <form v-if="!issuingInquiry.generated_codes.length" class="form-grid" @submit.prevent="submitIssueCards">
          <label class="field">
            <span>绑定提货商品</span>
            <select v-model="issuingInquiry.product_id" required @change="onIssueProductChange">
              <option value="" disabled>请选择商品</option>
              <option v-for="prod in products" :key="prod.id" :value="prod.id">
                {{ prod.name }}（库存 {{ prod.stock_quantity }}）
              </option>
            </select>
          </label>
          <label class="field">
            <span>商品规格（选填）</span>
            <select v-model="issuingInquiry.product_spec_id" :disabled="!selectedIssueSpecs.length">
              <option value="">{{ selectedIssueSpecs.length ? '默认商品单位' : '该商品暂无多规格' }}</option>
              <option v-for="spec in selectedIssueSpecs" :key="spec.id" :value="spec.id">
                {{ spec.label }}（库存 {{ spec.stock_quantity }}）
              </option>
            </select>
          </label>
          <label class="field">
            <span>批次名称</span>
            <input v-model="issuingInquiry.batch_name" maxlength="100" required />
          </label>
          <label class="field">
            <span>生成张数（1-50）</span>
            <input v-model.number="issuingInquiry.count" type="number" min="1" max="50" required />
          </label>
          <label class="field">
            <span>单卡兑换份数（1-20）</span>
            <input v-model.number="issuingInquiry.quantity" type="number" min="1" max="20" required />
          </label>
          <label class="field">
            <span>有效天数（7-1095）</span>
            <input v-model.number="issuingInquiry.expires_days" type="number" min="7" max="1095" required />
          </label>
          <div class="form-actions">
            <button type="submit" class="btn-primary" :disabled="saving || !products.length">
              {{ saving ? '生成中…' : '立即生成提货卡' }}
            </button>
          </div>
        </form>

        <div v-else class="latest-batch">
          <div class="latest-head">
            <strong>已生成 {{ issuingInquiry.generated_codes.length }} 张电子提货卡，点击卡号可复制：</strong>
            <button type="button" class="btn-link" @click="copyText(issuingInquiry.generated_codes.join('\n'), '全部卡号')">
              一键复制全部卡号
            </button>
          </div>
          <div class="code-chips">
            <button v-for="code in issuingInquiry.generated_codes" :key="code" type="button" class="code-chip" @click="copyText(code)">
              {{ code }}
            </button>
          </div>
        </div>
      </section>
    </div>

    <ActionConfirmDialog ref="confirmDialog" />
  </section>
</template>

<style scoped>
.page-stack { display: flex; flex-direction: column; gap: 18px; min-width: 0; max-width: 100%; }
.page-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
.head-copy { min-width: 0; flex: 1 1 320px; }
.page-head h1 { margin: 0 0 6px; font-size: 22px; }
.muted { color: var(--muted, #6b7280); margin: 0; font-size: 13px; }
.tab-bar { display: flex; gap: 8px; flex-wrap: wrap; }
.tab-btn { height: 38px; padding: 0 16px; border-radius: 999px; border: 1px solid #e5e7eb; background: #fff; color: #374151; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.tab-btn.active { background: #dc2430; border-color: #dc2430; color: #fff; }
.panel { background: #fff; border: 1px solid #eceef2; border-radius: 16px; padding: 18px 20px; min-width: 0; }
.latest-panel { border: 1px dashed #fca5a5; background: #fff7f7; }
.quick-verify-panel { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; border-color: #fecaca; background: #fff7f7; }
.quick-verify-copy { display: flex; flex-direction: column; gap: 4px; min-width: 0; flex: 1 1 260px; }
.quick-verify-copy h2 { margin: 0; font-size: 16px; }
.quick-verify-form { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.quick-verify-input { width: 240px; font-family: ui-monospace, SFMono-Regular, monospace; letter-spacing: 0.4px; }
.pickup-order-table { table-layout: fixed; width: 100%; }
.pickup-order-table th, .pickup-order-table td { white-space: normal; overflow-wrap: anywhere; word-break: break-word; }
.pickup-order-table th.right, .pickup-order-table td.right { white-space: normal; }
.pickup-wrap { white-space: normal !important; overflow-wrap: anywhere; word-break: break-word; }
.code-cell-wrap { flex-wrap: wrap; white-space: normal; }
.wallet-sub { color: #15803d; font-weight: 500; }
.pay-mini-tag { display: inline-flex; align-items: center; padding: 1px 6px; border-radius: 999px; font-size: 11px; font-weight: 600; background: #f3f4f6; color: #374151; }
.pay-mini-tag.wallet { background: #ecfdf3; color: #15803d; }
.pay-mini-tag.wallet_wechat { background: #fffbeb; color: #b45309; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; flex-wrap: wrap; }
.panel-head h2 { margin: 0; font-size: 16px; }

.policy-note { padding: 12px 16px; border-radius: 12px; border: 1px solid #bbf7d0; background: #f0fdf4; color: #166534; font-size: 13px; line-height: 1.5; }

.form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; align-items: end; }
.form-stack { display: flex; flex-direction: column; gap: 12px; }
.field { display: flex; flex-direction: column; gap: 6px; font-size: 12px; color: #4b5563; min-width: 0; }
.field input,
.field select,
.field textarea,
.filter-input,
.filter-select {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  font-size: 13px;
  background: #fff;
  color: #111827;
}
.field input,
.field select,
.filter-input,
.filter-select {
  height: 38px;
  line-height: 36px;
  padding: 0 10px;
}
.field select,
.filter-select {
  padding-top: 0;
  padding-bottom: 0;
}
.field textarea {
  padding: 8px 10px;
  line-height: 1.5;
  resize: vertical;
  font-family: inherit;
}
.field input:focus,
.field select:focus,
.field textarea:focus,
.filter-input:focus,
.filter-select:focus { outline: none; border-color: #dc2430; box-shadow: 0 0 0 2px rgba(220, 36, 48, 0.12); }
.field select:disabled { background: #f9fafb; color: #9ca3af; cursor: not-allowed; }
.form-actions { display: flex; align-items: flex-end; min-height: 38px; }
.right-actions { justify-content: flex-end; }

.kpi-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.kpi-card { background: #fff; border: 1px solid #eceef2; border-radius: 14px; padding: 14px 16px; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.kpi-card.kpi-ok { border-color: #bbf7d0; background: #f0fdf4; }
.kpi-card.kpi-info { border-color: #bfdbfe; background: #eff6ff; }
.kpi-card.kpi-accent { border-color: #fecaca; background: #fef2f2; }
.kpi-label { font-size: 12px; color: #6b7280; }
.kpi-value { font-size: 24px; line-height: 1.1; color: #111827; font-variant-numeric: tabular-nums; }

.latest-batch { padding: 12px 14px; border: 1px dashed #fca5a5; border-radius: 12px; background: #fff7f7; }
.latest-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 10px; font-size: 13px; flex-wrap: wrap; }
.code-chips { display: flex; flex-wrap: wrap; gap: 8px; }
.code-chip { border: 1px solid #fecaca; background: #fff; color: #991b1b; border-radius: 8px; padding: 5px 10px; font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; font-weight: 600; cursor: pointer; }
.code-chip:hover { background: #fef2f2; }

.filter-bar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.filter-input { width: 240px; }
.filter-select { width: 126px; }

.table-scroll { width: 100%; overflow-x: auto; }
.data-table { width: 100%; border-collapse: collapse; font-size: 13px; }
.data-table th,
.data-table td { padding: 10px 7px; border-bottom: 1px solid #f1f3f5; vertical-align: middle; text-align: left; white-space: normal; }
.data-table th { font-size: 12px; font-weight: 600; color: #6b7280; background: #fafbfc; white-space: nowrap; }
.data-table th.num, .data-table td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.data-table th.center, .data-table td.center { text-align: center; }
.data-table th.right, .data-table td.right { text-align: right; white-space: nowrap; }
.cell-title { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; color: #111827; flex-wrap: wrap; white-space: normal; }
.cell-sub { font-size: 12px; color: #6b7280; margin-top: 2px; line-height: 1.4; white-space: normal; }
.wrap-cell { max-width: 190px; white-space: normal !important; overflow-wrap: anywhere; word-break: break-word; }
.reply-text { color: #1d4ed8; }
.accent-text { color: #dc2430; font-weight: 600; }

.code-cell { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.mono-code { font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12px; font-weight: 600; color: #111827; background: #f3f4f6; padding: 3px 7px; border-radius: 6px; }
.copy-mini { border: 1px solid #e5e7eb; background: #fff; color: #374151; border-radius: 6px; height: 24px; padding: 0 7px; font-size: 11px; font-weight: 600; cursor: pointer; }
.copy-mini:hover { border-color: #dc2430; color: #dc2430; }

.mode-tag { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 6px; background: #f3f4f6; color: #374151; font-size: 12px; font-weight: 500; white-space: nowrap; }
.rank-pill { display: inline-flex; align-items: center; justify-content: center; min-width: 34px; height: 24px; padding: 0 8px; border-radius: 999px; background: #f3f4f6; color: #4b5563; font-size: 12px; font-weight: 700; font-variant-numeric: tabular-nums; }
.rank-pill.top { background: #fef2f2; color: #dc2430; }

.status-pill { display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.status-pill.ok { background: #ecfdf3; color: #15803d; }
.status-pill.info { background: #eff6ff; color: #1d4ed8; }
.status-pill.warn { background: #fffbeb; color: #b45309; }
.status-pill.muted { background: #f3f4f6; color: #6b7280; }

.row-actions { display: inline-flex; gap: 10px; align-items: center; white-space: nowrap; }
.btn-primary { height: 38px; padding: 0 18px; border: none; border-radius: 9px; background: #dc2430; color: #fff; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-secondary { height: 36px; padding: 0 14px; border: 1px solid #d1d5db; border-radius: 9px; background: #fff; color: #374151; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
.btn-link { border: none; background: transparent; color: #2563eb; cursor: pointer; font-size: 13px; padding: 0; font-weight: 500; white-space: nowrap; }
.btn-link.strong { color: #dc2430; font-weight: 600; }
.btn-link.danger { color: #dc2626; }
.btn-link.muted-link { color: #6b7280; }
.empty-cell { text-align: center !important; color: #9ca3af; padding: 28px 16px !important; }

.edit-backdrop { position: fixed; inset: 0; z-index: 70; background: rgba(15, 23, 42, 0.45); display: flex; align-items: center; justify-content: center; padding: 20px; }
.edit-modal { width: 100%; max-width: 720px; background: #fff; border-radius: 16px; padding: 20px 22px; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.22); max-height: 90vh; overflow-y: auto; }
.edit-modal.modal-narrow { max-width: 520px; }
.edit-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 12px; }
.edit-head h3 { margin: 0; font-size: 17px; }
.modal-summary { margin: 0 0 14px; font-size: 13px; color: #4b5563; line-height: 1.5; }

@media (max-width: 1080px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 640px) {
  .kpi-grid { grid-template-columns: 1fr; }
  .filter-input { width: 100%; }
  .filter-select { width: 100%; }
}
</style>
