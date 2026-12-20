<script setup lang="ts">
import type { LiveDetail } from '../api/live'

defineProps<{ detail: LiveDetail }>()

const modeLabels: Record<string, string> = {
  self_hosted: '自有推流（RTMP / HLS）',
  cloud_cdn: '云直播 CDN 推拉流',
  wechat_channels: '微信视频号直播',
}
</script>

<template>
  <section class="channels">
    <h3>直播通道与推流方式</h3>
    <dl class="identifiers">
      <div><dt>推流模式</dt><dd><strong>{{ modeLabels[detail.stream_mode || 'self_hosted'] || detail.stream_mode || '自有推流' }}</strong></dd></div>
      <div v-if="detail.playback_hls_url"><dt>HLS 播放地址</dt><dd><code>{{ detail.playback_hls_url }}</code></dd></div>
    </dl>
    <template v-if="detail.wechat_channels">
      <h3>视频号入口</h3>
      <dl class="identifiers">
        <div><dt>视频号 ID</dt><dd><code>{{ detail.wechat_channels.finder_id }}</code></dd></div>
        <div v-if="detail.wechat_channels.feed_id"><dt>Feed ID</dt><dd><code>{{ detail.wechat_channels.feed_id }}</code></dd></div>
        <div v-if="detail.wechat_channels.nonce_id"><dt>Nonce ID</dt><dd><code>{{ detail.wechat_channels.nonce_id }}</code></dd></div>
      </dl>
    </template>
    <p v-else-if="detail.stream_mode === 'wechat_channels'" class="muted">尚未配置视频号入口。</p>

    <h3>场次商品</h3>
    <p v-if="!detail.products.length" class="muted">此场次暂无商品。</p>
    <ul v-else class="session-products">
      <li v-for="product in detail.products" :key="product.id">
        <strong>{{ product.name }}</strong>
        <span class="muted">库存 {{ product.stock_quantity }}<template v-if="!product.available"> · 当前不可售</template></span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.channels{font-size:13px}
.channels h3{font-size:15px;margin:16px 0 8px}
.identifiers{margin:8px 0}
.identifiers div{display:grid;grid-template-columns:85px minmax(0,1fr);gap:8px;margin:5px 0}
.identifiers dd{margin:0}
.channels code{overflow-wrap:anywhere}
.muted{color:var(--muted)}
.session-products{list-style:none;margin:0;padding:0;display:grid;gap:6px}
.session-products li{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:#fafafa}
</style>
