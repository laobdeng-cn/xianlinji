<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { affiliatePageSize, type AffiliateLedger as Ledger, type AffiliatePage, type AffiliateProduct } from '../api/affiliate'
import { merchantApi } from '../api/merchant'
import { money } from '../api/catalog'
import AffiliateLedger from '../components/AffiliateLedger.vue'

const tab = ref<'products' | 'ledger'>('products')
const page = ref(1)
const products = ref<AffiliatePage<AffiliateProduct> | null>(null)
const ledger = ref<Ledger | null>(null)
const drafts = ref<Record<string, string>>({})
const busy = ref(false)
const saving = ref('')
const error = ref('')
const notice = ref('')
const total = computed(() => (tab.value === 'products' ? products.value?.total : ledger.value?.total) ?? 0)
const pages = computed(() => Math.max(1, Math.ceil(total.value / affiliatePageSize)))

async function load(next = page.value) {
  if (busy.value || saving.value) return
  busy.value = true
  error.value = ''
  try {
    if (tab.value === 'products') {
      const result = await merchantApi.affiliateProducts(next)
      products.value = result
      drafts.value = Object.fromEntries(result.items.map(item => [item.product_id, String(item.rate_bps / 100)]))
    } else {
      ledger.value = await merchantApi.affiliateLedger(next)
    }
    page.value = next
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '读取推广数据失败'
  } finally {
    busy.value = false
  }
}

function changeTab(value: typeof tab.value) {
  if (value === tab.value || busy.value || saving.value) return
  tab.value = value
  notice.value = ''
  void load(1)
}

async function save(item: AffiliateProduct) {
  const value = drafts.value[item.product_id]?.trim() || ''
  const rate = Math.round(Number(value) * 100)
  error.value = ''
  notice.value = ''
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(value) || !Number.isFinite(rate) || rate > 10000) {
    error.value = '佣金率请输入 0 至 100 之间的百分比，最多两位小数。'
    return
  }
  if (busy.value || saving.value) return
  saving.value = item.product_id
  try {
    const result = await merchantApi.saveAffiliateRate(item.product_id, rate)
    item.rate_bps = result.rate_bps
    drafts.value[item.product_id] = String(result.rate_bps / 100)
    notice.value = rate ? '已保存商品佣金率。' : '已停止该商品的推广归因。'
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '保存佣金率失败'
  } finally {
    saving.value = ''
  }
}

onMounted(() => load())
</script>

<template>
  <div class="page-flow">
    <header class="page-heading">
      <div><h1>商品推广</h1><p>按商品设置佣金率，查看本店支付入账与退款冲回</p></div>
      <button type="button" class="outline-button" :disabled="busy || !!saving" @click="load()">刷新</button>
    </header>
    <p v-if="error" class="alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="promotion-notice" role="status">{{ notice }}</p>
    <div class="affiliate-layout">
    <section class="panel affiliate-main">
      <div class="affiliate-toolbar">
        <button type="button" class="outline-button" :aria-pressed="tab === 'products'" @click="changeTab('products')">佣金设置</button>
        <button type="button" class="outline-button" :aria-pressed="tab === 'ledger'" @click="changeTab('ledger')">佣金流水</button>
      </div>
      <template v-if="tab === 'products'">

        <div class="table-scroller">
          <table class="data-table rates-table">
            <thead><tr><th>商品 / 店铺</th><th>售价</th><th>当前佣金率</th><th>调整比例</th></tr></thead>
            <tbody>
              <tr v-if="!products?.items.length"><td colspan="4" class="table-empty">{{ busy ? '正在读取商品…' : '暂无商品' }}</td></tr>
              <tr v-for="row in products?.items" :key="row.product_id">
                <td><strong>{{ row.name }}</strong><small>{{ row.store_name }} · {{ row.status === 'on_sale' && row.review_status === 'approved' ? '已上架' : '待满足上架条件' }}</small></td>
                <td>{{ money(row.price) }}</td><td>{{ row.rate_bps ? row.rate_bps / 100 + '%' : '未开启' }}</td>
                <td><form class="rate-form" @submit.prevent="save(row)">
                  <input v-model="drafts[row.product_id]" :aria-label="row.name + '佣金率'" inputmode="decimal" maxlength="6" :disabled="busy || !!saving" /> <span>%</span>
                  <button type="submit" class="outline-button" :disabled="busy || !!saving">{{ saving === row.product_id ? '保存中…' : '保存' }}</button>
                </form></td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
      <AffiliateLedger v-else :ledger="ledger" :busy="busy" merchant />
      <footer class="affiliate-toolbar page-tools" v-if="total > affiliatePageSize">
        <span>共 {{ total }} 条</span><div>
          <button type="button" class="outline-button" :disabled="busy || !!saving || page <= 1" @click="load(page - 1)">上一页</button>
          <span> {{ page }} / {{ pages }} </span>
          <button type="button" class="outline-button" :disabled="busy || !!saving || page >= pages" @click="load(page + 1)">下一页</button>
        </div>
      </footer>
    </section>
    <aside class="panel commission-guide" aria-label="佣金设置说明">
      <div class="panel-header"><h3>推广规则</h3></div>
      <dl>
        <div><dt>可推广范围</dt><dd>已通过审核并上架的商品</dd></div>
        <div><dt>佣金计费</dt><dd>按商品金额与设置的比例计算</dd></div>
        <div><dt>暂停推广</dt><dd>佣金率设为 0%</dd></div>
      </dl>
      <button type="button" class="outline-button" @click="changeTab('ledger')">查看佣金流水</button>
    </aside>
    </div>
  </div>
</template>

<style scoped>
.affiliate-layout { display:grid; grid-template-columns:minmax(0,2.3fr) minmax(230px,1fr); align-items:start; gap:14px; }
.affiliate-main { min-width:0; }
.commission-guide { padding:0 13px 13px; }
.commission-guide .panel-header { padding-inline:0; border-bottom:1px solid var(--border); }
.commission-guide dl div { margin:12px 0; }
.commission-guide dt { color:#dc2430; font-weight:700; }
.commission-guide dd { margin:4px 0 0; color:var(--muted); font-size:13px; }
@media(max-width:900px) { .affiliate-layout { grid-template-columns:minmax(0,1fr); } }

.affiliate-toolbar,.rate-form { display:flex; align-items:center; gap:9px; }
.affiliate-toolbar { padding:16px 18px; flex-wrap:wrap; }
.affiliate-toolbar button[aria-pressed="true"] { background:var(--brand-soft); color:var(--brand); border-color:var(--brand-border); }
.affiliate-hint,.promotion-notice { padding:0 18px; color:var(--muted); font-size:13px; }
.promotion-notice { color:var(--success); }
.rates-table { min-width:630px; }
.rates-table small { display:block; color:var(--muted); margin-top:4px; }
.rate-form input { width:85px; border:1px solid var(--border); border-radius:8px; padding:8px; color:var(--ink); }
.page-tools { justify-content:space-between; border-top:1px solid var(--border); color:var(--muted); }
</style>
