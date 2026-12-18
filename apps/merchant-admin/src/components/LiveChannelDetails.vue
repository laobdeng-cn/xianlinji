<script setup lang="ts">
import { liveDate, wechatConnectionLabels, wechatMappingLabels, type LiveDetail } from '../api/live'

defineProps<{ detail: LiveDetail }>()
</script>

<template>
  <section class="channels">
    <h3>视频号入口</h3>
    <dl v-if="detail.wechat_channels" class="identifiers">
      <div><dt>视频号 ID</dt><dd><code>{{ detail.wechat_channels.finder_id }}</code></dd></div>
      <div v-if="detail.wechat_channels.feed_id"><dt>Feed ID</dt><dd><code>{{ detail.wechat_channels.feed_id }}</code></dd></div>
      <div v-if="detail.wechat_channels.nonce_id"><dt>Nonce ID</dt><dd><code>{{ detail.wechat_channels.nonce_id }}</code></dd></div>
    </dl>
    <p v-else class="muted">尚未配置视频号入口。</p>

    <h3>微信小店商品映射</h3>
    <p class="connection-summary">
      <strong>{{ wechatConnectionLabels[detail.wechat_shop_connection.status] }}</strong>
      <span v-if="detail.wechat_shop_connection.shop_name">{{ detail.wechat_shop_connection.shop_name }}</span>
      <span v-if="detail.wechat_shop_connection.checked_at">连接验证 {{ liveDate(detail.wechat_shop_connection.checked_at) }}</span>
    </p>
    <p v-if="!detail.products.length" class="muted">此场次暂无商品。</p>
    <div v-else class="table-scroller">
      <table class="data-table mapping-table">
        <thead><tr><th scope="col">自戎贡耕商品</th><th scope="col">微信小店 AppID</th><th scope="col">商品 ID</th><th scope="col">规格 ID</th><th scope="col">核验结果</th></tr></thead>
        <tbody>
          <tr v-for="product in detail.products" :key="product.id">
            <td><strong>{{ product.name }}</strong><small v-if="!product.available">已停止对消费者展示</small></td>
            <template v-if="product.wechat_shop">
              <td><code>{{ product.wechat_shop.shop_appid }}</code></td>
              <td><code>{{ product.wechat_shop.shop_product_id }}</code></td>
              <td><code>{{ product.wechat_shop.shop_sku_id || '—' }}</code></td>
              <td>
                <span :class="{ warning: product.wechat_shop.verification_status !== 'verified' }">
                  {{ wechatMappingLabels[product.wechat_shop.verification_status] }}
                </span>
                <small v-if="product.wechat_shop.checked_at">{{ liveDate(product.wechat_shop.checked_at) }}</small>
              </td>
            </template>
            <td v-else colspan="4" class="muted">未绑定</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.channels{font-size:13px}
.channels h3{font-size:15px;margin:16px 0 8px}
.identifiers{margin:8px 0}
.identifiers div{display:grid;grid-template-columns:85px minmax(0,1fr);gap:8px;margin:5px 0}
.identifiers dd{margin:0}
.channels code{overflow-wrap:anywhere}
.muted,.mapping-table small{color:var(--muted)}
.mapping-table small{display:block;margin-top:4px}
.mapping-table{min-width:625px}
.connection-summary{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;color:var(--muted)}
.connection-summary strong{color:var(--ink)}
.warning{color:var(--warning)}
</style>
