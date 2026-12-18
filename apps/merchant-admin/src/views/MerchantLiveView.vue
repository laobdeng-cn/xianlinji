<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import ActionConfirmDialog from '../components/ActionConfirmDialog.vue'
import LiveChannelDetails from '../components/LiveChannelDetails.vue'
import LiveReplayEditor from '../components/LiveReplayEditor.vue'
import LiveReplayMetricsPanel from '../components/LiveReplayMetricsPanel.vue'
import LiveSessionTable from '../components/LiveSessionTable.vue'
import LiveShopAttribution from '../components/LiveShopAttribution.vue'
import LiveStudioPanel from '../components/LiveStudioPanel.vue'
import WechatShopBindingDialog from '../components/WechatShopBindingDialog.vue'
import { pushToast } from '../utils/toast'
import { money } from '../api/catalog'
import { merchantApi, type MerchantStore } from '../api/merchant'
import {
  liveDate, livePageSize, liveStatusLabels, liveStreamModeLabels, wechatConnectionLabels, wechatMappingLabels,
  type LiveAction, type LiveDetail, type LiveDraft, type LivePage, type LiveProduct, type LiveStreamMode,
  type LiveSummary, type WechatShopBinding, type WechatShopConnection,
} from '../api/live'

type Selection = LiveProduct & { available: boolean }
type Editor = {
  storeId: string; title: string; description: string; schedule: string; featured: string; products: Selection[]
  streamMode: LiveStreamMode; playbackHlsUrl: string; playbackFlvUrl: string
  finderId: string; feedId: string; nonceId: string
}

const stores = ref<MerchantStore[]>([])
const rows = ref<LivePage<LiveSummary> | null>(null)
const page = ref(1)
const pages = computed(() => Math.max(1, Math.ceil((rows.value?.total || 0) / livePageSize)))
const current = ref<LiveDetail | null>(null)
const form = ref<Editor | null>(null)
const panel = ref<HTMLElement | null>(null)
const confirmDialog = ref<InstanceType<typeof ActionConfirmDialog> | null>(null)
const baseline = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const options = ref<LiveProduct[]>([])
const optionsTotal = ref(0)
const optionPage = ref(1)
const optionSearch = ref('')
const appliedSearch = ref('')
const choice = ref('')
const searching = ref(false)
const bindingProduct = ref<LiveProduct | null>(null)
const shopConnection = ref<WechatShopConnection | null>(null)
const shopBusy = ref(false)
const shopError = ref('')
const canEdit = computed(() => current.value?.status !== 'ended')
const dirty = computed(() => sessionSignature(form.value) !== baseline.value)
const selectedIds = computed(() => new Set(form.value?.products.map(row => row.id)))

function dateInput(value: string | null) {
  return value ? new Date(Date.parse(value) + 8 * 60 * 60 * 1000).toISOString().slice(0, 16) : ''
}

function sessionSignature(editor: Editor | null) {
  return editor ? JSON.stringify({ ...editor, products: editor.products.map(product => product.id) }) : ''
}

function applyForm(detail: LiveDetail | null) {
  current.value = detail
  shopError.value = ''
  shopConnection.value = detail?.wechat_shop_connection ?? null
  form.value = {
    storeId: detail?.store_id || stores.value[0]?.id || '', title: detail?.title ?? '',
    description: detail?.description ?? '', schedule: dateInput(detail?.scheduled_at ?? null),
    featured: detail?.featured_product_id ?? '', products: detail ? [...detail.products] : [],
    streamMode: detail?.stream_mode ?? (detail?.wechat_channels ? 'wechat_channels' : 'self_hosted'),
    playbackHlsUrl: detail?.playback_hls_url ?? '',
    playbackFlvUrl: detail?.playback_flv_url ?? '',
    finderId: detail?.wechat_channels?.finder_id ?? '', feedId: detail?.wechat_channels?.feed_id ?? '',
    nonceId: detail?.wechat_channels?.nonce_id ?? '',
  }
  baseline.value = sessionSignature(form.value)
}

