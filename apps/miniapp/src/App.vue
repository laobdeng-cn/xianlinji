<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
onLaunch(() => { console.info('鲜邻集消费者端已启动') })
</script>
<style>
page { background:#f4f6f1; color:#203328; font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif; }
view,text,image { box-sizing:border-box; }
button::after { border:none; }
.page-root { min-height:100vh; padding:22rpx 24rpx calc(124rpx + env(safe-area-inset-bottom)); box-sizing:border-box; }
.page-title { font-weight:800; color:#163c2c; font-size:42rpx; }
.muted { color:#607266; font-size:23rpx; }
.section-header { display:flex; align-items:center; justify-content:space-between; margin:24rpx 1rpx 14rpx; }
.section-name { color:#203328; font-size:32rpx; font-weight:800; }
.section-more { color:#3d6650; font-size:22rpx; padding:10rpx 0 10rpx 10rpx; }
.surface { background:#fff; border:1rpx solid #e0e8df; border-radius:18rpx; }
.empty-panel { padding:70rpx 28rpx; text-align:center; background:#fff; border-radius:24rpx; }
.empty-icon { display:block; font-size:70rpx; margin-bottom:18rpx; }
.empty-title { display:block; color:#24412f; font-size:29rpx; font-weight:700; }
.empty-note { display:block; color:#87978a; font-size:23rpx; margin-top:10rpx; line-height:1.6; }
.primary-button { border:none; border-radius:18rpx; background:#146444; color:#fff; font-size:28rpx; font-weight:700; height:82rpx; line-height:82rpx; text-align:center; }
.ghost-button { border:1rpx solid #a8d3b6; border-radius:30rpx; color:#0c7a3a; background:#fff; height:82rpx; line-height:80rpx; font-size:28rpx; font-weight:700; }
.status-line { display:block; font-size:22rpx; color:#6d856f; padding:28rpx 8rpx; text-align:center; }
.skeleton { background:linear-gradient(90deg,#edf2e9 25%,#f6f8f4 50%,#edf2e9 75%); border-radius:20rpx; height:180rpx; margin:20rpx 0; }
</style>
