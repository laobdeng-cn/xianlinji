<template>
  <view class="page-root shopping-page checkout-page ui-page ui-dock-page ui-reading-page">
    <view class="checkout-nav"><AccountPageHeader title="确认订单" :custom-back="needsLogin" @back="backToShopping" /></view>

    <view class="rural-banner">
      <view class="rural-brand-copy">
        <view class="rural-brand-icon"><MarketIcon name="leaf-white" :size="24" /></view>
        <text class="rural-brand-name">自戎贡耕</text>
        <text class="rural-slogan">本地鲜产 · 邻里优选</text>
      </view>
      <view class="rural-media-box" aria-hidden="true">
        <image class="rural-landscape-img" src="/static/storefront/checkout-fields.jpg" mode="aspectFill" />
      </view>
    </view>

    <view v-if="membershipBlocked" class="checkout-member-gate">
      <InviteGateCard
        mode="checkout"
        :suspended="membershipSuspended"
        show-back
        @activated="onMembershipActivated"
        @back="backToShopping"
        @login="openLogin"
      />
    </view>

    <view v-else-if="needsLogin || loadError" class="empty-panel shopping-card" role="status">
      <text class="empty-title">{{ policyRequired ? '请确认当前协议' : needsLogin ? (sessionExpired ? '登录已过期' : '请先登录') : availabilityError ? '商品购买状态已变更' : '暂时无法加载结算信息' }}</text>
      <text class="empty-note">{{ policyRequired ? '确认协议及隐私指引后，可继续结算所选商品。' : needsLogin ? '已保留所选商品和数量，登录后将重新核对价格和库存。' : loadError }}</text>
      <view class="checkout-recovery">
        <button class="ghost-button" @tap="backToShopping">{{ checkoutSourceLabel(entry) }}</button>
        <button v-if="entry.mode !== 'invalid'" class="purchase-button" @tap="needsLogin ? openLogin() : loadCheckout()">{{ policyRequired ? '查看并确认' : needsLogin ? (sessionExpired ? '重新登录' : '去登录') : availabilityError ? '重新核对' : '重新加载' }}</button>
      </view>
    </view>

    <view v-else-if="loading" aria-label="正在加载结算信息">
      <view class="skeleton" />
      <view class="skeleton" />
    </view>

    <template v-else>
      <view id="checkout-address" class="address-section">
        <view class="fulfillment-switch shopping-card" role="tablist" aria-label="收货方式">
          <button
            class="fulfillment-tab"
            :class="{ active: fulfillmentMode === 'delivery' }"
            :disabled="busy"
            role="tab"
            :aria-selected="fulfillmentMode === 'delivery'"
            @tap="switchFulfillmentMode('delivery')"
          >
            <text class="fulfillment-tab-title">快递 / 同城配送</text>
            <text class="fulfillment-tab-sub">送货上门</text>
          </button>
          <button
            class="fulfillment-tab"
            :class="{ active: fulfillmentMode === 'pickup' }"
            :disabled="busy"
            role="tab"
            :aria-selected="fulfillmentMode === 'pickup'"
            @tap="switchFulfillmentMode('pickup')"
          >
            <view class="fulfillment-tab-top">
              <text class="fulfillment-tab-title">本地免费自提</text>
              <text class="fulfillment-free-pill">0运费</text>
            </view>
            <text class="fulfillment-tab-sub">凭核销码到点提货</text>
          </button>
        </view>

        <template v-if="fulfillmentMode === 'pickup'">
          <view v-if="selectedPickupPoint" class="shopping-card address-card pickup-card">
            <button
              class="address-trigger"
              :disabled="busy"
              :aria-expanded="pickupPickerOpen"
              aria-label="切换本地自提点"
              @tap="pickupPickerOpen = !pickupPickerOpen"
            >
              <view class="address-mark pickup-mark"><MarketIcon name="pin" :size="32" class="address-pin" /></view>
              <view class="address-copy">
                <view class="recipient-row">
                  <text class="recipient">{{ selectedPickupPoint.name }}</text>
                  <text class="pickup-badge">自提免运费</text>
                </view>
                <text class="place">{{ selectedPickupPoint.district ? selectedPickupPoint.district + ' · ' : '' }}{{ selectedPickupPoint.address }}</text>
                <text class="pickup-hours">取货时间：{{ selectedPickupPoint.pickup_hours }}</text>
              </view>
              <MarketIcon :name="pickupPickerOpen ? 'down' : 'chevron'" :size="24" class="address-chevron" />
            </button>
            <view class="pickup-contact-bar">
              <view class="pickup-contact-field">
                <text class="pickup-contact-label">提货人</text>
                <input
                  v-model="pickupContactName"
                  class="pickup-contact-input"
                  maxlength="40"
                  placeholder="姓名（选填）"
                  :disabled="busy"
                  @focus="noteEditing = true"
                  @blur="noteEditing = false"
                />
              </view>
              <view class="pickup-contact-field">
                <text class="pickup-contact-label">手机号</text>
                <input
                  v-model="pickupContactPhone"
                  class="pickup-contact-input"
                  maxlength="20"
                  type="number"
                  placeholder="联系电话（选填）"
                  :disabled="busy"
                  @focus="noteEditing = true"
                  @blur="noteEditing = false"
                />
              </view>
            </view>
          </view>
          <view v-else class="shopping-card address-card">
            <view class="address-trigger address-empty">
              <view class="address-mark pickup-mark"><MarketIcon name="pin" :size="32" class="address-pin" /></view>
              <view class="address-copy">
                <text class="recipient">{{ chosenStoreIds.length > 1 ? '跨店商品暂不支持合并自提' : eligiblePickupPoints.length ? '请选择本地自提点' : '当前店铺暂无可用自提点' }}</text>
                <text class="place">{{ chosenStoreIds.length > 1 ? '请切换为快递/同城配送，或返回购物车按店铺分别结算' : eligiblePickupPoints.length ? '点击下方选择一个自提点即可免运费结算' : '当前商品所属门店暂未开放自提点，请切换为快递/同城配送' }}</text>
              </view>
            </view>
          </view>

          <view v-if="pickupPickerOpen && eligiblePickupPoints.length" class="shopping-card address-options" aria-label="选择本地自提点">
            <button
              v-for="pt in eligiblePickupPoints"
              :key="pt.id"
              class="address-option"
              :class="{ picked: pt.id === selectedPickupPoint?.id }"
              :disabled="busy"
              :aria-pressed="pt.id === selectedPickupPoint?.id"
              @tap="choosePickupPoint(pt.id)"
            >
              <view class="address-option-copy">
                <text class="recipient">{{ pt.name }}<text v-if="pt.district"> · {{ pt.district }}</text></text>
                <text class="place">{{ pt.address }}</text>
                <text class="pickup-hours">{{ pt.pickup_hours }}</text>
              </view>
              <text v-if="pt.id === selectedPickupPoint?.id" class="address-check">✓</text>
            </button>
          </view>
        </template>

        <template v-else>
        <view v-if="recipient" class="shopping-card address-card">
          <button class="address-trigger" :disabled="busy" :aria-expanded="addressPickerOpen"
            aria-label="更换收货地址" @tap="addressPickerOpen = !addressPickerOpen">
            <view class="address-mark"><MarketIcon name="pin" :size="32" class="address-pin" /></view>
            <view class="address-copy">
              <view class="recipient-row">
                <text class="recipient">{{ recipient.recipient_name }}　{{ maskedPhone(recipient.recipient_phone) }}</text>
                <text v-if="recipient.is_default" class="default-address">默认</text>
              </view>
              <text class="place">{{ displayAddress(recipient) }}</text>
            </view>
            <MarketIcon :name="addressPickerOpen ? 'down' : 'chevron'" :size="24" class="address-chevron" />
          </button>
          <view class="mail-stripe" aria-hidden="true" />
        </view>
        <view v-else class="shopping-card address-card">
          <button class="address-trigger address-empty" @tap="openAddressPicker">
            <view class="address-mark"><MarketIcon name="pin" :size="32" class="address-pin" /></view>
            <view class="address-copy">
              <text class="recipient">{{ addresses.length ? '重新选择收货地址' : '添加收货地址' }}</text>
              <text class="place">{{ addressChoice ? '原收货地址已失效，请重新确认。' : '填写地址后查看配送方式和费用' }}</text>
            </view>
            <MarketIcon name="chevron" :size="24" class="address-chevron" />
          </button>
          <view class="mail-stripe" aria-hidden="true" />
        </view>

        <view v-if="addressPickerOpen && addresses.length" class="shopping-card address-options" aria-label="选择收货地址">
          <button v-for="address in addresses" :key="address.id" class="address-option" :class="{ picked: address.id === recipient?.id }"
            :disabled="busy" :aria-pressed="address.id === recipient?.id" @tap="chooseAddress(address.id)">
            <view class="address-option-copy">
              <text class="recipient">{{ address.recipient_name }} · {{ maskedPhone(address.recipient_phone) }}</text>
              <text class="place">{{ displayAddress(address) }}</text>
            </view>
            <text v-if="address.id === recipient?.id" class="address-check">✓</text>
          </button>
          <view class="address-option-actions">
            <button v-if="addresses.length < 10" class="checkout-action" :disabled="busy" @tap="addNewAddress">添加收货地址</button>
            <button class="checkout-action" :disabled="busy" @tap="addressesPage">管理地址</button>
          </view>
        </view>
        </template>
      </view>

      <view id="checkout-items" class="store-section">
        <view v-if="storeCards.length" class="store-cards">
          <view v-for="card in storeCards" :key="card.storeId" class="shopping-card store-card">
            <view class="store-card-head">
              <MarketIcon name="store" :size="24" />
              <text class="store-card-name">{{ card.storeName }}</text>
            </view>

            <view class="store-items">
              <view v-for="item in card.items" :key="cartLineKey(item.productId, item.specId)" class="item" @tap="toggle(cartLineKey(item.productId, item.specId))">
                <view class="item-photo-wrap">
                  <view class="item-photo"><ProductCover :src="photo(item)" :name="item.name" :emoji-size="48" style="display:block;width:100%;height:100%" /></view>
                  <button v-if="!isDirect" class="checkbox" :class="{ checked: selected?.includes(cartLineKey(item.productId, item.specId)) }"
                    :aria-label="(selected?.includes(cartLineKey(item.productId, item.specId)) ? '取消选择' : '选择') + item.name"
                    :aria-pressed="!!selected?.includes(cartLineKey(item.productId, item.specId))" :disabled="busy" @tap.stop="toggle(cartLineKey(item.productId, item.specId))">{{ selected?.includes(cartLineKey(item.productId, item.specId)) ? '✓' : '' }}</button>
                </view>
                <view class="item-info">
                  <text class="item-name">{{ item.name }}</text>
                  <view class="item-meta">
                    <text v-if="item.specLabel" class="item-spec">{{ item.specLabel }}</text>
                    <text v-else class="item-spec">{{ item.unit }}</text>
                    <text v-if="item.origin" class="item-origin">产地 · {{ item.origin }}</text>
                  </view>
                </view>
                <view class="item-amount">
                  <text class="unit-price">¥{{ yuan(quotedPrices[cartLineKey(item.productId, item.specId)] ?? quotedPrices[item.productId] ?? item.price) }}</text>
                  <text class="item-qty">×{{ item.quantity }}</text>
                </view>
              </view>
            </view>

            <view v-if="card.storeQuote" :id="'checkout-store-' + card.quotedIndex" class="store-delivery">
              <view v-if="!addressBlocksDelivery(card.storeQuote)" class="delivery-row">
                <view class="delivery-row-left">
                  <MarketIcon name="truck" :size="24" />
                  <text class="delivery-label">配送方式</text>
                </view>
                <view class="delivery-row-right">
                  <text class="delivery-mode">{{ card.storeQuote.mode === 'pickup' ? '本地免费自提' : card.storeQuote.mode === 'local' ? '同城预约鲜配' : card.storeQuote.mode === 'express' ? '全国冷链快递' : '商家发货' }}</text>
                  <text class="delivery-fee">{{ card.storeQuote.mode === 'pickup' ? '自提免运费 ¥0.00' : card.storeQuote.free_shipping_applied ? '满额包邮 ¥0.00' : Number(card.storeQuote.delivery_fee) ? '¥' + yuan(card.storeQuote.delivery_fee) : '免运费 ¥0.00' }}</text>
                </view>
              </view>
              <text
                v-if="card.storeQuote.free_shipping_threshold && !card.storeQuote.free_shipping_applied && Number(card.storeQuote.delivery_fee) > 0"
                class="free-ship-tip"
              >
                满 ¥{{ yuan(card.storeQuote.free_shipping_threshold) }} 包邮（再凑 ¥{{ yuan(Math.max(0, Number(card.storeQuote.free_shipping_threshold) - Number(card.storeQuote.subtotal_amount))) }} 即免运费）
              </text>

              <view v-if="card.storeQuote.delivery_issue || (card.storeQuote.mode === 'local' && !card.storeQuote.slots.length)" class="delivery-warning">
                <text class="delivery-warning-text">{{ deliveryWarning(card.storeQuote) }}</text>
                <button v-if="card.storeQuote.delivery_issue === 'address_out_of_range'" class="checkout-action warning-action" @tap="openAddressPicker">更换地址</button>
                <button v-else-if="card.storeQuote.delivery_issue === 'slot_unavailable' && card.storeQuote.slots.length" class="checkout-action warning-action" @tap="toggleSlots(card.storeQuote.store_id)">
                  {{ openSlotStore === card.storeQuote.store_id ? '收起时段' : '重选时段' }}
                </button>
                <button v-else class="checkout-action warning-action" @tap="refreshQuote">{{ card.storeQuote.delivery_issue === 'delivery_paused' ? '重新报价' : '刷新时段' }}</button>
              </view>

              <view v-if="card.storeQuote.mode === 'local' && card.storeQuote.slots.length" class="slot-section">
                <button v-if="card.storeQuote.delivery_issue !== 'slot_unavailable'" class="slot-picker" :disabled="busy" :aria-expanded="openSlotStore === card.storeQuote.store_id" @tap="toggleSlots(card.storeQuote.store_id)">
                  <text class="delivery-label">配送时段</text>
                  <view class="slot-picker-right">
                    <text class="slot-picker-text">{{ slotLabel(card.storeQuote) }}</text>
                    <MarketIcon :name="openSlotStore === card.storeQuote.store_id ? 'down' : 'chevron'" :size="20" />
                  </view>
                </button>
                <scroll-view v-if="openSlotStore === card.storeQuote.store_id" scroll-y class="slot-options"
                  :style="{ height: (Math.min(card.storeQuote.slots.length, 4) * 48 + 2) + 'px' }" aria-label="可预约时段（北京时间）">
                  <button v-for="slot in card.storeQuote.slots" :key="slot.id" class="slot-option" :class="{ picked: slot.id === card.storeQuote.selected_slot_id }"
                    :aria-pressed="slot.id === card.storeQuote.selected_slot_id" :disabled="busy" @tap="selectSlot(card.storeQuote, slot.id)">
                    <text>{{ deliveryWindowLabel(slot) }}</text>
                    <text v-if="slot.id === card.storeQuote.selected_slot_id" aria-hidden="true">✓</text>
                  </button>
                </scroll-view>
              </view>
            </view>

            <view v-else-if="card.hasChosen && hasDestination && quoting" class="store-delivery">
              <view class="delivery-row">
                <view class="delivery-row-left">
                  <MarketIcon name="truck" :size="24" />
                  <text class="delivery-label">配送方式</text>
                </view>
                <text class="delivery-fee-pending">核算中…</text>
              </view>
            </view>

            <view v-else-if="!card.hasChosen" class="store-delivery">
              <text class="store-unselected">未选择本店商品，暂不计入本次结算</text>
            </view>
          </view>
        </view>
        <view v-else class="empty-panel shopping-card">
          <text class="empty-title">购物车没有可结算商品</text>
          <button class="ghost-button continue-button" @tap="backToShopping">返回购物车</button>
        </view>
      </view>

      <view v-if="quoting" class="shopping-card quote-message">正在核算商品和配送费用…</view>
      <view v-else-if="quoteError" id="checkout-issue" class="shopping-card quote-message quote-error" role="status">
        <text class="quote-error-text">{{ quoteError }}</text>
        <button class="checkout-action warning-action" :disabled="busy" @tap="recoverCheckout">{{ recoveryLabel }}</button>
      </view>

      <view v-if="priceChanges" id="checkout-price-changes" class="shopping-card price-changes" role="status">
        <view class="change-heading">
          <MarketIcon name="settings-info" :size="28" />
          <view class="change-heading-copy">
            <text class="change-title">报价已更新</text>
            <text class="change-caption">请核对以下变化，确认新报价后再提交订单。</text>
          </view>
        </view>
        <view v-for="store in priceChanges.stores" :key="store.id" class="change-shop">
          <text class="change-store-name">{{ store.name }}</text>
          <view v-for="row in store.rows" :key="row.id" class="change-row">
            <text class="change-row-label">{{ row.label }}</text>
            <view class="change-values">
              <text class="change-before">原 ¥{{ yuan(row.before) }}</text>
              <text class="change-after">现 ¥{{ yuan(row.after) }}</text>
            </view>
          </view>
        </view>
        <view class="change-row change-total">
          <text>{{ priceChanges.totalChanged ? '应付总额' : '应付总额未变' }}</text>
          <view class="change-values">
            <text v-if="priceChanges.totalChanged" class="change-before">原 ¥{{ yuan(priceChanges.before) }}</text>
            <text class="change-after">{{ priceChanges.totalChanged ? '现 ' : '' }}¥{{ yuan(priceChanges.after) }}</text>
          </view>
        </view>
        <button class="accept-quote-btn" @tap="acceptQuote">确认新报价</button>
      </view>

      <CheckoutBenefits v-if="chosen.length" v-model:panel="offerPanel" checkout :hide-card="!hasDestination" :items="chosen" :store-names="storeNames"
        :goods="displaySubtotal" :delivery="deliveryBlocked ? null : (quote?.delivery_amount ?? null)" :actual="deliveryBlocked ? null : (quote?.total_amount ?? null)"
        :coupon-id="couponId" :coupon-discount="quote?.coupon_discount || 0" :coupon-points-stackable="couponPointsStackable"
        :points="{ limit: quote?.points_limit || 0, used: quote?.points_applied || 0, disabled: busy || quoting, loading: quoting }"
        @toggle-points="togglePoints" @choose-coupon="chooseCoupon">
        <view class="note-row">
          <text class="note-label">订单备注</text>
          <input v-model="note" maxlength="200" class="note-input" aria-label="订单备注" placeholder="选填：配送或商品备注" :disabled="busy"
            confirm-type="done" @focus="noteEditing = true" @blur="noteEditing = false" />
        </view>
      </CheckoutBenefits>

      <view v-if="chosen.length && hasDestination" class="shopping-card wallet-pay-card">
        <view class="wallet-pay-head">
          <view class="wallet-pay-copy">
            <view class="wallet-pay-title-row">
              <text class="wallet-pay-title">储值卡余额支付</text>
              <text v-if="walletBalanceCents > 0" class="wallet-balance-pill">可用 ¥{{ yuan(walletBalanceCents / 100) }}</text>
              <text v-else class="wallet-empty-pill">暂无余额</text>
            </view>
            <text v-if="useWallet && walletAppliedCents > 0 && cashPayableCents === 0" class="wallet-pay-tip ok">
              已全额使用储值余额抵扣 ¥{{ yuan(walletAppliedCents / 100) }}，提交即成交，售后可原路退回钱包
            </text>
            <text v-else-if="useWallet && walletAppliedCents > 0" class="wallet-pay-tip mixed">
              将先抵扣储值 ¥{{ yuan(walletAppliedCents / 100) }}，剩余 ¥{{ yuan(cashPayableCents / 100) }} 通过微信支付
            </text>
            <text v-else-if="walletBalanceCents > 0" class="wallet-pay-tip">
              开启后优先使用储值余额结算，全额覆盖可直接成交
            </text>
            <text v-else class="wallet-pay-tip">
              充值储值卡可享立赠礼金，并支持下单直接余额付款
            </text>
          </view>
          <button
            v-if="walletBalanceCents > 0"
            class="wallet-toggle-btn"
            :class="{ on: useWallet }"
            :disabled="busy || quoting"
            role="switch"
            :aria-checked="useWallet"
            @tap="toggleWallet"
          >
            {{ useWallet ? '已开启' : '使用余额' }}
          </button>
          <button v-else class="wallet-topup-link" :disabled="busy" @tap="openWalletTopup">去储值 ›</button>
        </view>
      </view>

      <view v-if="chosen.length" class="shopping-card summary">
        <view class="summary-head">
          <button class="summary-title-btn" @tap="offerPanel = 'details'">
            <text class="summary-title">费用明细</text>
            <MarketIcon name="settings-info" :size="24" />
          </button>
          <view v-if="hasDestination && chosen.length" id="checkout-delivery">
            <button class="quote-retry-link" :disabled="busy || quoting" @tap="refreshQuote">重新报价 ›</button>
          </view>
        </view>
        <view class="summary-row">
          <text>商品总额（共 {{ chosenQuantity }} 件）</text>
          <text class="summary-value">¥{{ yuan(displaySubtotal) }}</text>
        </view>
        <view class="summary-row">
          <text>{{ fulfillmentMode === 'pickup' ? '本地自提运费' : '配送费' }}</text>
          <text v-if="!deliveryBlocked && quote && quote.delivery_amount !== null" class="summary-value">
            {{ fulfillmentMode === 'pickup' ? '免运费 ¥0.00' : '¥' + yuan(quote.delivery_amount) }}
          </text>
          <text v-else class="summary-pending">{{ pendingFeeText }}</text>
        </view>
        <view v-if="quote?.coupon_discount" class="summary-row">
          <text>优惠券实际抵扣</text>
          <text class="summary-discount">−¥{{ yuan(quote.coupon_discount / 100) }}</text>
        </view>
        <view v-if="quote?.points_applied" class="summary-row">
          <text>积分抵扣（{{ quote.points_applied }} 积分）</text>
          <text class="summary-discount">−¥{{ yuan(quote.points_applied / 100) }}</text>
        </view>
        <view v-if="walletAppliedCents > 0" class="summary-row">
          <text>储值卡余额抵扣</text>
          <text class="summary-discount">−¥{{ yuan(walletAppliedCents / 100) }}</text>
        </view>
        <view class="summary-row summary-total">
          <text>{{ walletAppliedCents > 0 ? '现金另付' : totalLabel }}</text>
          <text v-if="!deliveryBlocked && quote && quote.total_amount !== null" class="purchase-amount">
            ¥{{ yuan(walletAppliedCents > 0 ? cashPayableCents / 100 : quote.total_amount) }}
          </text>
          <text v-else class="summary-pending">{{ pendingFeeText }}</text>
        </view>
      </view>

      <view class="banner">
        <text>订单提交后，请在订单显示的付款期限内完成支付。</text>
        <text v-if="paymentEnabled === false">当前环境暂未开启微信支付。</text>
        <button v-if="preview" class="preview-payment" @tap="openPaymentPreview">预览支付页面 ›</button>
      </view>

      <view v-if="!noteEditing" class="bottom-confirm ui-fixed">
        <view class="total-block" aria-live="polite">
          <template v-if="addressProblem">
            <text class="total-hint address-warning">当前地址不可配送</text>
            <text class="total-sub">共 {{ chosenQuantity }} 件 · {{ pendingFeeText }}</text>
          </template>
          <template v-else-if="needsQuoteReview">
            <view class="total-inline-row">
              <text class="total-label">{{ totalLabel }}</text>
              <text v-if="quote?.total_amount != null" class="purchase-amount total-compact">¥{{ yuan(quote.total_amount) }}</text>
            </view>
            <text class="total-hint review-warning" @tap="scrollTo('#checkout-price-changes')">请先确认新报价</text>
          </template>
          <template v-else-if="!chosen.length">
            <text class="total-hint">未选择结算商品</text>
          </template>
          <template v-else-if="deliveryBlocked">
            <text class="total-label">共 {{ chosenQuantity }} 件 · {{ totalLabel }}</text>
            <text class="total-hint pending-warning">{{ pendingFeeText }}</text>
          </template>
          <template v-else>
            <text class="total-count">共 {{ chosenQuantity }} 件商品</text>
            <text v-if="quote?.total_amount == null" class="total-sub">{{ pendingFeeText }}</text>
            <text v-else-if="(Number(quote?.coupon_discount) || 0) + (Number(quote?.points_applied) || 0) > 0" class="total-saved">已优惠 ¥{{ yuan(((Number(quote?.coupon_discount) || 0) + (Number(quote?.points_applied) || 0)) / 100) }}</text>
          </template>
        </view>
        <button class="submit" :disabled="busy || quoting || needsQuoteReview" @tap="runPrimaryAction">{{ primaryLabel }}</button>
      </view>
    </template>
  </view>