function fail(reason: unknown) {
  error.value = reason instanceof Error ? reason.message : '直播场次暂不可用，请稍后重试'
}

async function refresh(next = page.value) {
  rows.value = await merchantApi.liveSessions(next)
  page.value = next
}

async function list(next = page.value) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    if (!stores.value.length) stores.value = (await merchantApi.me()).stores
    await refresh(next)
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

async function loadProducts(next = 1, search = appliedSearch.value) {
  const storeId = form.value?.storeId
  if (searching.value || !storeId || !canEdit.value) return
  searching.value = true
  choice.value = ''
  try {
    const result = await merchantApi.liveProducts(storeId, next, search)
    options.value = result.items
    optionsTotal.value = result.total
    optionPage.value = next
    appliedSearch.value = search
  } catch (reason) {
    fail(reason)
  } finally {
    searching.value = false
  }
}

async function open(id?: string) {
  if (busy.value || searching.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    applyForm(id ? await merchantApi.liveDetail(id) : null)
    options.value = []
    optionsTotal.value = 0
    optionSearch.value = ''
    appliedSearch.value = ''
    await nextTick()
    panel.value?.scrollIntoView({ block: 'start', behavior: 'smooth' })
    await Promise.all([loadProducts(), ...(id ? [] : [refreshShop()])])
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

function changeStore() {
  if (!form.value) return
  form.value.products = []
  form.value.featured = ''
  options.value = []
  shopConnection.value = null
  void loadProducts(1, '')
  void refreshShop()
}

function addProduct() {
  const editor = form.value
  const product = options.value.find(item => item.id === choice.value)
  if (!editor || !product || selectedIds.value.has(product.id) || editor.products.length >= 50) return
  editor.products.push({ ...product, available: true })
  choice.value = ''
}

function removeProduct(id: string) {
  const editor = form.value
  if (!editor) return
  editor.products = editor.products.filter(product => product.id !== id)
  if (editor.featured === id) editor.featured = ''
}

function move(index: number, delta: number) {
  const products = form.value?.products
  const target = index + delta
  if (!products || !products[index] || !products[target]) return
  const item = products[index]
  products[index] = products[target]
  products[target] = item
}

async function save() {
  const editor = form.value
  if (!editor || busy.value || searching.value) return
  error.value = ''
  notice.value = ''
  busy.value = true
  try {
    const body: LiveDraft = {
      store_id: editor.storeId, title: editor.title, description: editor.description,
      scheduled_at: editor.schedule ? new Date(editor.schedule + '+08:00').toISOString() : null,
      product_ids: editor.products.map(product => product.id), featured_product_id: editor.featured || null,
      stream_mode: editor.streamMode,
      playback_hls_url: editor.playbackHlsUrl || null,
      playback_flv_url: editor.playbackFlvUrl || null,
      wechat_channels: editor.finderId || editor.feedId || editor.nonceId
        ? { finder_id: editor.finderId, feed_id: editor.feedId || null, nonce_id: editor.nonceId || null }
        : null,
    }
    applyForm(await merchantApi.saveLive(body, current.value?.id))
    notice.value = '直播场次已保存。'
    pushToast(notice.value, 'success')
    await refresh(1)
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

async function refreshShop(method: 'GET' | 'PUT' | 'DELETE' = 'GET') {
  const storeId = form.value?.storeId
  if (!storeId || shopBusy.value) return
  shopBusy.value = true
  shopError.value = ''
  try {
    const previous = shopConnection.value
    const connection = await merchantApi.wechatShopConnection(storeId, method)
    if (!form.value || form.value.storeId !== storeId) return
    shopConnection.value = connection
    if (previous && (previous.status !== connection.status || previous.shop_appid !== connection.shop_appid)) {
      const state = connection.status
      for (const item of [...form.value.products, ...options.value]) {
        const binding = item.wechat_shop
        if (!binding) continue
        if (state === 'connected') {
          binding.verification_status = binding.shop_appid === connection.shop_appid ? 'unchecked' : 'shop_mismatch'
        } else {
          binding.verification_status = state === 'not_configured' || state === 'not_connected'
            ? 'authorization_required' : state
        }
      }
    }
  } catch (reason) {
    shopError.value = reason instanceof Error ? reason.message : '暂时无法读取微信小店连接'
  } finally {
    shopBusy.value = false
  }
}

function bindingUpdated(saved: WechatShopBinding | null) {
  const id = bindingProduct.value?.id
  for (const item of [...(form.value?.products ?? []), ...options.value]) {
    if (item.id === id) item.wechat_shop = saved
  }
  notice.value = saved ? '小店映射 · ' + wechatMappingLabels[saved.verification_status] : '已解除微信小店商品绑定。'
  void refreshShop()
}

async function attributionUpdated(updated: LiveDetail) {
  current.value = updated
  notice.value = updated.wechat_shop_attribution ? '已保存微信直播归因关联。' : '已解除微信直播归因关联。'
  await list()
}

async function transition(action: LiveAction) {
  if (!current.value || busy.value || dirty.value) return
  if (action === 'end') {
    const ok = await confirmDialog.value?.ask({
      title: '结束当前直播场次',
      description: '结束后该场次将立即从进行中列表移除并停止观众端互动。确定结束场次？',
      action: '确定结束',
      destructive: true,
    })
    if (!ok) return
  }
  error.value = ''
  notice.value = ''
  busy.value = true
  try {
    const updated = await merchantApi.liveAction(current.value.id, action)
    applyForm(updated)
    notice.value = '场次状态已更新 · ' + liveStatusLabels[updated.status]
    pushToast(notice.value, 'success')
    await refresh()
  } catch (reason) {
    fail(reason)
  } finally {
    busy.value = false
  }
}

const route = useRoute()
onMounted(async () => {
  await list()
  if (typeof route.query.session === 'string') await open(route.query.session)
})
</script>

<template>
  <div class="page-flow">
    <ActionConfirmDialog ref="confirmDialog" />
    <header class="page-heading">
      <div><h1>直播带货</h1><p>管理直播场次、视频号入口和商品选品。</p></div>
      <div class="compare-actions">
        <RouterLink class="text-link" to="/live/shop-comparison">跨场次对比</RouterLink>
        <button type="button" class="primary-button" :disabled="busy || searching || !stores.length" @click="open()">新建场次</button>
      </div>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="live-notice" role="status">{{ notice }}</p>
    <WechatShopBindingDialog v-if="bindingProduct && form" :store-id="form.storeId" :product="bindingProduct" :connection="shopConnection"
      @close="bindingProduct = null" @updated="bindingUpdated" @refresh-connection="refreshShop()" />
    <div class="live-workspace" :class="{ 'live-workspace--editing': form }">
    <section class="panel live-session-list">
      <header class="editor-heading table-heading"><h2>场次列表</h2><button class="outline-button" type="button" :disabled="busy" @click="list()">刷新</button></header>
      <LiveSessionTable :items="rows?.items || []" :busy="busy || searching" merchant @select="open" />
      <footer v-if="pages > 1" class="editor-actions table-footer">
        <button class="outline-button" type="button" :disabled="busy || page <= 1" @click="list(page - 1)">上一页</button>
        <span>{{ page }} / {{ pages }}</span>
        <button class="outline-button" type="button" :disabled="busy || page >= pages" @click="list(page + 1)">下一页</button>
      </footer>
    </section>
    <section class="panel live-panel" ref="panel" v-if="form">
      <header class="editor-heading">
        <div><h2>{{ current?.title || '新建直播场次' }}</h2><small>{{ current ? liveStatusLabels[current.status] : '草稿设置' }}</small></div>
        <button type="button" class="outline-button" :disabled="busy || searching || shopBusy" @click="form = null">关闭</button>
      </header>
      <LiveStudioPanel
        v-if="current && current.status !== 'ended'"
        :key="'studio-' + current.id"
        :detail="current"
        @featured-changed="(pid) => { if (form) { form.featured = pid || ''; baseline = sessionSignature(form) } }"
      />
      <form v-if="canEdit" @submit.prevent="save">
        <fieldset :disabled="busy">
          <div class="form-grid">
            <label>店铺
              <select v-model="form.storeId" required :disabled="!!current || searching || shopBusy" @change="changeStore">
                <option v-for="store in stores" :key="store.id" :value="store.id">{{ store.name }}</option>
              </select>
            </label>
            <label>场次标题 <input v-model.trim="form.title" required maxlength="100" /></label>
            <label>预告开播时间（北京时间） <input v-model="form.schedule" type="datetime-local" /></label>
          </div>
          <label class="description">场次介绍 <textarea v-model.trim="form.description" rows="2" maxlength="1200" /></label>
          <section class="channel-settings">
            <h3>直播流模式（双模式兼容）</h3>
            <div class="form-grid">
              <label>推拉流模式
                <select v-model="form.streamMode">
                  <option v-for="(label, mode) in liveStreamModeLabels" :key="mode" :value="mode">{{ label }}</option>
                </select>
              </label>
              <label v-if="form.streamMode === 'cloud_cdn'">
                云直播 HLS 拉流地址（.m3u8）
                <input v-model.trim="form.playbackHlsUrl" maxlength="512" placeholder="https://live-cdn.example.com/live/xxx.m3u8" />
              </label>
              <label v-if="form.streamMode === 'cloud_cdn'">
                云直播 FLV 地址（选填）
                <input v-model.trim="form.playbackFlvUrl" maxlength="512" placeholder="https://live-cdn.example.com/live/xxx.flv" />
              </label>
            </div>
            <p v-if="form.streamMode === 'self_hosted'" class="channel-hint">
              本地 / H5 阶段自动分配 MediaMTX 推流密钥与低延迟 HLS 播放流；未来正式上线时只需切换为「云直播 CDN」或「微信视频号」，场次、商品、弹幕、发券与归因无需改动。
            </p>
            <p v-else-if="form.streamMode === 'cloud_cdn'" class="channel-hint">
              适用于正式上线对接腾讯云直播 CSS / 阿里云直播等标准 CDN 拉流地址，观众端沉浸式直播间与互动功能全部保持一致。
            </p>
          </section>
          <section v-if="form.streamMode === 'wechat_channels' || form.finderId" class="channel-settings">
            <h3>视频号入口</h3>
            <label>视频号 ID <input v-model.trim="form.finderId" maxlength="64" placeholder="以 sph 开头" /></label>
            <p class="channel-hint">在视频号助手查找视频号 ID。实际开播后，在这里开始场次。</p>
            <details :open="!!form.feedId || !!form.nonceId">
              <summary>指定直播标识（选填）</summary>
              <div class="form-grid channel-context">
                <label>Feed ID <input v-model.trim="form.feedId" maxlength="256" /></label>
                <label>Nonce ID <input v-model.trim="form.nonceId" maxlength="256" /></label>
              </div>
              <p class="channel-hint">两项需要同时填写。只填视频号 ID 时，入口打开该视频号当前直播。</p>
            </details>
          </section>
          <section class="shop-connection" aria-label="微信小店连接">
            <div class="connection-copy">
              <h3>微信小店连接</h3>
              <p v-if="shopConnection" :class="{ 'shop-warning': shopConnection.status !== 'connected' }">
                <strong>{{ wechatConnectionLabels[shopConnection.status] }}</strong>
                <template v-if="shopConnection.shop_name"> · {{ shopConnection.shop_name }}</template>
                <code v-if="shopConnection.shop_appid">{{ shopConnection.shop_appid }}</code>
              </p>
              <p v-else>{{ shopBusy ? '正在读取连接…' : '暂未读取连接' }}</p>
              <p v-if="shopConnection?.status === 'not_configured'" class="channel-hint">联系平台为本店配置微信小店接入。</p>
              <p v-if="shopConnection?.checked_at" class="channel-hint">最近验证 {{ liveDate(shopConnection.checked_at) }}</p>
              <p v-if="shopError" class="shop-warning" role="alert">{{ shopError }}</p>
            </div>
            <div class="editor-actions">
              <button v-if="!shopConnection" type="button" class="outline-button" :disabled="shopBusy" @click="refreshShop()">刷新连接状态</button>
              <button v-if="shopConnection?.shop_appid" type="button" class="outline-button" :disabled="shopBusy" @click="refreshShop('PUT')">
                {{ shopBusy ? '正在验证…' : shopConnection.status === 'connected' ? '重新验证连接' : '验证连接' }}
              </button>
              <button v-if="shopConnection?.status === 'connected'" type="button" class="outline-button"
                :disabled="shopBusy" @click="refreshShop('DELETE')">停用连接</button>
            </div>
          </section>
          <h3>直播商品</h3>
          <div class="product-picker">
            <label>搜索本店在售商品 <input v-model.trim="optionSearch" maxlength="80" @keydown.enter.prevent="loadProducts(1, optionSearch)" /></label>
            <button type="button" class="outline-button" :disabled="searching" @click="loadProducts(1, optionSearch)">搜索商品</button>
            <label>选择商品
              <select v-model="choice" :disabled="searching">
                <option value="">{{ searching ? '商品读取中…' : options.length ? '请选择商品' : '暂无可选商品' }}</option>
                <option v-for="product in options" :key="product.id" :disabled="selectedIds.has(product.id)" :value="product.id">
                  {{ product.name }} · {{ money(product.price) }} · 库存 {{ product.stock_quantity }}
                </option>
              </select>
            </label>
            <button type="button" class="outline-button" :disabled="searching || !choice || form.products.length >= 50" @click="addProduct">添加商品</button>
          </div>
          <div v-if="optionsTotal > livePageSize" class="picker-pages">
            <button type="button" class="outline-button" :disabled="searching || optionPage <= 1" @click="loadProducts(optionPage - 1)">上一组商品</button>
            <button type="button" class="outline-button" :disabled="searching || optionPage * livePageSize >= optionsTotal" @click="loadProducts(optionPage + 1)">下一组商品</button>
          </div>
          <ol class="selected-products">
            <li v-for="(product, index) in form.products" :key="product.id">
              <div class="product-names">
                <strong>{{ product.name }}<small v-if="!product.available">当前不可售</small></strong>
                <span v-if="product.wechat_shop" class="binding-badge" :class="{ 'shop-warning': product.wechat_shop.verification_status !== 'verified' }">
                  {{ wechatMappingLabels[product.wechat_shop.verification_status] }}
                  <template v-if="product.wechat_shop.checked_at"> · {{ liveDate(product.wechat_shop.checked_at) }}</template>
                </span>
              </div>
              <button type="button" class="outline-button" :disabled="shopBusy || (!product.wechat_shop && shopConnection?.status !== 'connected')"
                @click="bindingProduct = product">
                {{ product.wechat_shop ? '编辑小店绑定' : '绑定微信小店' }}
              </button>
              <label class="feature"><input v-model="form.featured" type="radio" :value="product.id" /> 主推</label>
              <button type="button" class="outline-button" :disabled="index === 0" @click="move(index, -1)" :aria-label="product.name + '上移'">上移</button>
              <button type="button" class="outline-button" :disabled="index === form.products.length - 1" @click="move(index, 1)" :aria-label="product.name + '下移'">下移</button>
              <button type="button" class="outline-button" @click="removeProduct(product.id)">移除</button>
            </li>
          </ol>
          <div class="editor-actions">
            <button v-if="form.featured" class="outline-button" type="button" @click="form.featured = ''">取消主推</button>
            <button type="submit" class="primary-button" :disabled="busy || searching || !form.storeId || !form.title || (!!current && !dirty)">保存场次</button>
          </div>
        </fieldset>
      </form>
      <LiveChannelDetails v-else-if="current" :detail="current" />
      <LiveReplayEditor v-if="current?.status === 'ended'" :key="current.id" :session-id="current.id" />
      <LiveReplayMetricsPanel v-if="current?.status === 'ended'" :key="'metrics-' + current.id" :session-id="current.id" />
      <LiveShopAttribution v-if="current" :key="current.id" :detail="current" merchant
        :connected="shopConnection?.status === 'connected'" :disabled="busy || shopBusy" @updated="attributionUpdated" />
      <div v-if="current" class="editor-actions state-actions">
        <button v-if="current.status === 'draft'" type="button" class="outline-button" :disabled="busy || dirty" @click="transition('publish')">发布预告</button>
        <button v-if="current.status === 'scheduled'" type="button" class="outline-button" :disabled="busy || dirty" @click="transition('unpublish')">撤回预告</button>
        <button v-if="current.status === 'draft' || current.status === 'scheduled'" type="button" class="primary-button" :disabled="busy || dirty" @click="transition('start')">开始场次</button>
        <button v-if="current.status === 'live'" type="button" class="outline-button" :disabled="busy || dirty" @click="transition('end')">结束场次</button>
        <RouterLink class="text-link" :to="{ path: '/orders', query: { live: current.id } }">查看场次订单</RouterLink>
      </div>
    </section>
    </div>
  </div>
</template>

<style scoped>
.live-workspace { display:grid; grid-template-columns:minmax(0,1fr); align-items:start; gap:14px; }
.live-workspace > section { min-width:0; }
.live-workspace--editing { grid-template-columns:minmax(0,1.2fr) minmax(360px,1fr); }
.live-workspace .table-heading,.live-panel .editor-heading { padding:12px 15px; background:#f8f8fa; border-bottom:1px solid #ececf1; }
.live-panel .editor-heading { margin:-20px -20px 16px; border-radius:10px 10px 0 0; }
@media(max-width:1100px) {
  .live-workspace--editing { grid-template-columns:minmax(0,1fr); }
  .live-panel { grid-row:1; }
}

.compare-actions { display:flex; align-items:center; flex-wrap:wrap; gap:12px; }
.live-panel { padding:20px; scroll-margin-top:80px; }
.editor-heading,.editor-actions,.product-picker,.picker-pages { display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
.editor-heading { justify-content:space-between; margin-bottom:16px; }
.editor-heading h2 { font-size:18px; margin:0; }
.editor-heading small { color:var(--muted); display:block; margin-top:4px; }
.live-panel fieldset { border:0; padding:0; margin:0; min-width:0; }
.live-panel label { display:grid; gap:6px; font-size:13px; }
.form-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,180px),1fr)); gap:14px; }
.live-panel input:not([type="radio"]),.live-panel select,.live-panel textarea { min-width:0; color:var(--ink); font:inherit; border:1px solid var(--border); border-radius:8px; padding:8px 10px; background:#fff; }
.live-panel .description { margin-top:15px; }
.live-panel h3 { font-size:15px; margin:16px 0 11px; }
.product-picker { align-items:end; }.picker-pages { margin-top:8px; }
.selected-products { padding-left:23px; }
.selected-products li { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:9px 0; padding:7px 0; border-bottom:1px solid var(--border); }
.product-names { flex:1; min-width:110px; }.selected-products small { color:var(--warning); margin-left:8px; }
.selected-products .feature { display:flex; align-items:center; }
.selected-products button { padding:5px 9px; }
.state-actions { border-top:1px solid var(--border); margin-top:14px; padding-top:14px; }
.live-notice,.binding-badge { color:var(--success); }
.binding-badge { display:block; font-size:12px; margin-top:3px; }
.channel-settings { margin-top:16px; padding:0 0 12px; border-bottom:1px solid var(--border); }
.channel-settings>label { max-width:425px; }
.channel-settings summary,.channel-hint { font-size:13px; color:var(--muted); }
.channel-context { margin-top:10px; }
.shop-connection { display:flex; justify-content:space-between; align-items:center; gap:14px; flex-wrap:wrap;
  margin-top:14px; padding:12px 14px; border:1px solid var(--border); border-radius:10px; }
.shop-connection h3 { margin:0 0 5px; }
.connection-copy p { margin:3px 0; font-size:13px; }
.connection-copy code { margin-left:9px; color:var(--muted); overflow-wrap:anywhere; }
.shop-warning { color:var(--warning); }
.table-heading,.table-footer { padding:14px 16px; margin:0; }.table-footer { justify-content:flex-end; }
</style>
