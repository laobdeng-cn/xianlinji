<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { capturePendingInvite } from '@/services/membership'

onLaunch((options) => {
  const rawInvite = typeof options?.query?.invite === 'string' ? options.query.invite : ''
  capturePendingInvite(rawInvite)
  console.info('自戎贡耕私域会员端已启动')
})
</script>
<style>
page {
  --ui-bg: #f6f3ec;
  --ui-surface: #ffffff;
  --ui-text: #1c1917;
  --ui-muted: #57534e;
  --ui-line: #e7e1d6;
  --ui-brand: #c8232c;
  --ui-brand-soft: #fef2f2;
  --ui-purchase: #c8232c;
  --ui-green: #234b36;
  --ui-green-soft: #edf5f0;
  --ui-gold: #b68232;
  --ui-gold-soft: #fdf6e7;
  --ui-radius-sm: 10px;
  --ui-radius: 12px;
  --ui-radius-lg: 16px;
  background: var(--ui-bg);
  color: var(--ui-text);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
}
view,text,image { box-sizing: border-box; }
button::after { border: none; }
.page-root { min-height: 100vh; padding: 22rpx 24rpx calc(124rpx + env(safe-area-inset-bottom)); box-sizing: border-box; background: var(--ui-bg, #f5f5f7); color: var(--ui-text, #18181b); }
.page-title { font-weight: 800; color: var(--ui-text, #18181b); font-size: 42rpx; }
.muted { color: var(--ui-muted, #6b7280); font-size: 23rpx; }
.section-header { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; margin: 26rpx 1rpx 16rpx; }
.section-name { color: var(--ui-text, #18181b); font-size: 33rpx; font-weight: 800; }
.section-more { display: inline-flex; align-items: center; min-height: 44px; color: var(--ui-brand, #dc2430); font-size: 23rpx; padding: 0 0 0 10rpx; }
.surface { background: var(--ui-surface, #ffffff); border: 1px solid var(--ui-line, #ececf0); border-radius: var(--ui-radius-lg, 14px); }
.empty-panel { padding: 59rpx 26rpx; text-align: center; background: var(--ui-surface, #ffffff); border: 1px dashed var(--ui-line, #ececf0); border-radius: var(--ui-radius-lg, 14px); }
.empty-icon { display: block; font-size: 70rpx; margin-bottom: 18rpx; }
.empty-title { display: block; color: var(--ui-text, #18181b); font-size: 29rpx; font-weight: 700; }
.empty-note { display: block; color: var(--ui-muted, #6b7280); font-size: 23rpx; margin-top: 10rpx; line-height: 1.6; }
.primary-button { border: none; border-radius: var(--ui-radius, 10px); background: var(--ui-brand, #dc2430); color: #ffffff; font-size: 28rpx; font-weight: 700; min-height: 44px; height: 88rpx; line-height: 88rpx; text-align: center; }
.ghost-button { border: 1px solid var(--ui-line, #ececf0); border-radius: var(--ui-radius, 10px); color: var(--ui-brand, #dc2430); background: var(--ui-surface, #ffffff); min-height: 44px; height: 88rpx; line-height: 86rpx; font-size: 28rpx; font-weight: 700; }
.status-line { display: block; font-size: 22rpx; color: var(--ui-muted, #6b7280); padding: 28rpx 8rpx; text-align: center; }
@keyframes ui-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
.skeleton {
  background: linear-gradient(90deg, #ececf0 25%, #f7f7f9 50%, #ececf0 75%);
  background-size: 200% 100%;
  animation: ui-shimmer 1.4s ease-in-out infinite;
  border-radius: var(--ui-radius, 10px);
  height: 180rpx;
  margin: 20rpx 0;
}
.shopping-page { background: var(--ui-bg, #f5f5f7); color: var(--ui-text, #18181b); padding-inline: 19rpx; }
.purchase-heading { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; padding: 12rpx 19rpx; margin-bottom: 17rpx; min-height: 44px; border: 1px solid var(--ui-line, #ececf0); border-radius: var(--ui-radius, 10px); background: var(--ui-surface, #ffffff); }
.purchase-title { color: var(--ui-text, #18181b); font-size: 30rpx; font-weight: 800; line-height: 1.2; }
.shopping-card { background: var(--ui-surface, #ffffff); border: 1px solid var(--ui-line, #ececf0); border-radius: var(--ui-radius-lg, 14px); box-shadow: none; }
.purchase-button { border: 0; background: var(--ui-purchase, #dc2430); color: #ffffff; border-radius: var(--ui-radius, 10px); font-size: 27rpx; font-weight: 700; min-height: 44px; line-height: 44px; padding: 0 16px; text-align: center; }
.purchase-button[disabled] { background: #e5e7eb; color: var(--ui-muted, #6b7280); }
.purchase-amount { color: var(--ui-purchase, #dc2430); font-weight: 800; font-variant-numeric: tabular-nums; }
.market-subpage { min-height: 100vh; background: var(--ui-bg, #f5f5f7); color: var(--ui-text, #18181b); }
.market-address-page { padding: 22rpx 25rpx 0; }
.market-action { display: flex; align-items: center; justify-content: center; gap: 12rpx; width: 100%; min-height: 44px; margin: 0; padding: 0 24rpx; border: 0; border-radius: var(--ui-radius, 10px); background: var(--ui-brand, #dc2430); color: #ffffff; font-size: 29rpx; font-weight: 700; line-height: 1.25; }
.market-action::after { border: 0; }
.market-action[disabled] { background: #e5e7eb; color: var(--ui-muted, #6b7280); }
.market-footer { position: fixed; z-index: 10; right: 0; bottom: 0; left: 0; max-width: var(--ui-max-width, 760px); margin-inline: auto; padding: 16rpx 25rpx calc(14rpx + env(safe-area-inset-bottom)); border-top: 1px solid var(--ui-line, #ececf0); background: var(--ui-surface, #ffffff); }

.ui-page {
  --ui-bg: #f6f3ec;
  --ui-surface: #ffffff;
  --ui-text: #1c1917;
  --ui-muted: #57534e;
  --ui-line: #e7e1d6;
  --ui-brand: #c8232c;
  --ui-brand-soft: #fef2f2;
  --ui-purchase: #c8232c;
  --ui-green: #234b36;
  --ui-green-soft: #edf5f0;
  --ui-gold: #b68232;
  --ui-gold-soft: #fdf6e7;
  --ui-radius-sm: 10px;
  --ui-radius: 12px;
  --ui-radius-lg: 16px;
  --ui-max-width: 760px;
  --ui-gutter: max(clamp(12px, 4vw, 24px), env(safe-area-inset-left, 0px), env(safe-area-inset-right, 0px));
  --ui-section-gap: clamp(14px, 4vw, 24px);
  --ui-card-pad: clamp(14px, 3.8vw, 22px);
  --ui-grid-gap: clamp(10px, 3vw, 18px);
  --ui-tap: 48px;
  --ui-nav-height: 60px;
  --ui-safe-bottom: env(safe-area-inset-bottom, 0px);
  --ui-dock-height: 68px;
  box-sizing: border-box;
  width: 100%;
  max-width: var(--ui-max-width);
  margin: 0 auto;
  color: var(--ui-text);
  font-size: 16px;
  line-height: 1.55;
}
.ui-page.page-root, .ui-page.market-address-page { padding-inline: var(--ui-gutter); }
.ui-page.ui-tab-page { padding-bottom: calc(var(--ui-nav-height) + var(--ui-safe-bottom) + var(--ui-section-gap)); }
.ui-page.ui-dock-page { padding-bottom: calc(var(--ui-dock-height) + var(--ui-safe-bottom) + var(--ui-section-gap)); }
.ui-page .ui-fixed { box-sizing: border-box; width: 100%; max-width: var(--ui-max-width); margin-inline: auto; }
.ui-page .market-footer { min-height: calc(var(--ui-dock-height) + var(--ui-safe-bottom)); padding: 10px var(--ui-gutter) calc(10px + var(--ui-safe-bottom)); }
.ui-page .market-action, .ui-page .primary-button, .ui-page .ghost-button, .ui-page .purchase-button {
  min-height: var(--ui-tap);
  height: auto;
  padding: 11px 18px;
  border-radius: var(--ui-radius);
  font-size: 16px;
  line-height: 1.35;
}
.ui-page .empty-panel { padding: var(--ui-section-gap) var(--ui-card-pad); }
.ui-page .empty-title { font-size: 17px; line-height: 1.45; }
.ui-page .empty-note, .ui-page .muted { font-size: 14px; }
.ui-page .section-header { gap: 12px; margin: var(--ui-section-gap) 0 12px; }
.ui-page .section-name { font-size: 20px; }
.ui-page .section-more { min-height: var(--ui-tap); font-size: 14px; }
.ui-tab-page .search-slot { margin: 8px var(--ui-gutter) 0; padding: 0; }
.ui-tab-page .market-search, .ui-tab-page .catalog-search { min-height: var(--ui-tap); gap: 8px; padding: 0 0 0 12px; border-radius: var(--ui-radius); }
.ui-tab-page .search-action { display: grid; place-items: center; min-width: 64px; min-height: var(--ui-tap); padding: 0 14px; border-radius: var(--ui-radius-sm); font-size: 13px; line-height: 1.25; }
.ui-page .market-services { min-height: var(--ui-tap); padding-inline: var(--ui-gutter); }
.ui-page .service { min-width: 0; min-height: var(--ui-tap); gap: 4px; font-size: 12px; }

@media (max-width: 359px) {
  .ui-page .service { font-size: 11px; }
}

@media (min-width: 600px) {
  .ui-page.ui-reading-page { --ui-max-width: 640px; }
}
</style>