</template>
<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { onLoad, onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import MarketIcon from '@/components/MarketIcon.vue'
import AccountPageHeader from '@/components/AccountPageHeader.vue'
import CheckoutBenefits from '@/components/CheckoutBenefits.vue'
import type { BenefitsPanel } from '@/services/checkout-benefits'
import { paymentPageUrl, paymentPreviewUrl } from '@/services/order-payment'
import { availabilityLabel, cartLineKey, cartTotal, productStock, purchaseLine, refreshCart, syncCart, groupCartItems, loadCartStoreNames, type CartItem } from '@/services/cart'
import { CatalogApiError, fetchProduct, yuan } from '@/services/api'
import { checkoutLoginUrl, checkoutSourceLabel, parseCheckoutEntry, returnToCheckoutSource,
  type CheckoutEntry, type PurchaseEntry } from '@/services/checkout-entry'
import { addressBlocksDelivery, compareCheckoutQuotes, pickBestCouponId, resolvePickupRestrictionNote } from '@/services/checkout-quote'
import { fetchCouponWallet } from '@/services/platform-coupons'
import { storefrontPhotos } from '@/services/storefront-media'
import { promotionTokens } from '@/services/promotion'
import { liveTokens } from '@/services/live'
import { membershipRequiredError } from '@/services/membership'
import InviteGateCard from '@/components/InviteGateCard.vue'
import { fetchPublicPickupPoints, type PickupPointItem } from '@/services/p2-local'
import {
  ConsumerApiError, createOrder, deliveryWindowLabel, fetchAddresses, fetchCheckoutQuote, fetchMe, isLoggedIn,
  newRequestId, paymentCapabilities, policyConfirmationRequired, token,
  type Address, type CheckoutDraft, type CheckoutProblem, type CheckoutQuote, type StoreQuote,
} from '@/services/consumer'

const preview = import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
const offerPanel = ref<BenefitsPanel>('')
const fulfillmentMode = ref<'delivery' | 'pickup'>('delivery')
const pickupPoints = ref<PickupPointItem[]>([])
const pickupPointChoice = ref('')
const pickupPickerOpen = ref(false)
const pickupContactName = ref('')
const pickupContactPhone = ref('')
const useWallet = ref(false)
const addresses = ref<Address[]>([])
const addressChoice = ref('')
const addressPickerOpen = ref(false)
const items = ref<CartItem[]>([])
const groups = computed(() => groupCartItems(items.value))
const storeNames = ref<Record<string,string>>({})
watch(items, async (current, _previous, onCleanup) => {
  let currentRequest = true
  onCleanup(() => { currentRequest = false })
  const result = await loadCartStoreNames(current)
  if (currentRequest) storeNames.value = result
})
const selected = ref<string[] | null>(null)
const selectedSlots = ref<Record<string, string>>({})
const openSlotStore = ref('')
const note = ref('')
const noteEditing = ref(false)
const busy = ref(false)
const placedOrderId = ref('')
const loading = ref(false)
const loadError = ref('')
const availabilityError = ref(false)
const needsLogin = ref(!isLoggedIn())
const policyRequired = ref(false)
const membershipBlocked = ref(false)
const membershipSuspended = ref(false)
const sessionExpired = ref(false)
const entry = ref<CheckoutEntry>({ mode: 'cart' })
const isDirect = computed(() => entry.value.mode === 'direct')
let loginRequested = false
let openingLogin = false
const quoting = ref(false)
const quote = ref<CheckoutQuote | null>(null)
const reviewedQuote = ref<CheckoutQuote | null>(null)
const pointsToUse = ref(0)
const couponId = ref('')
const couponTouched = ref(false)
const couponPointsStackable = ref(false)
let autoCouponItemsKey = ''
const quoteError = ref('')
const quoteProblem = ref<CheckoutProblem>()
const paymentEnabled = ref<boolean | null>(null)
let quoteSequence = 0
let quoteItemsKey = ''
let activeToken = ''
let activeAccount = ''
let lastSubmission: { fingerprint: string; id: string } | undefined

const recipient = computed(() => addressChoice.value
  ? addresses.value.find(item => item.id === addressChoice.value)
  : addresses.value.find(item => item.is_default) || addresses.value[0])
const chosen = computed(() => items.value.filter(item => item.availability === 'available' && selected.value?.includes(cartLineKey(item.productId, item.specId))))
const chosenStoreIds = computed(() => [...new Set(chosen.value.map(item => item.storeId).filter(Boolean))])
const eligiblePickupPoints = computed(() => {
  if (chosenStoreIds.value.length !== 1) return []
  const sid = chosenStoreIds.value[0]
  return pickupPoints.value.filter(pt => pt.store_id === sid)
})
const pickupRestrictionNote = computed(() =>
  resolvePickupRestrictionNote({
    storeIds: chosenStoreIds.value,
    eligiblePointsCount: eligiblePickupPoints.value.length,
    storeDeliveryPaused: Boolean(quote.value?.stores.some(store => store.delivery_issue === 'delivery_paused')),
  }),
)
const selectedPickupPoint = computed(() => {
  const list = eligiblePickupPoints.value
  if (!list.length) return undefined
  return pickupPointChoice.value ? (list.find(pt => pt.id === pickupPointChoice.value) || list[0]) : list[0]
})
const hasDestination = computed(() => fulfillmentMode.value === 'pickup' ? !!selectedPickupPoint.value : !!recipient.value)
const walletBalanceCents = computed(() => Math.max(0, Number(quote.value?.wallet_balance_cents) || 0))
const walletAppliedCents = computed(() => Math.max(0, Number(quote.value?.wallet_applied_cents) || 0))
const cashPayableCents = computed(() => {
  if (quote.value?.cash_payable_amount != null) {
    return Math.max(0, Math.round(Number(quote.value.cash_payable_amount) * 100))
  }
  if (quote.value?.total_amount == null) return 0
  return Math.max(0, Math.round(Number(quote.value.total_amount) * 100) - walletAppliedCents.value)
})
const chosenQuantity = computed(() => chosen.value.reduce((sum,item) => sum + item.quantity,0))
const chosenSubtotal = computed(() => cartTotal(chosen.value))
const storeCards = computed(() => groups.value.map(group => {
  const quotedIndex = quote.value ? quote.value.stores.findIndex(store => store.store_id === group.storeId) : -1
  const storeQuote = quotedIndex >= 0 ? quote.value?.stores[quotedIndex] : undefined
  return {
    storeId: group.storeId,
    storeName: storeQuote?.store_name || storeNames.value[group.storeId] || '店铺商品',
    items: group.items,
    hasChosen: group.items.some(item => selected.value?.includes(cartLineKey(item.productId, item.specId))),
    quotedIndex,
    storeQuote,
  }
}))
const quotedPrices = computed(() => Object.fromEntries(quote.value?.stores.flatMap(store =>
  (store.lines || []).map(line => [cartLineKey(line.product_id, line.spec_id), line.unit_price])) || []))
const priceChanges = computed(() => reviewedQuote.value && quote.value
  ? compareCheckoutQuotes(reviewedQuote.value, quote.value) : undefined)
const addressProblem = computed(() => quoteProblem.value?.code === 'address_out_of_range'
  || quote.value?.stores.some(store => store.delivery_issue === 'address_out_of_range'))
const pendingDelivery = computed(() => {
  const stores = quote.value?.stores
  return stores?.find(store => store.delivery_issue) || stores?.find(store => store.mode === 'local' && !store.selected_slot_id)
})
const slotPending = computed(() => {
  if (fulfillmentMode.value === 'pickup' || addressProblem.value || !recipient.value) return false
  const code = quoteProblem.value?.code
  if (code === 'slot_required' || code === 'slot_unavailable' || code === 'no_slots') return true
  const pending = pendingDelivery.value
  if (!pending) return false
  return pending.delivery_issue === 'slot_unavailable'
    || (pending.mode === 'local' && (!pending.selected_slot_id || !pending.slots.length))
})
const deliveryBlocked = computed(() => !hasDestination.value
  || !!quoteError.value
  || !!addressProblem.value
  || !!pendingDelivery.value
  || quote.value?.delivery_amount == null
  || quote.value?.total_amount == null)
const pendingFeeText = computed(() => slotPending.value ? '待确认配送时段' : '待核算')
const displaySubtotal = computed(() => quote.value?.goods_amount ?? chosenSubtotal.value)
const totalLabel = computed(() => {
  if (quote.value?.total_amount == null) return '应付金额'
  if (pendingDelivery.value || !quote.value.quote_token) return '预估应付'
  if (priceChanges.value) return '待确认应付'
  return '应付金额'
})

const recoveryLabel = computed(() => {
  switch (quoteProblem.value?.code) {
    case 'address_unavailable':
    case 'address_out_of_range': return '更换地址'
    case 'product_unavailable':
    case 'product_sold_out':
    case 'insufficient_stock': return checkoutSourceLabel(entry.value)
    case 'slot_required':
    case 'slot_unavailable': return '重选时段'
    case 'no_slots':
    case 'delivery_paused': return '刷新配送时段'
    case 'points_unavailable':
      return couponPointsStackable.value && pointsToUse.value > 0 ? '取消积分并重新报价' : '重新报价'
    case 'coupon_minimum':
    case 'coupon_unavailable': return '取消优惠券并重新报价'
    case 'discount_conflict':
      return couponPointsStackable.value && pointsToUse.value > 0 ? '取消积分并重新报价' : '取消优惠券并重新报价'
    default: return '重新报价'
  }
})

const primaryAction = computed(() => {
  if (placedOrderId.value) return 'placed'
  if (fulfillmentMode.value === 'pickup') {
    if (!selectedPickupPoint.value) return 'choosePickup'
  } else if (!recipient.value) {
    return addresses.value.length ? 'changeAddress' : 'addAddress'
  }
  if (!items.value.length) return 'browse'
  if (!chosen.value.length) return 'items'
  if (quoteError.value) return 'recover'
  if (addressProblem.value) return 'changeAddress'
  if (pendingDelivery.value?.delivery_issue === 'delivery_paused') return 'delivery'
  if (pendingDelivery.value?.mode === 'local' && !pendingDelivery.value.slots.length) return 'refreshSlots'
  if (pendingDelivery.value) return 'slots'
  if (priceChanges.value) return 'review'
  return quote.value?.quote_token ? 'submit' : 'refresh'
})
const needsQuoteReview = computed(() => primaryAction.value === 'review')
const primaryLabels = {
  placed:'查看订单详情', addAddress:'添加收货地址', choosePickup:'选择自提点', browse:'返回选购', items:'选择结算商品', refresh:'重新报价',
  changeAddress:'更换地址', delivery:'查看配送说明', refreshSlots:'刷新配送时段', slots:'选择配送时段',
  review:'提交订单', submit:'提交订单', recover:'重新报价',
}
const primaryLabel = computed(() => {
  if (busy.value) return '提交中…'
  if (quoting.value) return '报价中…'
  if (primaryAction.value === 'review') return '提交订单'
  if (primaryAction.value === 'submit' && quote.value?.total_amount != null) {
    if (useWallet.value && walletAppliedCents.value > 0 && cashPayableCents.value === 0) {
      return '储值全额支付 ¥' + yuan(walletAppliedCents.value / 100)
    }
    if (useWallet.value && walletAppliedCents.value > 0 && cashPayableCents.value > 0) {
      return '提交订单（另付 ¥' + yuan(cashPayableCents.value / 100) + '）'
    }
    return '提交订单 ¥' + yuan(quote.value.total_amount)
  }
  if (primaryAction.value === 'recover') return recoveryLabel.value
  if (pendingDelivery.value?.delivery_issue === 'slot_unavailable' && primaryAction.value === 'slots') {
    return '重选时段'
  }
  return primaryLabels[primaryAction.value]
})

function maskedPhone(phone: string) { return phone.replace(/^(\d{3})\d{4}(\d{4})$/, '$1****$2') }
function displayAddress(address: Address) {
  return [...new Set([address.province, address.city, address.district]), address.detail].join(' ')
}
function openPaymentPreview() { uni.navigateTo({ url:paymentPreviewUrl }) }
function openWalletTopup() { uni.navigateTo({ url: '/pages/club/wallet' }) }

function switchFulfillmentMode(mode: 'delivery' | 'pickup') {
  if (busy.value || fulfillmentMode.value === mode) return
  fulfillmentMode.value = mode
  addressPickerOpen.value = false
  pickupPickerOpen.value = false
  reviewedQuote.value = null
  lastSubmission = undefined
  if (mode === 'pickup' && !pickupContactName.value && recipient.value) {
    pickupContactName.value = recipient.value.recipient_name
    pickupContactPhone.value = recipient.value.recipient_phone
  }
  void loadQuote(true)
}

function choosePickupPoint(id: string) {
  if (busy.value || loading.value || !pickupPoints.value.some(pt => pt.id === id)) return
  pickupPickerOpen.value = false
  if (selectedPickupPoint.value?.id === id) return
  pickupPointChoice.value = id
  reviewedQuote.value = null
  lastSubmission = undefined
  void loadQuote(true)
}

function toggleWallet() {
  if (busy.value || quoting.value || walletBalanceCents.value <= 0) return
  useWallet.value = !useWallet.value
  reviewedQuote.value = null
  lastSubmission = undefined
  void loadQuote()
}

function checkoutDraft(): CheckoutDraft | undefined {
  if (!hasDestination.value || !chosen.value.length) return
  const storeIds = new Set(chosen.value.map(item => item.storeId))
  const base: CheckoutDraft = {
    fulfillment_mode: fulfillmentMode.value,
    use_wallet: useWallet.value,
    points_to_use: pointsToUse.value,
    coupon_id: couponId.value || undefined,
    items: chosen.value.map(item => ({
      product_id: item.productId,
      ...(item.specId ? { spec_id: item.specId } : {}),
      quantity: item.quantity,
    }))
      .sort((left, right) => left.product_id.localeCompare(right.product_id)),
    delivery_slots: fulfillmentMode.value === 'delivery'
      ? Object.fromEntries(Object.entries(selectedSlots.value).filter(([id]) => storeIds.has(id)).sort())
      : {},
  }
  if (fulfillmentMode.value === 'pickup' && selectedPickupPoint.value) {
    base.pickup_point_id = selectedPickupPoint.value.id
    if (recipient.value) base.address_id = recipient.value.id
    if (pickupContactName.value.trim()) base.pickup_contact_name = pickupContactName.value.trim()
    if (/^\+?[0-9][0-9 -]{6,30}$/.test(pickupContactPhone.value.trim())) {
      base.pickup_contact_phone = pickupContactPhone.value.trim()
    }
  } else if (recipient.value) {
    base.address_id = recipient.value.id
  }
  return base
}

function checkoutErrorCode(reason: unknown) {
  if (!(reason instanceof ConsumerApiError)) return ''
  return reason.checkout?.code || reason.code || ''
}

function isStackablePointsConflict(reason: unknown, stackable: boolean, usedPoints: number) {
  if (!stackable || usedPoints <= 0) return false
  if (!(reason instanceof ConsumerApiError) || reason.status !== 409) return false
  const code = checkoutErrorCode(reason)
  return code === 'points_unavailable' || code === 'discount_conflict'
}

function pointsConflictMessage(reason: ConsumerApiError, hasCoupon: boolean) {
  const code = checkoutErrorCode(reason)
  if (hasCoupon) {
    return code === 'discount_conflict'
      ? '优惠冲突，已保留券'
      : '积分不可用，已保留券'
  }
  return code === 'discount_conflict'
    ? '抵扣冲突，已取消积分'
    : '积分不可用，已取消抵扣'
}

async function loadQuote(resetSelections = false, allowPointsRecovery = true) {
  const sequence = ++quoteSequence
  if (resetSelections) {
    selectedSlots.value = {}
    openSlotStore.value = ''
  }
  let draft = checkoutDraft()
  const key = draft ? JSON.stringify(draft.items) : ''
  if (key !== quoteItemsKey) {
    reviewedQuote.value = null
    quoteItemsKey = key
    pointsToUse.value = 0
    couponId.value = ''
    couponTouched.value = false
    draft = checkoutDraft()
  }
  quote.value = null
  quoteError.value = ''
  quoteProblem.value = undefined
  quoting.value = !!draft
  if (!draft) return
  const requestedPoints = draft.points_to_use || 0
  const access = token()
  if (!access) {
    quoting.value = false
    return showLogin(true)
  }
  try {
    const result = await fetchCheckoutQuote(draft)
    if (sequence !== quoteSequence) return
    if (access !== token()) {
      if (!token()) return showLogin(true)
      return void loadCheckout()
    }
    const resultStackable = !!result.coupon_points_stackable
    couponPointsStackable.value = resultStackable
    const serverLimit = Math.max(0, Number(result.points_limit) || 0)
    const pointsExceeded = requestedPoints > 0 && (
      requestedPoints > serverLimit
      || (!resultStackable && !!draft.coupon_id)
      || (result.points_applied != null && result.points_applied < requestedPoints)
    )
    if (pointsExceeded) {
      pointsToUse.value = 0
      lastSubmission = undefined
      if (allowPointsRecovery) {
        uni.showToast({
          title: !resultStackable && draft.coupon_id
            ? '无法叠加，已保留券'
            : '超出上限，已取消积分',
          icon: 'none',
          duration: 3000,
        })
        void loadQuote(false, false)
        return
      }
      showQuoteError(new ConsumerApiError(409, '已选积分超出当前上限，请重新报价', '', { code: 'points_unavailable' }))
      return
    }
    quote.value = result
    if (result.total_amount !== null && !reviewedQuote.value) reviewedQuote.value = result
    selectedSlots.value = Object.fromEntries(Object.entries(selectedSlots.value).filter(([id]) =>
      result.stores.some(store => store.store_id === id && store.mode === 'local')))
    if (!couponTouched.value && !couponId.value && !pointsToUse.value && autoCouponItemsKey !== key) {
      autoCouponItemsKey = key
      void autoSelectBestCoupon(key)
    }
  } catch (reason) {
    if (sequence === quoteSequence) {
      const gate = membershipRequiredError(reason)
      if (gate.blocked) {
        membershipBlocked.value = true
        membershipSuspended.value = gate.suspended
        quote.value = null
        quoteError.value = ''
      } else if (policyConfirmationRequired(reason)) showPolicyRequired()
      else if (reason instanceof ConsumerApiError && reason.status === 401) {
        if (!token()) showLogin(true)
        else void loadCheckout()
      }
      else if (allowPointsRecovery && isStackablePointsConflict(reason, couponPointsStackable.value, requestedPoints)) {
        pointsToUse.value = 0
        lastSubmission = undefined
        uni.showToast({ title: pointsConflictMessage(reason as ConsumerApiError, !!draft.coupon_id), icon: 'none', duration: 3000 })
        void loadQuote(false, false)
      }
      else showQuoteError(reason)
    }
  } finally {
    if (sequence === quoteSequence) quoting.value = false
  }
}

function refreshQuote() {
  if (!busy.value && !loading.value && !quoting.value) void loadCheckout()
}

function showQuoteError(reason: unknown) {
  quote.value = null
  quoteProblem.value = reason instanceof ConsumerApiError ? reason.checkout : undefined
  quoteError.value = reason instanceof Error ? reason.message : '报价失败，请重试'
}

async function recoverCheckout() {
  if (busy.value || quoting.value || loading.value) return
  const problem = quoteProblem.value
  switch (problem?.code) {
    case 'address_unavailable':
      await loadCheckout()
      if (needsLogin.value || loadError.value) return
      return openAddressPicker()
    case 'address_out_of_range': return openAddressPicker()
    case 'product_unavailable':
    case 'product_sold_out':
    case 'insufficient_stock': return backToShopping()
    case 'slot_required':
    case 'slot_unavailable':
    case 'no_slots':
    case 'delivery_paused': {
      await loadQuote()
      const index = quote.value?.stores.findIndex(store => store.store_id === problem.store_id) ?? -1
      const store = quote.value?.stores[index]
      if (store?.slots.length) openSlotStore.value = store.store_id
      if (index >= 0) scrollTo('#checkout-store-' + index)
      return
    }
    case 'delivery_changed':
      return loadQuote(true)
    case 'points_unavailable':
      pointsToUse.value = 0
      return loadQuote(false, false)
    case 'coupon_minimum':
    case 'coupon_unavailable':
      couponId.value = ''
      return loadQuote()
    case 'discount_conflict':
      if (couponPointsStackable.value && pointsToUse.value > 0) {
        pointsToUse.value = 0
        return loadQuote(false, false)
      }
      couponId.value = ''
      return loadQuote()
    default: return refreshQuote()
  }
}

async function autoSelectBestCoupon(itemsKey: string) {
  try {
    const wallet = await fetchCouponWallet()
    if (couponTouched.value || couponId.value || pointsToUse.value || quoteItemsKey !== itemsKey) return
    const best = pickBestCouponId(wallet, chosen.value)
    if (!best) return
    couponId.value = best
    await loadQuote()
  } catch {
    // Non-blocking: auto coupon recommendation should never break checkout.
  }
}

function togglePoints() {
  const currentPoints = pointsToUse.value || quote.value?.points_applied || 0
  if (busy.value || quoting.value || (!currentPoints && !quote.value?.points_limit)) return
  couponTouched.value = true
  pointsToUse.value = currentPoints ? 0 : (quote.value?.points_limit || 0)
  if (pointsToUse.value && !couponPointsStackable.value) couponId.value = ''
  void loadQuote()
}

function chooseCoupon(id: string) {
  if (busy.value || quoting.value || couponId.value === id) return
  couponTouched.value = true
  couponId.value = id
  if (!couponPointsStackable.value && id) pointsToUse.value = 0
  void loadQuote()
}

function addressesPage() {
  if (!busy.value) uni.navigateTo({ url: '/pages/address/index' })
}

function addNewAddress() {
  if (busy.value) return
  uni.navigateTo({
    url:'/pages/address/edit?checkout=1',
    events:{ checkoutAddressSaved(id: string) {
      addressChoice.value = id
      addressPickerOpen.value = false
      selectedSlots.value = {}
      openSlotStore.value = ''
    } },
  })
}

function scrollTo(selector: string) {
  void nextTick(() => {
    const query = uni.createSelectorQuery()
    query.select(selector).boundingClientRect()
    query.select('.checkout-nav').boundingClientRect()
    query.selectViewport().scrollOffset(() => {})
    query.exec(([target, header, viewport]) => {
      if (target && viewport) {
        const scrollTop = Math.max(0, target.top + viewport.scrollTop - (header?.height ?? 0) - 8)
        uni.pageScrollTo({ scrollTop, duration:220 })
      }
    })
  })
}

function openAddressPicker() {
  if (!addresses.value.length) return addNewAddress()
  addressPickerOpen.value = true
  scrollTo('#checkout-address')
}

function chooseAddress(id: string) {
  if (busy.value || loading.value || !addresses.value.some(address => address.id === id)) return
  addressPickerOpen.value = false
  if (recipient.value?.id === id) return
  addressChoice.value = id
  void loadQuote(true)
}

function toggle(id: string) {
  if (isDirect.value || busy.value || loading.value || !selected.value) return
  selected.value = selected.value.includes(id) ? selected.value.filter(value => value !== id) : [...selected.value, id]
  void loadQuote()
}

function toggleSlots(storeId: string) {
  if (busy.value || quoting.value) return
  openSlotStore.value = openSlotStore.value === storeId ? '' : storeId
}

function deliveryWarning(store: StoreQuote) {
  switch (store.delivery_issue) {
    case 'address_out_of_range': return '当前地址超出本店配送范围。'
    case 'slot_unavailable': return store.slots.length ? '原配送时段已满或不可用，请重新选择。'
      : '原配送时段已不可用，暂时没有可预约时段。'
    case 'delivery_paused': return '本店暂时停止接收配送订单。'
    default: return '目前没有可预约的配送时段，可稍后刷新。'
  }
}

function acceptQuote() {
  if (quote.value && priceChanges.value) reviewedQuote.value = quote.value
}

function runPrimaryAction() {
  const store = pendingDelivery.value
  switch (primaryAction.value) {
    case 'placed': return showPlacedOrder()
    case 'addAddress': return addNewAddress()
    case 'choosePickup':
      if (eligiblePickupPoints.value.length) {
        pickupPickerOpen.value = true
        return scrollTo('#checkout-address')
      }
      uni.showToast({
        title: pickupRestrictionNote.value || '当前门店暂未开放自提，已为您切换为送货上门',
        icon: 'none',
        duration: 2400,
      })
      return switchFulfillmentMode('delivery')
    case 'changeAddress': return openAddressPicker()
    case 'browse': return backToShopping()
    case 'items': return scrollTo('#checkout-items')
    case 'review': return scrollTo('#checkout-price-changes')
    case 'slots':
    case 'delivery':
      if (!store || !quote.value) return
      if (store.slots.length) openSlotStore.value = store.store_id
      return scrollTo('#checkout-store-' + quote.value.stores.indexOf(store))
    case 'refresh':
    case 'refreshSlots': return refreshQuote()
    case 'recover': return void recoverCheckout()
    case 'submit': return void submit()
  }
}

function slotLabel(store: StoreQuote) {
  const slot = store.slots.find(item => item.id === store.selected_slot_id)
  return slot ? deliveryWindowLabel(slot) + ' · 北京时间' : '请选择配送时段'
}

function selectSlot(store: StoreQuote, slotId: string) {
  if (busy.value || !store.slots.some(slot => slot.id === slotId)) return
  openSlotStore.value = ''
  selectedSlots.value = { ...selectedSlots.value, [store.store_id]: slotId }
  void loadQuote()
}

function openLogin() {
  if (entry.value.mode === 'invalid' || openingLogin) return
  loginRequested = true
  openingLogin = true
  uni.navigateTo({
    url: checkoutLoginUrl(entry.value, sessionExpired.value) + (policyRequired.value ? '&policy=1' : ''),
    fail: () => { uni.showToast({ title:'登录页打开失败，请重试', icon:'none' }) },
    complete: () => { openingLogin = false },
  })
}

function showLogin(expired = false) {
  needsLogin.value = true
  policyRequired.value = false
  if (expired) sessionExpired.value = true
  if (!loginRequested) openLogin()
}

function showPolicyRequired() {
  needsLogin.value = true
  policyRequired.value = true
}

function onMembershipActivated() {
  membershipBlocked.value = false
  membershipSuspended.value = false
  couponTouched.value = false
  autoCouponItemsKey = ''
  void loadCheckout()
}

async function loadCheckout() {
  if (busy.value || loading.value || placedOrderId.value) return
  const checkoutEntry = entry.value
  if (checkoutEntry.mode === 'invalid') return
  const access = token()
  if (!access) return showLogin(!!activeToken)
  const addressBefore = recipient.value
  loginRequested = false
  needsLogin.value = false
  policyRequired.value = false
  membershipBlocked.value = false
  membershipSuspended.value = false
  sessionExpired.value = false
  loadError.value = ''
  availabilityError.value = false
  ++quoteSequence
  quote.value = null
  quoteError.value = ''
  quoteProblem.value = undefined
  loading.value = true
  void paymentCapabilities().then(result => { paymentEnabled.value = result.wechat_pay_enabled })
    .catch(() => { paymentEnabled.value = null })
  try {
    const [lines, list, account, pointsResp] = await Promise.all([
      loadItems(checkoutEntry),
      fetchAddresses(),
      access === activeToken ? activeAccount : fetchMe().then(result => result.id),
      fetchPublicPickupPoints().catch(() => ({ items: [] as PickupPointItem[] })),
    ])
    if (access !== token()) return
    pickupPoints.value = pointsResp.items.filter(pt => pt.is_active !== false)
    if (pickupPoints.value.length && !pickupPoints.value.some(pt => pt.id === pickupPointChoice.value)) {
      pickupPointChoice.value = pickupPoints.value[0].id
    }
    const accountChanged = !!activeAccount && activeAccount !== account
    if (accountChanged) {
      reviewedQuote.value = null
      pointsToUse.value = 0
      couponId.value = ''
      couponTouched.value = false
      couponPointsStackable.value = false
      addressChoice.value = ''
      addressPickerOpen.value = false
      note.value = ''
      lastSubmission = undefined
    } else if (!addressChoice.value && addressBefore) {
      addressChoice.value = addressBefore.id
    }
    activeAccount = account
    activeToken = access
    const previous = selected.value
    items.value = lines.filter(item => item.availability === 'available')
    addresses.value = list
    selected.value = items.value.filter(item => {
      const key = cartLineKey(item.productId, item.specId)
      return previous === null || previous.includes(key) || previous.includes(item.productId)
    }).map(item => cartLineKey(item.productId, item.specId))
    if (eligiblePickupPoints.value.length && !eligiblePickupPoints.value.some(pt => pt.id === pickupPointChoice.value)) {
      pickupPointChoice.value = eligiblePickupPoints.value[0].id
    } else if (!eligiblePickupPoints.value.length) {
      pickupPointChoice.value = ''
    }
    const address = recipient.value
    const changedArea = accountChanged || addressBefore?.id !== address?.id || addressBefore?.province !== address?.province
      || addressBefore?.city !== address?.city || addressBefore?.district !== address?.district
    void loadQuote(changedArea)
  } catch (reason) {
    quoting.value = false
    if (policyConfirmationRequired(reason)) showPolicyRequired()
    else if (reason instanceof ConsumerApiError && reason.status === 401) {
      if (!token()) showLogin(true)
    }
    else {
      availabilityError.value = reason instanceof CheckoutAvailabilityError
      loadError.value = reason instanceof Error ? reason.message : '加载订单资料失败'
    }
  } finally {
    loading.value = false
    const current = token()
    if (current !== access) {
      if (current) void loadCheckout()
      else showLogin(true)
    }
  }
}
class CheckoutAvailabilityError extends Error {}

async function loadItems(checkoutEntry: PurchaseEntry) {
  if (checkoutEntry.mode === 'cart') {
    const lines = await refreshCart(checkoutEntry.productIds)
    if (!checkoutEntry.productIds) return lines
    const requested = new Set(checkoutEntry.productIds)
    const matchesKey = (item: CartItem, keys: Set<string>) =>
      keys.has(cartLineKey(item.productId, item.specId)) || keys.has(item.productId)
    const selectedLines = lines.filter(item => matchesKey(item, requested))
    const expected = new Set(selected.value ?? checkoutEntry.productIds)
    if ([...expected].some(id => !selectedLines.some(item => cartLineKey(item.productId, item.specId) === id || item.productId === id))) {
      throw new CheckoutAvailabilityError('购物车商品已变动，请返回购物车重新选择。')
    }
    const blocked = selectedLines.find(item => matchesKey(item, expected) && item.availability !== 'available')
    if (blocked && blocked.availability !== 'available') {
      throw new CheckoutAvailabilityError('「' + blocked.name + '」' + availabilityLabel[blocked.availability] + '，请返回购物车处理。')
    }
    return selectedLines
  }
  let product
  try {
    product = await fetchProduct(checkoutEntry.productId)
  } catch (reason) {
    if (reason instanceof CatalogApiError && reason.status === 404) throw new CheckoutAvailabilityError('该商品已下架，请返回继续选购。')
    throw reason
  }
  const chosenSpec = checkoutEntry.specId ? product.specs?.find(s => s.id === checkoutEntry.specId && s.is_active) : undefined
  const availStock = chosenSpec ? chosenSpec.stock_quantity : product.stock_quantity
  const stock = productStock(availStock, checkoutEntry.quantity)
  if (stock !== 'available') {
    throw new CheckoutAvailabilityError(stock === 'sold-out' ? '该商品已售罄，请返回继续选购。' : '库存不足，请返回商品详情调整数量。')
  }
  return [purchaseLine(product, checkoutEntry.quantity, chosenSpec?.id)]
}

function photo(item: CartItem) {
  return storefrontPhotos({ id: item.productId, image_url: item.imageUrl })[0]
}
function backToShopping() {
  returnToCheckoutSource(entry.value, 1)
}
onLoad(params => {
  entry.value = parseCheckoutEntry(params)
  if (entry.value.mode === 'invalid') {
    needsLogin.value = false
    loadError.value = '购买链接已失效，请返回重新选择商品。'
  }
})
onShow(() => {
  noteEditing.value = false
  void loadCheckout()
})

function showPlacedOrder(paidDirectly = false) {
  const url = paidDirectly
    ? '/pages/orders/detail?id=' + encodeURIComponent(placedOrderId.value)
    : paymentPageUrl(placedOrderId.value)
  const fallback = '/pages/orders/index?created=' + encodeURIComponent(placedOrderId.value)
  uni.redirectTo({ url, fail: () => uni.reLaunch({ url:fallback }) })
}

async function submit() {
  if (placedOrderId.value) return showPlacedOrder()
  const activeQuote = quote.value
  if (busy.value || loading.value || quoting.value || priceChanges.value || !activeQuote?.quote_token) return
  const input = checkoutDraft()
  if (!input) return
  const draft = { ...input, buyer_note: note.value.trim() }
  const fingerprint = JSON.stringify(draft)
  if (lastSubmission?.fingerprint !== fingerprint) {
    if (activeQuote.expires_at && Date.parse(activeQuote.expires_at) <= Date.now()) {
      showQuoteError(new ConsumerApiError(409, '报价已过期，请重新报价', '', { code: 'quote_expired' }))
      return scrollTo('#checkout-issue')
    }
    lastSubmission = { fingerprint, id: newRequestId() }
  }
  busy.value = true
  let refreshAfterConflict = false
  let recoverPointsConflict = false
  try {
    const productIds = draft.items.map(item => item.product_id)
    const [promotion_tokens, live_tokens] = await Promise.all([promotionTokens(productIds), liveTokens(productIds)])
    const result = await createOrder({
      ...draft, quote_token: activeQuote.quote_token, client_request_id: lastSubmission.id,
      from_cart: entry.value.mode === 'cart', promotion_tokens, live_tokens,
    })
    placedOrderId.value = result.id
    if (entry.value.mode === 'cart') void syncCart().catch(() => {})
    const paidDirectly = result.status === 'paid'
    if (paidDirectly) {
      uni.showToast({
        title: result.pickup_code ? `支付成功 · 自提码 ${result.pickup_code}` : '储值余额支付成功',
        icon: 'success',
        duration: 2400,
      })
    }
    showPlacedOrder(paidDirectly)
  } catch (reason) {
    const gate = membershipRequiredError(reason)
    if (gate.blocked) {
      membershipBlocked.value = true
      membershipSuspended.value = gate.suspended
      return
    }
    if (policyConfirmationRequired(reason)) return showPolicyRequired()
    if (reason instanceof ConsumerApiError && reason.status === 401) {
      if (!token()) showLogin(true)
      else refreshAfterConflict = true
      return
    }
    if (isStackablePointsConflict(reason, !!activeQuote.coupon_points_stackable, draft.points_to_use || 0)) {
      pointsToUse.value = 0
      lastSubmission = undefined
      quote.value = null
      quoteError.value = ''
      quoteProblem.value = undefined
      recoverPointsConflict = true
      uni.showToast({ title: pointsConflictMessage(reason as ConsumerApiError, !!draft.coupon_id), icon: 'none', duration: 3000 })
      return
    }
    if (reason instanceof ConsumerApiError && reason.checkout) {
      if (reason.checkout.code === 'request_conflict') lastSubmission = undefined
      showQuoteError(reason)
      return scrollTo('#checkout-issue')
    }
    if (reason instanceof ConsumerApiError && [404, 409, 422].includes(reason.status)) {
      refreshAfterConflict = true
      if (reason.status === 404) addressChoice.value = ''
    }
    uni.showToast({ title: reason instanceof Error ? reason.message : '创建失败', icon: 'none', duration: 3500 })
  } finally {
    busy.value = false
    if (recoverPointsConflict) void loadQuote(false, false)
    else if (refreshAfterConflict) void loadCheckout()
  }
}
</script>
<style scoped>
.checkout-page {
  --ui-gutter: 8px;
  --ui-header-gutter: 0px;
  --ui-dock-height: 60px;
  padding: 0 8px calc(var(--ui-dock-height) + max(var(--ui-safe-bottom, 0px), env(safe-area-inset-bottom, 0px)) + 16px);
  background: #f5f5f7;
  color: #18181b;
}
.checkout-nav {
  position: sticky;
  top: 0;
  z-index: 22;
  --ui-header-background: #f5f5f7;
  --ui-surface: #ffffff;
  --ui-line: #ececf0;
  background: #f5f5f7;
}
.checkout-member-gate {
  margin: 12px 0;
}
.free-ship-tip {
  display: block;
  margin-top: 6px;
  font-size: 12px;
  color: #15803d;
  font-weight: 600;
}

.shopping-card {
  background: #ffffff;
  border: 1px solid #ececf0;
  border-radius: 14px;
  box-shadow: 0 1px 6px rgba(24, 24, 27, 0.03);
}

.rural-banner {
  position: relative;
  display: flex;
  align-items: center;
  height: 46px;
  min-height: 46px;
  margin: 0 -8px 6px;
  padding: 0 12px;
  border: 0;
  border-radius: 0;
  background: #fff5f6;
  overflow: hidden;
}
.rural-brand-copy {
  position: relative;
  z-index: 2;
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
  padding-right: 34%;
}
.rural-brand-icon {
  display: grid;
  place-items: center;
  flex: none;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #dc2430;
}
.rural-brand-name {
  flex: none;
  color: #dc2430;
  font-size: 15px;
  font-weight: 800;
  line-height: 1.2;
  white-space: nowrap;
}
.rural-slogan {
  color: #6b7280;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.2;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.rural-media-box {
  position: absolute;
  inset: 0;
  z-index: 1;
  width: 100%;
  height: 100%;
  background: transparent;
  overflow: hidden;
  pointer-events: none;
}
.rural-landscape-img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center;
}

