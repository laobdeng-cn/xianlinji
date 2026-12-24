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
  --ui-bg: #F5F7F6;
  --ui-surface: #FFFFFF;
  --ui-text: #191F1C;
  --ui-muted: #66706B;
  --ui-line: #E7ECE9;
  --ui-control: #0B8A4B;
  --ui-green: #0B8A4B;
  --ui-green-deep: #0E6A38;
  --ui-green-soft: #E5F5EC;
  --ui-brand: #D92920;
  --ui-purchase: #D92920;
  --ui-brand-soft: #FFF0EC;
  --ui-pressed: #086E3B;
  --ui-gold: #8B6A32;
  --ui-gold-soft: #FBF2E1;
  --ui-focus: #086E3B;
  --ui-disabled: #E5EAE7;
  --ui-video: #10291F;
  --ui-radius-sm: 10px;
  --ui-radius: 14px;
  --ui-radius-lg: 18px;
  background: var(--ui-bg);
  color: var(--ui-text);
  font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
}
view,text,image { box-sizing: border-box; }
button::after { border: none; }
.page-root { min-height: 100vh; padding: 22rpx 28rpx calc(132rpx + env(safe-area-inset-bottom)); box-sizing: border-box; background: var(--ui-bg, #F6F3EC); color: var(--ui-text, #202B23); }
.page-title { font-weight: 700; color: var(--ui-text, #202B23); font-size: 44rpx; }
.muted { color: var(--ui-muted, #505D54); font-size: 15px; }
.section-header { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; margin: 26rpx 1rpx 16rpx; }
.section-name { color: var(--ui-text, #202B23); font-size: 20px; font-weight: 700; }
.section-more { display: inline-flex; align-items: center; min-height: 44px; color: var(--ui-green, #234B36); font-size: 15px; font-weight: 600; padding: 0 0 0 10rpx; }
.surface { background: var(--ui-surface, #FFFFFF); border: 1px solid var(--ui-line, #DFE4DC); border-radius: var(--ui-radius-lg, 18px); }
.empty-panel { padding: 59rpx 26rpx; text-align: center; background: var(--ui-surface, #FFFFFF); border: 1px dashed var(--ui-line, #DFE4DC); border-radius: var(--ui-radius-lg, 18px); }
.empty-icon { display: block; font-size: 70rpx; margin-bottom: 18rpx; }
.empty-title { display: block; color: var(--ui-text, #202B23); font-size: 18px; font-weight: 700; }
.empty-note { display: block; color: var(--ui-muted, #505D54); font-size: 15px; margin-top: 10rpx; line-height: 1.5; }
.primary-button { border: none; border-radius: var(--ui-radius, 14px); background: var(--ui-brand, #B92329); color: #FFFFFF; font-size: 18px; font-weight: 600; min-height: 48px; line-height: 1.35; text-align: center; }
.primary-button:active { background: var(--ui-pressed, #941B22); }
.ghost-button { border: 1.5px solid var(--ui-green, #234B36); border-radius: var(--ui-radius, 14px); color: var(--ui-green, #234B36); background: var(--ui-surface, #FFFFFF); min-height: 48px; line-height: 1.35; font-size: 17px; font-weight: 600; }
.status-line { display: block; font-size: 15px; color: var(--ui-muted, #505D54); padding: 28rpx 8rpx; text-align: center; }
@keyframes ui-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
.skeleton {
  background: linear-gradient(90deg, #E9E5DC 25%, #F4F1EA 50%, #E9E5DC 75%);
  background-size: 200% 100%;
  animation: ui-shimmer 1.4s ease-in-out infinite;
  border-radius: var(--ui-radius, 14px);
  height: 180rpx;
  margin: 20rpx 0;
}
.shopping-page { background: var(--ui-bg, #F6F3EC); color: var(--ui-text, #202B23); padding-inline: 28rpx; }
.purchase-heading { display: flex; align-items: center; justify-content: space-between; gap: 12rpx; padding: 12rpx 20rpx; margin-bottom: 18rpx; min-height: 48px; border: 1px solid var(--ui-line, #DFE4DC); border-radius: var(--ui-radius, 14px); background: var(--ui-surface, #FFFFFF); }
.purchase-title { color: var(--ui-text, #202B23); font-size: 18px; font-weight: 700; line-height: 1.3; }
.shopping-card { background: var(--ui-surface, #FFFFFF); border: 1px solid var(--ui-line, #DFE4DC); border-radius: var(--ui-radius-lg, 18px); box-shadow: none; }
.purchase-button { border: 0; background: var(--ui-purchase, #B92329); color: #FFFFFF; border-radius: var(--ui-radius, 14px); font-size: 18px; font-weight: 600; min-height: 48px; line-height: 1.35; padding: 0 18px; text-align: center; }
.purchase-button:active { background: var(--ui-pressed, #941B22); }
.purchase-button[disabled] { background: var(--ui-disabled, #E5E9E5); color: var(--ui-muted, #505D54); }
.purchase-amount { color: var(--ui-purchase, #B92329); font-weight: 700; font-variant-numeric: tabular-nums; }
.market-subpage { min-height: 100vh; background: var(--ui-bg, #F6F3EC); color: var(--ui-text, #202B23); }
.market-address-page { padding: 22rpx 28rpx 0; }
.market-action { display: flex; align-items: center; justify-content: center; gap: 12rpx; width: 100%; min-height: 48px; margin: 0; padding: 0 24rpx; border: 0; border-radius: var(--ui-radius, 14px); background: var(--ui-brand, #B92329); color: #FFFFFF; font-size: 18px; font-weight: 600; line-height: 1.35; }
.market-action:active { background: var(--ui-pressed, #941B22); }
.market-action::after { border: 0; }
.market-action[disabled] { background: var(--ui-disabled, #E5E9E5); color: var(--ui-muted, #505D54); }
.market-footer { position: fixed; z-index: 10; right: 0; bottom: 0; left: 0; max-width: var(--ui-max-width, 760px); margin-inline: auto; padding: 16rpx 28rpx calc(14rpx + env(safe-area-inset-bottom)); border-top: 1px solid var(--ui-line, #DFE4DC); background: var(--ui-surface, #FFFFFF); }

.ui-page, .studio-page {
  --ui-bg: #F5F7F6;
  --ui-surface: #FFFFFF;
  --ui-text: #191F1C;
  --ui-muted: #66706B;
  --ui-line: #E7ECE9;
  --ui-control: #0B8A4B;
  --ui-green: #0B8A4B;
  --ui-green-deep: #0E6A38;
  --ui-green-soft: #E5F5EC;
  --ui-brand: #D92920;
  --ui-purchase: #D92920;
  --ui-brand-soft: #FFF0EC;
  --ui-pressed: #086E3B;
  --ui-gold: #8B6A32;
  --ui-gold-soft: #FBF2E1;
  --ui-focus: #086E3B;
  --ui-disabled: #E5EAE7;
  --ui-video: #10291F;
  --ui-radius-sm: 10px;
  --ui-radius: 14px;
  --ui-radius-lg: 18px;
  --ui-max-width: 760px;
  --ui-gutter: 28rpx;
  --ui-card-pad: 24rpx;
  --ui-grid-gap: 16rpx;
  --ui-section-gap: 24rpx;
  --ui-tap: 48px;
  --ui-hit-min: 44px;
  --ui-nav-height: 62px;
  --ui-safe-bottom: env(safe-area-inset-bottom, 0px);
  --ui-dock-height: 72px;
  --ui-title: 22px;
  --ui-price: 30px;
  --ui-body: 17px;
  --ui-note: 15px;
  --ui-action: 18px;
  --ui-leading: 1.5;
  box-sizing: border-box;
  width: 100%;
  max-width: var(--ui-max-width);
  margin: 0 auto;
  color: var(--ui-text);
  font-size: var(--ui-body);
  line-height: var(--ui-leading);
}
.ui-page.detail-page {
  --ui-dock-height: 104px;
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
  font-size: var(--ui-action);
  line-height: 1.35;
}
.ui-page .empty-panel { padding: var(--ui-section-gap) var(--ui-card-pad); }
.ui-page .empty-title { font-size: 18px; line-height: 1.45; }
.ui-page .empty-note, .ui-page .muted { font-size: var(--ui-note); }
.ui-page .section-header { gap: 12px; margin: var(--ui-section-gap) 0 12px; }
.ui-page .section-name { font-size: 20px; }
.ui-page .section-more { min-height: var(--ui-hit-min); font-size: var(--ui-note); }
.ui-tab-page .search-slot { margin: 8px var(--ui-gutter) 0; padding: 0; }
.ui-tab-page .market-search, .ui-tab-page .catalog-search { min-height: var(--ui-tap); gap: 8px; padding: 0 0 0 12px; border-radius: var(--ui-radius); }
.ui-tab-page .search-action { display: grid; place-items: center; min-width: 64px; min-height: var(--ui-tap); padding: 0 14px; border-radius: var(--ui-radius-sm); font-size: 15px; line-height: 1.25; }
.ui-page .market-services { min-height: var(--ui-hit-min); padding-inline: var(--ui-gutter); }
.ui-page .service { min-width: 0; min-height: var(--ui-hit-min); gap: 4px; font-size: 14px; }

@media (max-width: 359px) {
  .ui-page .service { font-size: 13px; }
}

@media (min-width: 600px) {
  .ui-page.ui-reading-page { --ui-max-width: 640px; }
}
</style>
