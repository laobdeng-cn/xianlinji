<template>
  <view class="detail-page ui-page">
    <!-- 顶部返回导航（顶图悬浮磨砂，滚动后切换为实底白栏防止遮挡正文） -->
    <view class="float-nav" :class="{ 'float-nav--solid': navSolid }" :style="{ paddingTop: navTop + 'px' }">
      <view class="float-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="float-back" :class="{ 'float-back--solid': navSolid }" aria-label="返回" @tap="back">
          <view class="back-chevron" :class="{ 'back-chevron--solid': navSolid }" aria-hidden="true" />
        </button>
        <text v-if="navSolid" class="float-nav-title">{{ product?.name || '商品详情' }}</text>
        <view v-if="navSolid" class="float-nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <!-- 加载态 -->
    <view v-if="loading" class="detail-state" aria-label="正在加载商品">
      <view class="sk-hero" />
      <view class="detail-body">
        <view class="detail-card sk-card">
          <view class="sk-line sk-line--lg" />
          <view class="sk-line" />
          <view class="sk-line sk-line--short" />
        </view>
      </view>
    </view>

    <!-- 读取失败态 -->
    <view v-else-if="!product && !unavailable" class="detail-state detail-state--pad">
      <view class="detail-card empty-box" role="status">
        <text class="empty-title">暂时无法查看商品</text>
        <text class="empty-note">{{ error }}</text>
        <view class="empty-actions">
          <button class="btn-outline" @tap="back">{{ fromCart ? '返回菜篮子' : '返回' }}</button>
          <button v-if="productId" class="btn-primary" @tap="load()">重新加载</button>
        </view>
      </view>
    </view>

    <!-- 主详情视图 -->
    <template v-else>
      <!-- 1:1 全宽沉浸式主图轮播 -->
      <view v-if="product" class="hero-gallery">
        <swiper v-if="photos.length > 1" class="hero-swiper" :current="activePhoto" @change="updatePhoto">
          <swiper-item v-for="(photo, index) in photos" :key="photo" @tap="previewPhoto(index)">
            <ProductCover :src="photo" :name="product.name" :emoji-size="138" class="cover-fill" />
          </swiper-item>
        </swiper>
        <view v-else class="hero-swiper" @tap="previewPhoto(0)">
          <ProductCover :src="photos[0]" :name="product.name" :emoji-size="138" class="cover-fill" />
        </view>

        <view v-if="photos.length > 1" class="hero-dots" aria-hidden="true">
          <view
            v-for="(photo, index) in photos"
            :key="photo"
            class="hero-dot"
            :class="{ 'hero-dot--active': activePhoto === index }"
          />
        </view>
        <text v-if="photos.length" class="hero-count">{{ activePhoto + 1 }} / {{ photos.length }}</text>
      </view>

      <!-- 已下架头图 -->
      <view v-else class="hero-gallery hero-gallery--off" role="status">
        <image class="cover-fill off-backdrop" src="/static/storefront/sample-farm.jpg" mode="aspectFill" aria-hidden="true" />
        <view class="off-overlay">
          <text class="off-title">商品已下架</text>
        </view>
      </view>

      <view class="detail-body">
        <!-- 核心价格 + 标题 + 规格配送保障白卡 -->
        <view v-if="product" class="detail-card summary-card">
          <view class="price-row">
            <view class="price-left">
              <view class="price-main">
                <text class="price-yen">¥</text>
                <text class="price-whole">{{ splitPrice(activePrice).whole }}</text>
                <text class="price-frac">{{ splitPrice(activePrice).frac }}</text>
              </view>
              <button v-if="hasDiscount" class="price-old" aria-label="查看优惠说明" @tap="showOffer">
                ¥{{ yuan(activeListPrice || '') }}
              </button>
              <text v-if="hasDiscount && stockState === 'available'" class="tag-red">特惠</text>
              <text v-if="stockState === 'sold-out'" class="tag-sold">已售罄</text>
            </view>

            <view class="price-right">
              <text class="stock-text">库存 {{ activeStock }} {{ unitLabel }}</text>
              <!-- #ifdef MP-WEIXIN -->
              <button class="share-box" open-type="share" aria-label="发给好友">
                <image class="share-icon" src="/static/storefront/icons/detail-share-dark.png" mode="aspectFit" aria-hidden="true" />
                <text class="share-text">发给好友</text>
              </button>
              <!-- #endif -->
              <!-- #ifndef MP-WEIXIN -->
              <button class="share-box" aria-label="发给好友" @tap="copyProductLink">
                <image class="share-icon" src="/static/storefront/icons/detail-share-dark.png" mode="aspectFit" aria-hidden="true" />
                <text class="share-text">发给好友</text>
              </button>
              <!-- #endif -->
            </view>
          </view>

          <view class="title-block">
            <view class="title-row">
              <text v-if="demo || originLabel" class="season-pill">{{ demo ? '当季' : '产地直供' }}</text>
              <text class="product-title">{{ product.name }}</text>
            </view>
            <text v-if="fullSubtitle" class="product-sub">{{ fullSubtitle }}</text>
          </view>

          <!-- 松柏绿产地保障条（40–70 岁用户首屏定心丸） -->
          <button class="detail-trust-strip" aria-label="查看产地与售后保障" @tap="openSection('service')">
            <view class="detail-trust-items">
              <text class="detail-trust-item">✓ 产地直发</text>
              <text class="detail-trust-item">✓ 坏果包赔</text>
              <text class="detail-trust-item">✓ 售后无忧</text>
            </view>
            <text class="detail-trust-more">详情 ›</text>
          </button>

          <!-- P0-3：应季节气预售条 -->
          <view v-if="product.is_presale" class="presale-strip">
            <view class="presale-strip-top">
              <view class="presale-strip-tags">
                <text class="presale-term-pill">{{ product.solar_term || '节气' }}限定预售</text>
                <text class="presale-date">{{ product.presale_ship_date ? '预计 ' + product.presale_ship_date + ' 清晨现摘直发' : '按单现摘 · 应季直发' }}</text>
              </view>
              <button class="presale-remind-btn" :class="{ 'is-reminded': presaleReminded }" :disabled="presaleReminding" @tap="toggleProductRemind">
                {{ presaleReminded ? '已设提醒' : '采摘提醒' }}
              </button>
            </view>
            <view class="presale-bar-row">
              <view class="presale-bar-track">
                <view class="presale-bar-fill" :style="{ width: presaleProgressPct + '%' }" />
              </view>
              <text class="presale-bar-text">已预订 {{ product.presale_sold_count || 0 }} / {{ presaleLimitNum }} 份</text>
            </view>
          </view>

          <button v-if="productCoupons.length" class="coupon-strip" aria-label="领取可用优惠券" @tap="openCouponSheet">
            <text class="coupon-strip-label">领券</text>
            <view class="coupon-strip-tags">
              <text v-for="c in productCoupons.slice(0, 2)" :key="c.id" class="coupon-pill">{{ couponBrief(c) }}</text>
            </view>
            <text class="coupon-strip-cta">{{ claimedIds.size ? '查看' : '领券' }} ›</text>
          </button>

          <view v-if="error || cartAddNote" class="inline-alert" role="status">
            <text class="alert-copy">{{ error || cartAddNote }}</text>
            <button v-if="error" class="alert-link" :disabled="checking || purchasePending" @tap="load(false)">重新核对</button>
            <button v-else class="alert-link" @tap="openCart">查看菜篮子</button>
          </view>

          <view v-if="stockState === 'insufficient'" class="inline-alert" role="status">
            <text class="alert-copy">库存不足，当前最多可购 {{ maxQuantity }} {{ unitLabel }}。</text>
            <button class="alert-link" :disabled="checking || purchasePending" @tap="adjustQuantity">调为 {{ maxQuantity }}</button>
          </view>

          <view class="summary-divider" />

          <!-- 多规格 SKU 选择器 -->
          <view v-if="activeSpecs.length" class="sku-picker">
            <view class="sku-picker-head">
              <text class="sku-picker-title">选择规格</text>
              <text class="sku-picker-chosen">已选：{{ selectedSpec?.label }}</text>
            </view>
            <view class="sku-chips">
              <button
                v-for="spec in activeSpecs"
                :key="spec.id"
                class="sku-chip"
                :class="{ 'sku-chip--active': selectedSpec?.id === spec.id, 'sku-chip--sold': spec.stock_quantity <= 0 }"
                @tap="chooseSpec(spec.id)"
              >
                <text class="sku-chip-label">{{ spec.label }}</text>
                <text class="sku-chip-price">¥{{ yuan(spec.price) }}</text>
                <text v-if="spec.is_default" class="sku-chip-rec">推荐</text>
              </button>
            </view>
          </view>

          <!-- 数量 / 配送 / 保障 3 行 -->
          <view class="info-list">
            <view class="info-row">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/detail-bag-dark.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-label">数量</text>
              </view>
              <text class="info-spec">{{ activeUnit }}</text>
              <view v-if="stockState === 'available' || stockState === 'insufficient'" class="stepper" aria-label="购买数量">
                <button class="step-btn" :disabled="checking || purchasePending || quantity <= 1" aria-label="减少数量" @tap="minus">−</button>
                <text class="step-val">{{ quantity }}</text>
                <button class="step-btn" :disabled="checking || purchasePending || quantity >= maxQuantity" aria-label="增加数量" @tap="plus">+</button>
              </view>
              <text v-else class="info-muted">暂无货</text>
            </view>

            <button class="info-row info-row--tap" aria-label="查看配送说明" @tap="openSection('service')">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/home-srv-truck.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-label">配送</text>
              </view>
              <text class="info-val">{{ shippingPolicyLabel }}</text>
              <view class="chevron-gray" aria-hidden="true" />
            </button>

            <button class="info-row info-row--tap" aria-label="查看售后保障" @tap="openSection('service')">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/home-srv-shield.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-label">保障</text>
              </view>
              <text class="info-val">本地优选 · 新鲜保障 · 支持售后</text>
              <view class="chevron-gray" aria-hidden="true" />
            </button>
          </view>

          <!-- P0-2：私域送礼快捷条（按后端特性开关控制） -->
          <button v-if="stockState === 'available' && socialGiftEnabled" class="gift-entry-bar" @tap="openGiftSheet">
            <view class="gift-entry-left">
              <text class="gift-entry-badge">送礼</text>
              <text class="gift-entry-copy">免问地址送好友 · 领礼即享会员</text>
            </view>
            <text class="gift-entry-cta">送给好友 ›</text>
          </button>
        </view>

        <!-- 商品已下架说明卡 -->
        <view v-else class="detail-card summary-card">
          <text v-if="lastKnownName" class="product-title">{{ lastKnownName }}</text>
          <view class="inline-alert" role="status">
            <text class="alert-copy">{{ store ? '该商品已下架，可进店查看其他在售商品。' : '该商品已下架，原商品链接可能已失效。' }}</text>
          </view>
          <view v-if="!store" class="empty-actions">
            <button class="btn-outline" @tap="back">{{ fromCart ? '返回菜篮子' : '返回' }}</button>
            <button class="btn-primary" @tap="browseProducts">继续选购</button>
          </view>
        </view>

        <!-- 店铺白卡 -->
        <view v-if="store" class="detail-card store-card" @tap="openStore">
          <view class="store-left">
            <view class="store-avatar">
              <ProductCover class="cover-fill" :src="store.logo_url || farmCover" :name="store.name" :emoji-size="34" />
            </view>
            <view class="store-copy">
              <text class="store-name">{{ store.name }}</text>
              <view class="store-loc">
                <image class="loc-pin" src="/static/storefront/icons/mine-srv-pin.png" mode="aspectFit" aria-hidden="true" />
                <text class="store-note">{{ storeSubtitle }}</text>
              </view>
            </view>
          </view>
          <button class="store-btn" @tap.stop="openStore">
            <text>进入店铺</text>
            <view class="chevron-red" aria-hidden="true" />
          </button>
        </view>

        <template v-if="product">
          <!-- 自戎贡耕 · 产地溯源档案卡 -->
          <view v-if="trace.length" class="detail-card trace-archive-card" @tap="openSection('origin')">
            <view class="trace-archive-head">
              <view class="trace-archive-badge">
                <text class="trace-archive-dot" aria-hidden="true" />
                <text class="trace-archive-kicker">自戎贡耕 · 产地溯源档案</text>
              </view>
              <text class="trace-archive-verified">平台核验通过</text>
            </view>
            <view class="trace-archive-grid">
              <view class="trace-archive-cell">
                <text class="trace-archive-label">核心产区</text>
                <text class="trace-archive-val">{{ trace[0].origin }}</text>
              </view>
              <view v-if="trace[0].harvested_on" class="trace-archive-cell">
                <text class="trace-archive-label">采摘日期</text>
                <text class="trace-archive-val">{{ trace[0].harvested_on }}</text>
              </view>
              <view class="trace-archive-cell trace-archive-cell--wide">
                <text class="trace-archive-label">溯源批次编号</text>
                <text class="trace-archive-val trace-mono">{{ trace[0].code }}</text>
              </view>
            </view>
            <text v-if="trace[0].growing" class="trace-archive-story">{{ trace[0].growing }}</text>
          </view>

          <!-- 商品评价白卡 -->
          <view class="detail-card review-card">
            <view class="card-head">
              <text class="card-title">商品评价</text>
              <button class="card-more" @tap="openReviews">
                <text>查看全部</text>
                <view class="chevron-gray" aria-hidden="true" />
              </button>
            </view>

            <view v-if="latestReview" class="review-preview" @tap="openReviews">
              <image v-if="!latestReview.anonymous && latestReview.avatar" class="review-avatar" :src="latestReview.avatar" mode="aspectFill" />
              <view v-else class="review-avatar review-avatar--fallback">
                <image class="fallback-user" src="/static/storefront/icons/tab-mine.png" mode="aspectFit" aria-hidden="true" />
              </view>
              <view class="review-copy">
                <view class="review-byline">
                  <text class="review-author">{{ latestReview.anonymous ? '匿名用户' : (latestReview.author || '会员用户') }}</text>
                  <ReviewStars :value="latestReview.score" />
                  <text class="review-date">{{ reviewTime(latestReview.createdAt) }}</text>
                </view>
                <text v-if="latestReview.comment" class="review-comment">{{ latestReview.comment }}</text>
              </view>
            </view>
            <text v-else-if="reviewsLoaded" class="review-empty">暂无商品评价，下单体验后可分享评价</text>
          </view>

          <!-- 4 栏商品详情 / 产地 / 种植 / 售后白卡 -->
          <view id="product-sections" class="detail-card sections-card">
            <view class="detail-tabs" aria-label="商品详情栏目">
              <button
                v-for="item in sections"
                :key="item.key"
                class="detail-tab"
                :class="{ 'detail-tab--active': activeSection === item.key }"
                :aria-pressed="activeSection === item.key"
                @tap="activeSection = item.key"
              >
                <text>{{ item.label }}</text>
                <view v-if="activeSection === item.key" class="tab-bar" aria-hidden="true" />
              </button>
            </view>

            <view v-if="activeSection === 'details'" class="tab-panel">
              <text class="panel-heading">商品介绍</text>
              <text class="panel-copy">{{ introduction || '商家暂未填写商品介绍。' }}</text>
              <view class="spec-table">
                <view class="spec-tr">
                  <text class="spec-th">商品名称</text>
                  <text class="spec-td">{{ product.name }}</text>
                </view>
                <view v-if="originLabel" class="spec-tr">
                  <text class="spec-th">产地</text>
                  <text class="spec-td">{{ originLabel }}</text>
                </view>
                <view class="spec-tr">
                  <text class="spec-th">规格</text>
                  <text class="spec-td">{{ selectedSpec ? `${selectedSpec.label}（${activeUnit}）` : activeUnit }}</text>
                </view>
                <view v-if="demo" class="spec-tr">
                  <text class="spec-th">保鲜建议</text>
                  <text class="spec-td">建议冷藏保存，尽快食用</text>
                </view>
              </view>
            </view>

            <view v-else-if="activeSection === 'origin'" class="tab-panel">
              <text class="panel-heading">产地信息</text>
              <text class="panel-copy">{{ originLabel || storeLocality || '商家暂未填写产地信息。' }}</text>
              <text v-if="store" class="panel-copy">{{ store.name }}</text>
              <view v-if="farmCover" class="farm-cover">
                <ProductCover class="cover-fill" :src="farmCover" :name="store?.name || product.name" />
              </view>
              <view v-for="batch in trace" :key="batch.id" class="trace-box">
                <text class="trace-title">批次 {{ batch.code }}</text>
                <text class="trace-line">{{ batch.origin }}</text>
                <text v-if="batch.harvested_on" class="trace-line">采摘日期 {{ batch.harvested_on }}</text>
              </view>
            </view>

            <view v-else-if="activeSection === 'growing'" class="tab-panel">
              <text class="panel-heading">种植过程</text>
              <text v-if="!trace.length" class="panel-copy">{{ demo ? '草莓自然成熟后采摘，按批次分拣装箱。' : store?.description || '商家暂未公开种植过程。' }}</text>
              <view v-for="batch in trace" :key="batch.id" class="trace-box">
                <text class="trace-title">{{ batch.code }} · {{ batch.origin }}</text>
                <text class="trace-line">{{ batch.growing }}</text>
                <text v-if="batch.harvested_on" class="trace-line">采摘日期 {{ batch.harvested_on }}</text>
              </view>
            </view>

            <view v-else class="tab-panel">
              <text class="panel-heading">配送与售后</text>
              <text class="panel-copy">可用配送方式、运费和配送范围以结算页实时报价为准。</text>
              <text class="panel-copy">收到农产品后请及时检查，如需售后可在「我的订单」发起申请。</text>
            </view>
          </view>
        </template>
      </view>
    </template>

    <!-- 固定吸底购买操作栏 -->
    <view v-if="!loading && (product || unavailable)" class="purchase-dock ui-fixed">
      <view class="dock-shortcuts">
        <button
          v-if="product"
          class="dock-icon-btn"
          :class="{ 'dock-icon-btn--on': favoriteSaved }"
          :aria-pressed="favoriteSaved"
          :disabled="favoriteChanging"
          @tap="toggleFavorite"
        >
          <image
            class="dock-svg"
            :src="favoriteSaved ? '/static/storefront/icons/detail-star-active.png' : '/static/storefront/icons/detail-star.png'"
            mode="aspectFit"
            aria-hidden="true"
          />
          <text class="dock-label">{{ favoriteSaved ? '已收藏' : '收藏' }}</text>
        </button>

        <!-- #ifdef MP-WEIXIN -->
        <button class="dock-icon-btn" aria-label="联系客服" open-type="contact">
          <image class="dock-svg" src="/static/storefront/icons/mine-srv-headset.png" mode="aspectFit" aria-hidden="true" />
          <text class="dock-label">客服</text>
        </button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="dock-icon-btn" aria-label="联系客服" @tap="openHelp">
          <image class="dock-svg" src="/static/storefront/icons/mine-srv-headset.png" mode="aspectFit" aria-hidden="true" />
          <text class="dock-label">客服</text>
        </button>
        <!-- #endif -->

        <button class="dock-icon-btn" aria-label="查看菜篮子" @tap="openCart">
          <view class="dock-cart-wrap">
            <image class="dock-svg" src="/static/storefront/icons/tab-cart.png" mode="aspectFit" aria-hidden="true" />
            <text v-if="cartItems" class="dock-badge">{{ cartItems > 99 ? '99+' : cartItems }}</text>
          </view>
          <text class="dock-label">菜篮子</text>
        </button>
      </view>

      <view class="dock-actions">
        <template v-if="product && stockState === 'available'">
          <button class="dock-add" :disabled="checking || purchasePending" @tap="purchase(false)">加入菜篮</button>
          <button class="dock-buy" :disabled="checking || purchasePending" @tap="purchase(true)">
            {{ checking ? '核对中…' : purchasePending ? '处理中…' : '立即购买' }}
          </button>
        </template>

        <template v-else-if="product && stockState === 'insufficient'">
          <button class="dock-add" :disabled="checking || purchasePending" @tap="adjustQuantity">
            调为 {{ maxQuantity }} {{ unitLabel }}
          </button>
          <button class="dock-buy" disabled>库存不足</button>
        </template>

        <button v-else class="dock-disabled" disabled>
          {{ unavailable ? '已下架' : '已售罄' }}
        </button>
      </view>
    </view>

    <!-- 领券抽屉 -->
    <view v-if="couponSheetOpen" class="coupon-sheet-mask" @tap="couponSheetOpen = false">
      <view class="coupon-sheet" @tap.stop>
        <view class="coupon-sheet-head">
          <text class="coupon-sheet-title">可领优惠券</text>
          <button class="coupon-sheet-close" aria-label="关闭领券弹窗" @tap="couponSheetOpen = false">×</button>
        </view>
        <scroll-view scroll-y class="coupon-sheet-list">
          <view v-for="c in productCoupons" :key="c.id" class="coupon-sheet-item">
            <view class="coupon-sheet-left">
              <text class="coupon-sheet-val">{{ c.discount_bps ? (c.discount_bps / 1000).toFixed(1) + '折' : '¥' + (c.discount_cents / 100).toFixed(0) }}</text>
              <text class="coupon-sheet-min">{{ c.minimum_cents === 0 ? '无门槛可用' : '满 ¥' + (c.minimum_cents / 100).toFixed(0) + ' 可用' }}</text>
            </view>
            <view class="coupon-sheet-mid">
              <text class="coupon-sheet-name">{{ c.title }}</text>
              <text class="coupon-sheet-scope">{{ c.store_name ? '店铺券 · ' + c.store_name : c.category_name ? '品类券 · ' + c.category_name : '全场通用' }}{{ c.new_user_only ? ' · 新人专享' : '' }}</text>
            </view>
            <button
              class="coupon-claim-btn"
              :class="{ 'is-claimed': claimedIds.has(c.id) }"
              :disabled="claimingId === c.id || claimedIds.has(c.id)"
              @tap="claimProductCoupon(c)"
            >
              {{ claimedIds.has(c.id) ? '已领取' : claimingId === c.id ? '领取中' : '立即领取' }}
            </button>
          </view>
        </scroll-view>
      </view>
    </view>

    <!-- P0-2：送给好友定制抽屉 -->
    <view v-if="giftSheetOpen && product" class="coupon-sheet-mask" @tap="giftSheetOpen = false">
      <view class="gift-sheet" @tap.stop>
        <view class="coupon-sheet-head">
          <text class="coupon-sheet-title">自戎贡耕 · 送给好友</text>
          <button class="coupon-sheet-close" aria-label="关闭赠礼弹窗" @tap="giftSheetOpen = false">×</button>
        </view>
        <view class="gift-sheet-summary">
          <text class="gift-sheet-name">{{ product.name }}{{ selectedSpec ? ' · ' + selectedSpec.label : '' }}</text>
          <text class="gift-sheet-price">¥{{ yuan(Number(activePrice) * quantity) }}（共 {{ quantity }} {{ unitLabel }}）</text>
        </view>
        <text class="gift-sheet-hint">无需询问收货地址，生成礼盒卡片发给微信好友即可 0 元填址领取，未领满 7 天可随时撤回。</text>
        <view class="blessing-presets">
          <button
            v-for="preset in blessingPresets"
            :key="preset"
            class="blessing-chip"
            :class="{ active: giftBlessing === preset }"
            @tap="giftBlessing = preset"
          >
            {{ preset }}
          </button>
        </view>
        <input v-model="giftBlessing" class="gift-blessing-input" maxlength="120" placeholder="写一句给好友的心意祝福语…" />
        <button class="gift-submit-btn" :disabled="giftCreating" @tap="submitGiftOrder">
          {{ giftCreating ? '正在生成礼盒卡片…' : '生成好友礼盒卡片' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { onLoad, onPageScroll, onShareAppMessage, onShareTimeline, onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import ReviewStars from '@/components/ReviewStars.vue'
import { CatalogApiError, fetchProduct, fetchStore, fetchStorefrontFeatures, fetchStoreShippingPolicy, imageUrl, requestCatalog, yuan, type Product, type Store, type StoreShippingPolicy } from '@/services/api'
import { isLoggedIn, type ProductBatchTrace } from '@/services/consumer'
import { createGiftOrder, fetchPresaleCalendar, togglePresaleReminder } from '@/services/gifts-presale'
import { claimCampaign, fetchCampaigns, fetchCouponWallet, type CouponCampaign } from '@/services/platform-coupons'
import { recordProductVisit, updateVisitedStore } from '@/services/browsing-history'
import { useLibraryToggle } from '@/services/consumer-library'
import { addToCart, cartCount, getCart, MAX_PURCHASE_QUANTITY, productStock } from '@/services/cart'
import { checkoutUrl, parseCheckoutEntry } from '@/services/checkout-entry'
import { captureLiveVisit } from '@/services/live'
import { productImageSource } from '@/services/product-image'
import { capturePromotion } from '@/services/promotion'
import { reviewFeedUrl, reviewTime, type Review } from '@/services/reviews'
import { storefrontCover, storefrontPhotos } from '@/services/storefront-media'

const navTop = ref(0)
const navHeight = ref(44)
const navSolid = ref(false)
onPageScroll(e => {
  navSolid.value = (e?.scrollTop || 0) > 120
})
// #ifdef H5
function syncH5Scroll(e?: Event) {
  const targetTop = e?.target && e.target !== document ? Number((e.target as HTMLElement).scrollTop || 0) : 0
  const top = Math.max(window.scrollY || 0, document.documentElement?.scrollTop || 0, document.body?.scrollTop || 0, targetTop)
  navSolid.value = top > 120
}
onMounted(() => {
  window.addEventListener('scroll', syncH5Scroll, { passive: true })
  document.addEventListener('scroll', syncH5Scroll, { passive: true, capture: true })
  syncH5Scroll()
})
onUnmounted(() => {
  window.removeEventListener('scroll', syncH5Scroll)
  document.removeEventListener('scroll', syncH5Scroll, { capture: true })
})
// #endif
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

const sections = [
  { key: 'details', label: '商品详情' },
  { key: 'origin', label: '产地信息' },
  { key: 'growing', label: '种植过程' },
  { key: 'service', label: '配送售后' },
] as const

type DetailSection = typeof sections[number]['key']

const demoFarm = '/static/storefront/sample-orchard.jpg'
const demoBlossom = '/static/storefront/strawberry-blossom.jpg'
const demoGallery = [
  '/static/storefront/sample-strawberry.jpg',
  '/static/storefront/sample-strawberry-detail.jpg',
  '/static/storefront/strawberry-gallery-banner.jpg',
  demoBlossom,
  demoFarm,
]

const productId = ref('')
const product = ref<Product | null>(null)
const selectedSpecId = ref('')
const shippingPolicy = ref<StoreShippingPolicy | null>(null)
const socialGiftEnabled = ref(false)
const giftSheetOpen = ref(false)
function openHelp() { uni.navigateTo({ url: '/pages/support/help' }) }
const giftCreating = ref(false)
const blessingPresets = [
  '山野好味，与君同享',
  '川南现摘鲜货，尝尝这份应季清甜',
  '岁时好礼敬挚友，愿常安康顺遂',
]
const giftBlessing = ref(blessingPresets[0]!)
const presaleReminded = ref(false)
const presaleReminding = ref(false)
const { saved: favoriteSaved, changing: favoriteChanging, refresh: refreshFavorite, toggle: toggleFavorite } = useLibraryToggle('favorite', () => product.value?.id)
const store = ref<Store | null>(null)
const trace = ref<ProductBatchTrace[]>([])
const latestReview = ref<Review>()
const reviewsLoaded = ref(false)
const loading = ref(true)
const checking = ref(false)
const purchasePending = ref(false)
const error = ref('')
const unavailable = ref(false)
const fromCart = ref(false)
const lastKnownName = ref('')
const cartAddNote = ref('')
const quantity = ref(1)
const activePhoto = ref(0)
const activeSection = ref<DetailSection>('details')
const cartItems = ref(0)
const productCoupons = ref<CouponCampaign[]>([])
const couponSheetOpen = ref(false)
const claimingId = ref('')
const claimedIds = ref<Set<string>>(new Set())

const demo = computed(() => import.meta.env.VITE_STOREFRONT_PREVIEW === '1'
  && product.value?.id === 'ed678f7d-d7b8-5cbb-bf50-d49c73913134')
const photos = computed(() => {
  const item = product.value
  if (!item) return []
  if (demo.value && !item.image_url && !item.image_urls?.length) return demoGallery
  return storefrontPhotos(item)
})
const farmCover = computed(() => demo.value ? demoFarm : store.value ? storefrontCover(store.value) : '')
const storeLocality = computed(() => [store.value?.city, store.value?.district].filter(Boolean).join(' · '))
const storeSubtitle = computed(() => {
  const parts = [storeLocality.value, store.value?.description || '产地直供农场'].filter(Boolean)
  return parts.join(' · ')
})
const subtitle = computed(() => demo.value ? '自然成熟 · 当日现摘分拣，鲜甜多汁' : product.value?.description || '')
const originLabel = computed(() => product.value?.origin_place || trace.value[0]?.origin || '')
const fullSubtitle = computed(() => [activeUnit.value, originLabel.value, subtitle.value].filter(Boolean).join(' · '))
const introduction = computed(() => demo.value
  ? '红颜草莓种植在北碚的山坡上，成熟后分批采摘。果肉细嫩，酸甜清香，收到后冷藏保鲜，建议尽快食用。'
  : product.value?.description)
const activeSpecs = computed(() => (product.value?.specs || []).filter(s => s.is_active))
const selectedSpec = computed(() => {
  if (!activeSpecs.value.length) return null
  return activeSpecs.value.find(s => s.id === selectedSpecId.value)
    || activeSpecs.value.find(s => s.is_default && s.stock_quantity > 0)
    || activeSpecs.value.find(s => s.stock_quantity > 0)
    || activeSpecs.value[0]
})
const activePrice = computed(() => selectedSpec.value?.price ?? product.value?.price ?? '0.00')
const activeListPrice = computed(() => selectedSpec.value ? selectedSpec.value.list_price : product.value?.list_price)
const activeUnit = computed(() => selectedSpec.value?.unit ?? product.value?.unit ?? '份')
const activeStock = computed(() => selectedSpec.value ? selectedSpec.value.stock_quantity : (product.value?.stock_quantity ?? 0))
const presaleLimitNum = computed(() => product.value?.presale_limit || Math.max((product.value?.presale_sold_count || 0) + activeStock.value, 50))
const presaleProgressPct = computed(() => {
  const lim = presaleLimitNum.value
  const sold = Math.min(lim, product.value?.presale_sold_count || 0)
  return lim > 0 ? Math.min(100, Math.round((sold / lim) * 100)) : 0
})
const shippingPolicyLabel = computed(() => {
  const pol = shippingPolicy.value
  if (!pol) return '产地直发 · 满额包邮 / 运费以结算页为准'
  const parts: string[] = []
  if (pol.local_enabled) {
    parts.push(pol.local_free_threshold ? `同城满¥${Number(pol.local_free_threshold).toFixed(0)}包邮` : `同城鲜配¥${Number(pol.local_fee).toFixed(0)}`)
  }
  if (pol.express_enabled) {
    parts.push(pol.express_free_threshold ? `全国冷链满¥${Number(pol.express_free_threshold).toFixed(0)}包邮` : '支持全国冷链直达')
  }
  return parts.length ? parts.join(' · ') : '产地直发 · 运费以结算页为准'
})
const hasDiscount = computed(() => !!activeListPrice.value && Number(activeListPrice.value) > Number(activePrice.value))
const savings = computed(() => yuan(Number(activeListPrice.value) - Number(activePrice.value)))
const unitLabel = computed(() => {
  const spec = activeUnit.value.trim() || ''
  const packaging = '[盒袋箱包瓶罐份个斤枚颗提件把]'
  return spec.match(new RegExp('/\\s*(' + packaging + ')$'))?.[1]
    || spec.match(new RegExp('^\\d*\\s*(' + packaging + ')(?:$|\\s*[（(])'))?.[1]
    || '件'
})
const maxQuantity = computed(() => Math.min(MAX_PURCHASE_QUANTITY, activeStock.value))
const stockState = computed(() => productStock(activeStock.value, quantity.value))

function chooseSpec(specId: string) {
  selectedSpecId.value = specId
  if (quantity.value > maxQuantity.value && maxQuantity.value > 0) quantity.value = maxQuantity.value
  cartAddNote.value = ''
}

function splitPrice(value?: string | number | null) {
  const formatted = yuan(value ?? 0)
  const dot = formatted.indexOf('.')
  if (dot < 0) return { whole: formatted, frac: '.00' }
  return { whole: formatted.slice(0, dot), frac: formatted.slice(dot) }
}

function updatePhoto(event: { detail: { current: number } }) {
  activePhoto.value = event.detail.current
}

async function previewPhoto(index: number) {
  if (!photos.value[index]) return
  const urls = await Promise.all(photos.value.map(productImageSource))
  const current = urls[index]
  if (current) uni.previewImage({ current, urls: urls.filter(Boolean) })
}

async function load(showSkeleton = true) {
  if (checking.value || !productId.value) return
  checking.value = true
  if (showSkeleton) loading.value = true
  error.value = ''
  try {
    const current = await fetchProduct(productId.value)
    const firstView = !product.value
    product.value = current
    if (store.value && store.value.id !== current.store_id) store.value = null
    if (activePhoto.value >= photos.value.length) activePhoto.value = 0
    unavailable.value = false
    if (firstView || showSkeleton || activeSection.value === 'origin' || activeSection.value === 'growing') void loadTrace(current.id)
    if (firstView || showSkeleton) void loadReview(current.id)
    if (firstView) {
      void refreshFavorite()
      activePhoto.value = 0
      const visitedAt = recordProductVisit(current)
      void fetchStore(current.store_id).then(value => {
        if (product.value?.store_id === value.id) store.value = value
        updateVisitedStore(current.id, visitedAt, value.name)
      }).catch(() => {})
      void fetchStoreShippingPolicy(current.store_id).then(pol => {
        if (product.value?.store_id === current.store_id) shippingPolicy.value = pol
      }).catch(() => {})
      void fetchStorefrontFeatures().then(f => {
        socialGiftEnabled.value = Boolean(f.social_gift_enabled)
      }).catch(() => { socialGiftEnabled.value = false })
    }
    if (product.value?.id === current.id) {
      void loadCoupons(current)
    }
    return current
  } catch (reason) {
    unavailable.value = reason instanceof CatalogApiError && reason.status === 404
    if (unavailable.value) {
      const previousStoreId = product.value?.store_id || store.value?.id
      const cartItem = fromCart.value ? getCart().find(item => item.productId === productId.value) : undefined
      lastKnownName.value = product.value?.name || cartItem?.name || lastKnownName.value
      product.value = null
      store.value = null
      trace.value = []
      latestReview.value = undefined
      reviewsLoaded.value = false
      const storeId = previousStoreId || cartItem?.storeId
      if (storeId) void loadUnavailableStore(storeId)
    } else {
      error.value = product.value ? '暂时无法核对最新库存，请重试。' : reason instanceof Error ? reason.message : '商品加载失败'
    }
  } finally {
    loading.value = false
    checking.value = false
  }
}

async function loadUnavailableStore(id: string) {
  try {
    const publicStore = await fetchStore(id)
    if (unavailable.value && !product.value) store.value = publicStore
  } catch {}
}

async function loadReview(id: string) {
  try {
    const result = await requestCatalog<{ items: Review[] }>('/api/v1/reviews/product/' + encodeURIComponent(id))
    if (product.value?.id !== id) return
    const entry = result.items[0]
    latestReview.value = entry && { ...entry, avatar: imageUrl(entry.avatar) }
    reviewsLoaded.value = true
  } catch {}
}

async function loadTrace(id: string) {
  try {
    const result = await requestCatalog<{ items: ProductBatchTrace[] }>('/api/v1/products/' + encodeURIComponent(id) + '/trace')
    if (product.value?.id === id) trace.value = result.items
  } catch { if (product.value?.id === id) trace.value = [] }
}

async function loadCoupons(current: Product) {
  try {
    const page = await fetchCampaigns(0)
    if (product.value?.id !== current.id) return
    productCoupons.value = page.items.filter(c => {
      if (c.remaining <= 0) return false
      if (c.scope_type === 'store') return c.store_id === current.store_id
      if (c.scope_type === 'category') return c.category_id === current.category_id
      return true
    })
    if (isLoggedIn() && productCoupons.value.length) {
      const wallet = await fetchCouponWallet().catch(() => [])
      claimedIds.value = new Set(wallet.map(item => item.campaign_id))
    }
  } catch {
    // Non-blocking: coupons strip is an additive conversion helper.
  }
}

function couponBrief(c: CouponCampaign) {
  if (c.discount_bps) return `${(c.discount_bps / 1000).toFixed(1)}折`
  return `满${Math.round(c.minimum_cents / 100)}减${Math.round(c.discount_cents / 100)}`
}

function openCouponSheet() {
  couponSheetOpen.value = true
}

async function claimProductCoupon(c: CouponCampaign) {
  if (!isLoggedIn()) {
    couponSheetOpen.value = false
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  if (claimingId.value || claimedIds.value.has(c.id)) return
  claimingId.value = c.id
  try {
    await claimCampaign(c.id)
    claimedIds.value = new Set([...claimedIds.value, c.id])
    uni.showToast({ title: '领取成功，结算可用', icon: 'success' })
  } catch (reason) {
    uni.showToast({ title: reason instanceof Error ? reason.message : '领取失败，请重试', icon: 'none' })
  } finally {
    claimingId.value = ''
  }
}

async function openSection(section: DetailSection, scroll = true) {
  if (product.value && (section === 'origin' || section === 'growing')) void loadTrace(product.value.id)
  activeSection.value = section
  if (!scroll) return
  await nextTick()
  uni.pageScrollTo({ selector: '#product-sections', duration: 220 })
}

function showOffer() {
  uni.showModal({
    title: '商品优惠',
    content: hasDiscount.value
      ? '当前商品价格较页面划线价低 ¥' + savings.value + '。实际应付金额和可用优惠以结算页为准。'
      : '当前商品暂无已展示的优惠。下单时请在结算页查看可用优惠。',
    showCancel: false,
  })
}

function setQuantity(value: number) {
  quantity.value = value
  cartAddNote.value = ''
}
function minus() {
  if (!purchasePending.value && quantity.value > 1) setQuantity(quantity.value - 1)
}
function plus() {
  if (!purchasePending.value && quantity.value < maxQuantity.value) setQuantity(quantity.value + 1)
}
function adjustQuantity() {
  if (stockState.value === 'insufficient' && !checking.value && !purchasePending.value) setQuantity(maxQuantity.value)
}

async function purchase(direct: boolean) {
  if (checking.value || purchasePending.value || stockState.value !== 'available') return
  purchasePending.value = true
  try {
    const current = await load(false)
    if (!current || stockState.value !== 'available') return
    if (direct) {
      uni.navigateTo({
        url: checkoutUrl({
          mode: 'direct',
          productId: current.id,
          quantity: quantity.value,
          ...(selectedSpec.value ? { specId: selectedSpec.value.id } : {}),
        }),
      })
      return
    }
    const existing = getCart().find(item => item.productId === current.id)?.quantity ?? 0
    if (productStock(activeStock.value, existing + quantity.value) === 'insufficient') {
      cartAddNote.value = '购物车已有 ' + existing + ' ' + unitLabel.value + '，最多可买 ' + maxQuantity.value + ' ' + unitLabel.value + '。'
      uni.showToast({ title: '库存不足，请调整数量', icon: 'none' })
      return
    }
    if (!await addToCart(current, quantity.value, selectedSpec.value?.id)) {
      await load(false)
      uni.showToast({ title: '库存不足，请调整数量', icon: 'none' })
      return
    }
    cartAddNote.value = ''
    cartItems.value = cartCount()
    uni.showToast({ title: '已加入购物车', icon: 'success' })
  } catch {
    uni.showToast({ title: '购物车更新失败，请重试', icon: 'none' })
  } finally {
    purchasePending.value = false
  }
}

// #ifndef MP-WEIXIN
function openSupport() {
  if (product.value) {
    void openSection('service')
    return
  }
  uni.showModal({ title: '售后服务', content: '如需售后，请前往「我的订单」查看或提交申请。', showCancel: false })
}
function copyProductLink() {
  const url = new URL(window.location.href)
  url.hash = '/pages/product/detail?id=' + encodeURIComponent(productId.value)
  uni.setClipboardData({ data: url.toString() })
}
// #endif

function openHome() { uni.reLaunch({ url: '/pages/index/index' }) }
function browseProducts() { uni.reLaunch({ url: '/pages/category/index' }) }
function openGiftSheet() {
  if (!isLoggedIn()) {
    uni.showToast({ title: '请先登录私域会员账号后再赠礼', icon: 'none' })
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  giftSheetOpen.value = true
}

async function submitGiftOrder() {
  if (!product.value || giftCreating.value) return
  giftCreating.value = true
  try {
    const gift = await createGiftOrder({
      product_id: product.value.id,
      product_spec_id: selectedSpec.value?.id || null,
      quantity: quantity.value,
      blessing_text: giftBlessing.value.trim() || blessingPresets[0]!,
    })
    giftSheetOpen.value = false
    uni.showToast({ title: '礼盒卡片已生成', icon: 'success' })
    uni.navigateTo({ url: '/pages/gift/claim?code=' + encodeURIComponent(gift.gift_code) })
  } catch (err) {
    const msg = err instanceof Error ? err.message : '发起赠礼失败'
    uni.showToast({ title: msg, icon: 'none', duration: 2400 })
    if (msg.includes('邀请码') || msg.includes('受邀会员')) {
      setTimeout(() => uni.navigateTo({ url: '/pages/mine/membership' }), 900)
    }
  } finally {
    giftCreating.value = false
  }
}

async function toggleProductRemind() {
  if (!product.value || presaleReminding.value) return
  if (!isLoggedIn()) {
    uni.navigateTo({ url: '/pages/auth/login' })
    return
  }
  presaleReminding.value = true
  try {
    const res = await togglePresaleReminder(product.value.id, presaleReminded.value)
    presaleReminded.value = res.reminded
    uni.showToast({ title: res.reminded ? '已预约采摘直发提醒' : '已取消采摘提醒', icon: 'none' })
  } catch (err) {
    uni.showToast({ title: err instanceof Error ? err.message : '操作失败', icon: 'none' })
  } finally {
    presaleReminding.value = false
  }
}

function back() {
  uni.navigateBack({ delta: 1, fail: () => fromCart.value ? uni.reLaunch({ url: '/pages/cart/index' }) : openHome() })
}
function openCart() {
  const pages = getCurrentPages()
  if (pages[pages.length - 2]?.route === 'pages/cart/index') uni.navigateBack({ delta: 1 })
  else uni.navigateTo({ url: '/pages/cart/index' })
}
function openStore() {
  if (store.value) uni.navigateTo({ url: '/pages/store/detail?id=' + encodeURIComponent(store.value.id) })
}
function openReviews() {
  if (product.value) uni.navigateTo({ url: reviewFeedUrl('product', product.value.id) })
}

// #ifdef MP-WEIXIN
onShareAppMessage(() => ({
  title: product.value?.name || '自戎贡耕商品',
  path: '/pages/product/detail?id=' + encodeURIComponent(productId.value),
}))
onShareTimeline(() => ({
  title: product.value ? `${product.value.name} · ¥${yuan(product.value.price)}` : '自戎贡耕当季鲜货',
  query: 'id=' + encodeURIComponent(productId.value),
}))
// #endif

onShow(() => {
  if (product.value) void refreshFavorite()
  cartItems.value = cartCount()
  cartAddNote.value = ''
  if ((product.value || unavailable.value) && !purchasePending.value) void load(false)
})

onLoad(params => {
  if (typeof params?.id !== 'string') {
    error.value = '缺少商品参数'
    loading.value = false
    return
  }
  if (typeof params.ref === 'string') capturePromotion(params.id, params.ref)
  if (typeof params.live === 'string') captureLiveVisit(params.id, params.live)
  productId.value = params.id
  fromCart.value = params.from === 'cart'
  const entry = parseCheckoutEntry({ mode: 'direct', productId: params.id, quantity: params.quantity })
  if (entry.mode === 'direct') quantity.value = entry.quantity
  if (fromCart.value) {
    const item = getCart().find(row => row.productId === params.id)
    lastKnownName.value = item?.name || ''
    if (item?.availability === 'insufficient') quantity.value = item.quantity
  }
  void load()
})
</script>

<style scoped src="./detail.css"></style>