.empty-title { color: #19241d; }
.empty-note { color: #5b6d61; }
.checkout-recovery {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 10px;
  margin-top: 14px;
}
.checkout-recovery button,
.continue-button {
  min-width: 120px;
  min-height: var(--ui-tap);
  height: auto;
  margin: 0;
  padding: 8px 18px;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.25;
}
.checkout-recovery .ghost-button,
.continue-button {
  border: 1px solid #dc2430;
  background: #ffffff;
  color: #dc2430;
}
.checkout-recovery .purchase-button {
  border: 0;
  background: #dc2430;
  color: #ffffff;
}
.continue-button { margin-top: 12px; }

.checkout-recovery button::after,
.continue-button::after,
.address-trigger::after,
.address-option::after,
.checkout-action::after,
.summary-title-btn::after,
.quote-retry-link::after,
.checkbox::after,
.slot-picker::after,
.slot-option::after,
.accept-quote-btn::after,
.preview-payment::after,
.submit::after {
  border: 0;
}

.address-section {
  margin-bottom: 8px;
}
.address-card {
  overflow: hidden;
}
.address-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  min-height: 52px;
  margin: 0;
  padding: 8px 10px;
  border: 0;
  border-radius: 0;
  background: #ffffff;
  text-align: left;
  line-height: 1.3;
}
.address-empty {
  min-height: 52px;
}
.address-mark {
  display: grid;
  place-items: center;
  flex: none;
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 0;
  background: transparent;
}
.address-empty .address-mark {
  width: 32px;
  height: 32px;
  border: 1px solid #fecdd3;
  border-radius: 50%;
  background: #fff1f2;
}
.address-pin,
.address-chevron {
  flex: none;
  filter: none;
}
.address-copy {
  flex: 1;
  min-width: 0;
}
.recipient-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
}
.recipient {
  display: block;
  color: #19241d;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.25;
  overflow-wrap: anywhere;
}
.default-address {
  padding: 1px 6px;
  border-radius: 4px;
  background: #fff1f2;
  color: #dc2430;
  font-size: 10.5px;
  font-weight: 700;
}
.place {
  display: block;
  margin-top: 2px;
  color: #6b7280;
  font-size: 12px;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.mail-stripe {
  height: 3px;
  width: 100%;
  background: repeating-linear-gradient(
    -45deg,
    #dc2430 0 12px,
    #ffffff 12px 18px,
    #f59e0b 18px 30px,
    #ffffff 30px 36px
  );
}

.address-options {
  margin-top: 6px;
  padding: 8px 10px 10px;
}
.address-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: var(--ui-tap);
  margin: 4px 0;
  padding: 8px 10px;
  border: 1px solid #ececf0;
  border-radius: 10px;
  background: #ffffff;
  text-align: left;
  line-height: 1.35;
}
.address-option.picked {
  border-color: #dc2430;
  background: #fff5f6;
}
.address-option-copy {
  flex: 1;
  min-width: 0;
}
.address-check {
  flex: none;
  color: #dc2430;
  font-weight: 800;
}
.address-option-actions {
  display: flex;
  gap: 8px;
  margin-top: 8px;
}
.address-option-actions .checkout-action {
  flex: 1;
}

.store-cards {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.store-card {
  padding: 4px 10px 6px;
}
.store-card-head {
  display: flex;
  align-items: center;
  gap: 5px;
  min-height: 28px;
  height: 28px;
  border-bottom: 1px solid #eef4ef;
  color: #19241d;
  font-size: 13px;
  font-weight: 700;
}
.store-card-name {
  min-width: 0;
  overflow-wrap: anywhere;
}
.store-items {
  display: flex;
  flex-direction: column;
}
.item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 0;
  border-bottom: 1px solid #f0f5f1;
}
.item:last-child {
  border-bottom: 0;
}
.item-photo-wrap {
  position: relative;
  flex: none;
  width: 54px;
  height: 54px;
}
.item-photo {
  width: 54px;
  height: 54px;
  border: 1px solid #e7f0e9;
  border-radius: 8px;
  background: #f4f9f5;
  overflow: hidden;
}
.checkbox {
  position: absolute;
  top: 3px;
  left: 3px;
  z-index: 2;
  width: 18px;
  height: 18px;
  margin: 0;
  padding: 0;
  border: 1.5px solid #6b8072;
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.92);
  color: #ffffff;
  font-size: 11px;
  font-weight: 800;
  line-height: 15px;
  text-align: center;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.16);
}
.checkbox.checked {
  border-color: #dc2430;
  background: #dc2430;
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.85);
}
.item-info {
  flex: 1;
  min-width: 0;
}
.item-name {
  display: block;
  color: #19241d;
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.item-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
}
.item-spec {
  color: #67796d;
  font-size: 11px;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.item-origin {
  max-width: 100%;
  box-sizing: border-box;
  padding: 1px 5px;
  border-radius: 4px;
  background: #e8f6ec;
  color: #197239;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1.3;
  overflow-wrap: anywhere;
}
.item-amount {
  flex: none;
  text-align: right;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.unit-price {
  display: block;
  color: #dc2430;
  font-size: 15px;
  font-weight: 800;
  line-height: 1.2;
}
.item-qty {
  display: block;
  margin-top: 3px;
  color: #67796d;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
}

.store-delivery {
  padding-top: 2px;
  border-top: 1px solid #eef4ef;
}
.delivery-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 28px;
  padding: 4px 0;
  font-size: 12px;
}
.delivery-row-left,
.delivery-row-right {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}
.delivery-label {
  flex: none;
  color: #5b6d61;
  font-size: 12px;
  font-weight: 600;
}
.delivery-mode {
  color: #19241d;
  font-size: 12px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.delivery-fee {
  flex: none;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.delivery-fee-pending {
  flex: none;
  color: #6e8074;
  font-size: 12px;
  font-weight: 600;
}
.delivery-warning {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 8px;
  margin: 4px 0;
  padding: 7px 9px;
  border: 1px solid #f2c38f;
  border-radius: 8px;
  background: #fff6eb;
  color: #a6460b;
  font-size: 12px;
  line-height: 1.4;
}
.delivery-warning-text {
  flex: 1 1 136px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.store-unselected {
  display: block;
  padding: 4px 0;
  color: #7c8d82;
  font-size: 12px;
}

.checkout-action {
  flex: none;
  min-height: 32px;
  max-width: 100%;
  margin: 0;
  padding: 4px 12px;
  border: 1px solid #dc2430;
  border-radius: 999px;
  background: #ffffff;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
  line-height: 1.25;
}
.checkout-action.warning-action {
  border-color: #df6b1d;
  background: #ffffff;
  color: #b84b0c;
}
.checkout-action[disabled] {
  border-color: #dfece2;
  background: #f1f5f2;
  color: #7c8d82;
}

.slot-section {
  border-top: 1px solid #f0f5f1;
}
.slot-picker {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 28px;
  margin: 0;
  padding: 4px 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  text-align: left;
  line-height: 1.3;
}
.slot-picker-right {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex: 1;
  min-width: 0;
}
.slot-picker-text {
  color: #167338;
  font-size: 12px;
  font-weight: 600;
  text-align: right;
  overflow-wrap: anywhere;
}
.slot-options {
  box-sizing: border-box;
  margin: 4px 0;
  border: 1px solid #d5eadb;
  border-radius: 10px;
  background: #ffffff;
}
.slot-option {
  box-sizing: border-box;
  display: flex;
  justify-content: space-between;
  align-items: center;
  min-height: 48px;
  height: 48px;
  margin: 0;
  padding: 0 12px;
  border-bottom: 1px solid #edf4ef;
  border-radius: 0;
  background: transparent;
  color: #19241d;
  font-size: 13px;
  line-height: 1.3;
}
.slot-option.picked {
  background: #edf8f0;
  color: #dc2430;
  font-weight: 700;
}

.quote-message {
  margin-top: 8px;
  padding: 9px 12px;
  color: #5b6d61;
  font-size: 12.5px;
  line-height: 1.4;
}
.quote-error {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  border-color: #f2c38f;
  background: #fff6eb;
  color: #a6460b;
}
.quote-error-text {
  flex: 1 1 160px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.price-changes {
  margin-top: 8px;
  padding: 10px 12px;
  border-color: #f2be85;
  background: #fff6eb;
  color: #2b1d12;
}
.change-heading {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 8px;
}
.change-heading-copy {
  flex: 1;
  min-width: 0;
}
.change-title,
.change-caption,
.change-store-name {
  display: block;
  overflow-wrap: anywhere;
}
.change-title {
  color: #b84b0c;
  font-size: 14px;
  font-weight: 800;
}
.change-caption {
  margin-top: 2px;
  color: #845435;
  font-size: 12px;
}
.change-shop {
  padding: 6px 0;
  border-top: 1px solid #f5d8b8;
}
.change-store-name {
  color: #2b1d12;
  font-size: 12.5px;
  font-weight: 700;
}
.change-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 4px 10px;
  min-width: 0;
  margin-top: 4px;
  font-size: 12.5px;
}
.change-row-label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.change-values {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 8px;
  font-variant-numeric: tabular-nums;
}
.change-before {
  color: #8b6a52;
  text-decoration: line-through;
}
.change-after {
  color: #c9460b;
  font-weight: 800;
}
.change-total {
  margin: 0 0 10px;
  padding-top: 7px;
  border-top: 1px solid #f5d8b8;
  color: #2b1d12;
  font-weight: 800;
}
.accept-quote-btn {
  width: 100%;
  min-height: 38px;
  margin: 0;
  padding: 6px 14px;
  border: 0;
  border-radius: 999px;
  background: #dc2430;
  color: #ffffff;
  font-size: 13.5px;
  font-weight: 700;
  line-height: 1.25;
}

.note-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 36px;
  padding: 2px 0;
  border-top: 1px solid #f0f5f1;
}
.note-label {
  flex: none;
  color: #19241d;
  font-size: 13px;
  font-weight: 600;
}
.note-input {
  flex: 1;
  min-width: 0;
  height: 34px;
  line-height: 34px;
  color: #19241d;
  font-size: 12.5px;
  text-align: right;
  background: transparent;
}

.summary {
  margin-top: 8px;
  padding: 10px 12px;
}
.summary-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.summary-title-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  line-height: 1.3;
}
.summary-title {
  color: #19241d;
  font-size: 14px;
  font-weight: 800;
}
.quote-retry-link {
  margin: 0;
  padding: 2px 6px;
  border: 0;
  background: transparent;
  color: #dc2430;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.quote-retry-link[disabled] {
  color: #829488;
}
.summary-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  color: #5b6d61;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}
.summary-row + .summary-row {
  margin-top: 5px;
}
.summary-value {
  color: #19241d;
  font-weight: 600;
}
.summary-discount {
  color: #16803d;
  font-weight: 700;
}
.summary-pending {
  color: #c45d14;
  font-size: 12.5px;
  font-weight: 600;
}
.summary-total {
  margin-top: 7px;
  padding-top: 7px;
  border-top: 1px solid #edf4ef;
  color: #19241d;
  font-size: 13.5px;
  font-weight: 700;
}
.purchase-amount {
  color: #dc2430;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.summary-total .purchase-amount {
  font-size: 17px;
}

.banner {
  margin-top: 8px;
  padding: 9px 12px;
  border: 1px solid #ececf0;
  border-radius: 12px;
  background: #ffffff;
  color: #6b7280;
  font-size: 11.5px;
  line-height: 1.5;
}
.banner text {
  display: block;
}
.preview-payment {
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  margin: 2px 0 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: #dc2430;
  font-size: 12.5px;
  font-weight: 700;
}

.bottom-confirm {
  position: fixed;
  inset: auto 0 0;
  z-index: 25;
  max-width: var(--ui-max-width, 760px);
  margin-inline: auto;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: calc(var(--ui-dock-height) + max(var(--ui-safe-bottom, 0px), env(safe-area-inset-bottom, 0px)));
  padding: 6px 12px calc(6px + max(var(--ui-safe-bottom, 0px), env(safe-area-inset-bottom, 0px)));
  border-top: 1px solid #ececf0;
  background: #ffffff;
  box-shadow: 0 -2px 10px rgba(24, 24, 27, 0.05);
}
.total-block {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}
.total-inline-row {
  display: flex;
  align-items: baseline;
  gap: 5px;
  flex-wrap: wrap;
}
.total-label {
  color: #5b6d61;
  font-size: 12px;
  line-height: 1.25;
}
.total-count {
  color: #36473c;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.3;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.total-saved {
  margin-top: 2px;
  color: #dc2430;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.25;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.total {
  font-size: 20px;
  line-height: 1.15;
  white-space: nowrap;
}
.total-compact {
  font-size: 16px;
  line-height: 1.2;
  white-space: nowrap;
}
.total-sub {
  margin-top: 2px;
  color: #6c7e72;
  font-size: 11px;
  line-height: 1.3;
}
.total-hint {
  color: #5b6d61;
  font-size: 12.5px;
  font-weight: 700;
  line-height: 1.3;
}
.total-hint.address-warning,
.total-hint.review-warning,
.total-hint.pending-warning {
  color: #c94e0e;
}
.submit {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 48%;
  min-width: 138px;
  max-width: 52%;
  min-height: 46px;
  height: 46px;
  margin: 0;
  padding: 0 14px;
  border: 0;
  border-radius: 999px;
  background: #dc2430;
  color: #ffffff;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.2;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
.submit[disabled] {
  border: 1px solid #e5e7eb;
  background: #f3f4f6;
  color: #9ca3af;
}

@media (max-width: 350px) {
  .rural-banner {
    padding: 0 10px;
  }
  .rural-brand-copy {
    gap: 4px;
    padding-right: 30%;
  }
  .rural-brand-name {
    font-size: 14px;
  }
  .rural-slogan {
    font-size: 10px;
  }
  .store-card {
    padding: 4px 8px 6px;
  }
  .item {
    gap: 7px;
  }
  .item-photo-wrap,
  .item-photo {
    width: 50px;
    height: 50px;
  }
  .unit-price {
    font-size: 14px;
  }
  .bottom-confirm {
    gap: 6px;
    padding-left: 10px;
    padding-right: 10px;
  }
  .total-label {
    font-size: 11px;
  }
  .total-count {
    font-size: 12px;
  }
  .total-saved {
    font-size: 10.5px;
  }
  .total {
    font-size: 17px;
  }
  .submit {
    width: 48%;
    min-width: 120px;
    padding: 0 10px;
    font-size: 13px;
  }
}

/* Fulfillment switch & local pickup card */
.fulfillment-switch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  padding: 5px;
  margin-bottom: 8px;
}
.fulfillment-tab {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  padding: 8px 6px;
  border-radius: 10px;
  border: 1px solid transparent;
  background: transparent;
  color: #52525b;
  line-height: 1.25;
}
.fulfillment-tab::after {
  border: 0;
}
.fulfillment-tab.active {
  background: #fff5f6;
  border-color: rgba(220, 36, 48, 0.28);
  color: #b91c1c;
}
.fulfillment-tab-top {
  display: flex;
  align-items: center;
  gap: 4px;
}
.fulfillment-tab-title {
  font-size: 13px;
  font-weight: 700;
}
.fulfillment-tab-sub {
  font-size: 11px;
  color: #71717a;
}
.fulfillment-tab.active .fulfillment-tab-sub {
  color: #991b1b;
}
.fulfillment-free-pill {
  padding: 1px 5px;
  border-radius: 999px;
  background: #15803d;
  color: #ffffff;
  font-size: 10px;
  font-weight: 700;
}
.pickup-card {
  border-color: rgba(21, 128, 61, 0.22);
  background: linear-gradient(180deg, #f6fef9 0%, #ffffff 42%);
}
.pickup-badge {
  padding: 2px 6px;
  border-radius: 999px;
  background: #dcfce7;
  color: #166534;
  font-size: 10px;
  font-weight: 700;
  white-space: nowrap;
}
.pickup-hours {
  display: block;
  margin-top: 3px;
  font-size: 11px;
  color: #15803d;
  font-weight: 500;
}
.pickup-contact-bar {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
  padding: 8px 12px 10px;
  border-top: 1px dashed #e5e7eb;
}
.pickup-contact-field {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.pickup-contact-label {
  flex: none;
  font-size: 12px;
  color: #6b7280;
}
.pickup-contact-input {
  flex: 1;
  min-width: 0;
  height: 28px;
  padding: 0 8px;
  border-radius: 8px;
  background: #f4f4f5;
  font-size: 12px;
  color: #18181b;
}

/* Stored-value wallet card */
.wallet-pay-card {
  margin-top: 8px;
  padding: 12px;
}
.wallet-pay-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.wallet-pay-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.wallet-pay-title-row {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.wallet-pay-title {
  font-size: 14px;
  font-weight: 700;
  color: #18181b;
}
.wallet-balance-pill {
  padding: 2px 7px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-size: 11px;
  font-weight: 700;
}
.wallet-empty-pill {
  padding: 2px 7px;
  border-radius: 999px;
  background: #f4f4f5;
  color: #71717a;
  font-size: 11px;
  font-weight: 600;
}
.wallet-pay-tip {
  font-size: 11.5px;
  color: #71717a;
  line-height: 1.4;
}
.wallet-pay-tip.ok {
  color: #15803d;
  font-weight: 600;
}
.wallet-pay-tip.mixed {
  color: #b45309;
  font-weight: 600;
}
.wallet-toggle-btn {
  flex: none;
  min-width: 78px;
  height: 32px;
  line-height: 30px;
  padding: 0 12px;
  border-radius: 999px;
  border: 1px solid #d4d4d8;
  background: #ffffff;
  color: #3f3f46;
  font-size: 12px;
  font-weight: 700;
}
.wallet-toggle-btn::after {
  border: 0;
}
.wallet-toggle-btn.on {
  border-color: #15803d;
  background: #15803d;
  color: #ffffff;
}
.wallet-topup-link {
  flex: none;
  padding: 0 8px;
  height: 30px;
  line-height: 30px;
  background: transparent;
  color: #dc2430;
  font-size: 12px;
  font-weight: 700;
}
.wallet-topup-link::after {
  border: 0;
}
</style>
