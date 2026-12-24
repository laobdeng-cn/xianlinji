<template>
  <view class="detail-page ui-page ui-dock-page">
    <!-- 顶部清爽导航栏（暖米白实底，清晰大字标题，微信端自动避让胶囊） -->
    <view class="detail-nav" :style="{ paddingTop: navTop + 'px' }">
      <view class="detail-nav-bar" :style="{ height: navHeight + 'px' }">
        <button class="nav-back-btn" aria-label="返回" @tap="back">
          <view class="back-chevron" aria-hidden="true" />
        </button>
        <text class="detail-nav-title">商品详情</text>
        <view class="nav-spacer" aria-hidden="true" />
      </view>
    </view>

    <!-- 顶栏占位，避免正文被固定顶栏遮挡 -->
    <view class="detail-nav-offset" :style="{ height: (navTop + navHeight) + 'px' }" aria-hidden="true" />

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
      <!-- 自适应高清主图（兼顾看清果蔬成色与首屏直接选规格） -->
      <view v-if="product" class="hero-gallery">
        <swiper v-if="photos.length > 1" class="hero-swiper" :current="activePhoto" @change="updatePhoto">
          <swiper-item v-for="(photo, index) in photos" :key="photo" @tap="previewPhoto(index)">
            <ProductCover :src="photo" :name="product.name" :emoji-size="138" class="cover-fill" />
          </swiper-item>
        </swiper>
        <view v-else class="hero-swiper" @tap="previewPhoto(0)">
          <ProductCover :src="photos[0]" :name="product.name" :emoji-size="138" class="cover-fill" />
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

      <!-- 主价 + 品名头部白区（与主图无缝衔接，匹配 02-商品详情.png） -->
      <view v-if="product" class="summary-header">
        <view class="price-row">
          <view class="price-left">
            <view class="price-main">
              <text class="price-yen">¥</text>
              <text class="price-whole">{{ splitPrice(activePrice).whole }}</text>
              <text class="price-frac">{{ splitPrice(activePrice).frac }}</text>
            </view>
            <text class="price-unit">/ {{ activeUnit }}</text>
            <button v-if="hasDiscount" class="price-old" aria-label="查看优惠说明" @tap="showOffer">
              ¥{{ yuan(activeListPrice || '') }}
            </button>
            <text v-if="stockState === 'sold-out'" class="tag-sold">已售罄</text>
          </view>

          <!-- 微信「发给好友」 / H5「复制链接」（44px+ 点击高度） -->
          <!-- #ifdef MP-WEIXIN -->
          <button class="share-link-btn" open-type="share" aria-label="发给好友">
            <image class="share-icon" src="/static/storefront/icons/detail-share-dark.png" mode="aspectFit" aria-hidden="true" />
            <text class="share-text">发给好友</text>
          </button>
          <!-- #endif -->
          <!-- #ifndef MP-WEIXIN -->
          <button class="share-link-btn" aria-label="复制链接" @tap="copyProductLink">
            <image class="share-icon" src="/static/storefront/icons/detail-share-dark.png" mode="aspectFit" aria-hidden="true" />
            <text class="share-text">复制链接</text>
          </button>
          <!-- #endif -->
        </view>

        <view class="title-block">
          <text class="product-title">{{ productHeading }}</text>
          <text v-if="shortOriginLine" class="product-sub">{{ shortOriginLine }}</text>
        </view>

        <!-- 节气预售紧邻价格（Astra 第 3 页规范） -->
        <view v-if="product.is_presale" class="presale-strip">
          <view class="presale-strip-top">
            <view class="presale-strip-tags">
              <text class="presale-term-pill">{{ product.solar_term || '节气' }}预售</text>
              <text class="presale-date">{{ product.presale_ship_date ? '预计 ' + product.presale_ship_date + ' 现摘直发' : '按单现摘 · 应季直发' }}</text>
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
      </view>

      <view class="detail-body">
        <!-- 商品已下架说明卡 -->
        <view v-if="!product" class="detail-card off-card">
          <text v-if="lastKnownName" class="product-title">{{ lastKnownName }}</text>
          <view class="inline-alert" role="status">
            <text class="alert-copy">{{ store ? '该商品已下架，可进店查看其他在售商品。' : '该商品已下架，原商品链接可能已失效。' }}</text>
          </view>
          <view v-if="!store" class="empty-actions">
            <button class="btn-outline" @tap="back">{{ fromCart ? '返回菜篮子' : '返回' }}</button>
            <button class="btn-primary" @tap="browseProducts">继续选购</button>
          </view>
        </view>

        <template v-if="product">
          <!-- 核心选购白卡：先选分量，再决定买几袋（对应 02-商品详情.png） -->
          <view id="product-specs" class="detail-card spec-qty-card" :class="{ 'spec-qty-card--focus': specHighlight }">
            <view v-if="activeSpecs.length" class="sku-picker">
              <view class="sku-picker-head">
                <text class="sku-picker-title">选规格</text>
                <text class="sku-picker-stock">还剩 {{ activeStock }} {{ unitLabel }}</text>
              </view>
              <view class="sku-grid">
                <button
                  v-for="spec in displayedSpecs"
                  :key="spec.id"
                  class="sku-card-btn"
                  :class="{
                    'sku-card-btn--active': selectedSpec?.id === spec.id,
                    'sku-card-btn--sold': spec.stock_quantity <= 0,
                  }"
                  :aria-pressed="selectedSpec?.id === spec.id"
                  @tap="chooseSpec(spec.id)"
                >
                  <text class="sku-card-label">
                    {{ selectedSpec?.id === spec.id ? '✓ ' : '' }}{{ spec.label }}
                  </text>
                  <text class="sku-card-price">
                    {{ spec.stock_quantity > 0 ? '¥' + yuan(spec.price) : '已售罄' }}
                  </text>
                </button>
              </view>
              <button v-if="activeSpecs.length > 4" class="sku-expand-btn" @tap="specsExpanded = !specsExpanded">
                {{ specsExpanded ? '收起部分规格' : `查看全部 ${activeSpecs.length} 个规格` }}
              </button>
            </view>

            <view v-else class="single-spec-head">
              <text class="sku-picker-title">选购规格</text>
              <text class="sku-picker-stock">{{ activeUnit }} · 还剩 {{ activeStock }} {{ unitLabel }}</text>
            </view>

            <view class="qty-row">
              <text class="qty-label">数量</text>
              <view v-if="stockState === 'available' || stockState === 'insufficient'" class="stepper" aria-label="购买数量">
                <button class="step-btn" :disabled="checking || purchasePending || quantity <= 1" aria-label="减少数量" @tap="minus">−</button>
                <text class="step-val">{{ quantity }}</text>
                <button class="step-btn" :disabled="checking || purchasePending || quantity >= maxQuantity" aria-label="增加数量" @tap="plus">+</button>
              </view>
              <text v-else class="info-muted">已售罄</text>
            </view>

            <view v-if="error || cartAddNote" class="inline-alert" role="status">
              <text class="alert-copy">{{ error || cartAddNote }}</text>
              <button v-if="error" class="alert-link" :disabled="checking || purchasePending" @tap="load(false)">重新核对</button>
              <button v-else class="alert-link" @tap="openCart">查看菜篮子</button>
            </view>

            <view v-if="stockState === 'insufficient'" class="inline-alert" role="status">
              <text class="alert-copy">库存不足，当前最多可购 {{ maxQuantity }} {{ unitLabel }}。</text>
              <button class="alert-link" :disabled="checking || purchasePending" @tap="adjustQuantity">调为 {{ maxQuantity }}</button>
            </view>

            <!-- 优惠券后置于规格与数量下方（Astra 第 3 页规范） -->
            <button v-if="productCoupons.length" class="coupon-strip" aria-label="领取可用优惠券" @tap="openCouponSheet">
              <text class="coupon-strip-label">领券</text>
              <view class="coupon-strip-tags">
                <text v-for="c in productCoupons.slice(0, 2)" :key="c.id" class="coupon-pill">{{ couponBrief(c) }}</text>
              </view>
              <text class="coupon-strip-cta">{{ claimedIds.size ? '查看' : '领券' }} ›</text>
            </button>

            <!-- 私域送礼快捷条（仅在后端特性开关开启时显示） -->
            <button v-if="stockState === 'available' && socialGiftEnabled" class="gift-entry-bar" @tap="openGiftSheet">
              <view class="gift-entry-left">
                <text class="gift-entry-badge">送礼</text>
                <text class="gift-entry-copy">免问地址送好友 · 领礼即享会员</text>
              </view>
              <text class="gift-entry-cta">送给好友 ›</text>
            </button>
          </view>

          <!-- 3 行保障 / 配送与自提 / 查看产地白卡（对应 02-商品详情.png 长图） -->
          <view class="detail-card info-card">
            <button class="info-row info-row--tap" aria-label="查看售后处理说明" @tap="openSection('service')">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/home-srv-shield.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-title">{{ afterSalesQuestion }}</text>
              </view>
              <view class="chevron-gray" aria-hidden="true" />
            </button>

            <button class="info-row info-row--tap" aria-label="查看配送与自提说明" @tap="openSection('service')">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/home-srv-truck.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-title">配送与自提</text>
              </view>
              <text class="info-right-note">结算时选择</text>
              <view class="chevron-gray" aria-hidden="true" />
            </button>

            <button class="info-row info-row--tap" aria-label="查看产地信息" @tap="openSection('origin')">
              <view class="info-left">
                <image class="info-icon" src="/static/storefront/icons/home-srv-leaf.png" mode="aspectFit" aria-hidden="true" />
                <text class="info-title">查看产地</text>
              </view>
              <text class="info-right-note">{{ originLabel || storeLocality || '产地信息' }}</text>
              <view class="chevron-gray" aria-hidden="true" />
            </button>
          </view>
        </template>

        <!-- 店铺白卡（方图 + 农场名 + 线框「进店」按钮，对应 02-商品详情.png 长图） -->
        <view v-if="store" class="detail-card store-card" @tap="openStore">
          <view class="store-left">
            <view class="store-avatar">
              <ProductCover class="cover-fill" :src="store.logo_url || farmCover" :name="store.name" :emoji-size="34" />
            </view>
            <view class="store-copy">
              <text class="store-name">{{ store.name }}</text>
              <text v-if="storeLocality" class="store-note">{{ storeLocality }}</text>
            </view>
          </view>
          <button class="store-btn" @tap.stop="openStore">进店</button>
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
              <text v-if="!trace.length" class="panel-copy">{{ demo ? '自然成熟后采摘，按批次分拣装箱。' : store?.description || '商家暂未公开种植过程。' }}</text>
              <view v-for="batch in trace" :key="batch.id" class="trace-box">
                <text class="trace-title">{{ batch.code }} · {{ batch.origin }}</text>
                <text class="trace-line">{{ batch.growing }}</text>
                <text v-if="batch.harvested_on" class="trace-line">采摘日期 {{ batch.harvested_on }}</text>
              </view>
            </view>

            <view v-else class="tab-panel">
              <text class="panel-heading">配送与售后说明</text>
              <text class="panel-copy">{{ shippingPolicyLabel }}</text>
              <text class="panel-copy">支持送货上门与同店定点自提，可用配送方式、运费及自提点以确认订单页实时核算为准。</text>
              <text class="panel-copy">收到后请尽快检查，保留商品和包装并拍照，到「我的订单」申请售后，店铺将按退售后选项核实处理。</text>
            </view>
          </view>
        </template>
      </view>
    </template>

    <!-- 双层吸底购买操作栏：上行展示已选规格×数量与小计，下行清晰操作按钮（对应 02-商品详情.png） -->
    <view v-if="!loading && (product || unavailable)" class="purchase-dock ui-fixed">
      <view v-if="product" class="dock-summary-bar">
        <text class="dock-summary-spec">已选 {{ selectedSummaryLabel }} × {{ quantity }}</text>
        <text class="dock-summary-price">¥{{ yuan(Number(activePrice) * quantity) }}</text>
      </view>

      <view class="dock-main-row">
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
            <button class="dock-add" :disabled="checking || purchasePending" @tap="purchase(false)">加菜篮</button>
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

    <!-- 送给好友定制抽屉 -->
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
import { onLoad, onShareAppMessage, onShareTimeline, onShow } from '@dcloudio/uni-app'
import ProductCover from '@/components/ProductCover.vue'
import ReviewStars from '@/components/ReviewStars.vue'
import { CatalogApiError, fetchProduct, fetchStore, fetchStorefrontFeatures, fetchStoreShippingPolicy, imageUrl, requestCatalog, yuan, type Product, type Store, type StoreShippingPolicy } from '@/services/api'
import { isLoggedIn, type ProductBatchTrace } from '@/services/consumer'
import { createGiftOrder, togglePresaleReminder } from '@/services/gifts-presale'
import { claimCampaign, fetchCampaigns, fetchCouponWallet, type CouponCampaign } from '@/services/platform-coupons'
import { recordProductVisit, updateVisitedStore } from '@/services/browsing-history'
import { useLibraryToggle } from '@/services/consumer-library'
import { addToCartDetailed, cartCount, getCart, MAX_PURCHASE_QUANTITY, productStock, syncCart } from '@/services/cart'
import { checkoutUrl, parseCheckoutEntry } from '@/services/checkout-entry'
import { captureLiveVisit } from '@/services/live'
import {
  afterSalesQuestionForProduct,
  cartQuantityForLine,
  evaluateDetailAddResult,
  findCartLineForEntry,
} from '@/services/product-detail-helpers'
import { productImageSource } from '@/services/product-image'
import { capturePromotion } from '@/services/promotion'
import { reviewFeedUrl, reviewTime, type Review } from '@/services/reviews'
import { storefrontCover, storefrontPhotos } from '@/services/storefront-media'

const navTop = ref(0)
const navHeight = ref(44)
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
const specsExpanded = ref(false)
const specHighlight = ref(false)
let shouldScrollToSpecs = false
let specHighlightTimer: ReturnType<typeof setTimeout> | undefined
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
const originLabel = computed(() => product.value?.origin_place || trace.value[0]?.origin || '')
const productHeading = computed(() => {
  const name = product.value?.name || ''
  const storeName = store.value?.name || ''
  if (storeName && name && !name.includes(storeName)) return `${name}  ${storeName}`
  return name
})
const shortOriginLine = computed(() => {
  const parts = [originLabel.value || storeLocality.value, activeSpecs.value.length ? '按规格选购' : `按${unitLabel.value}选购`]
    .filter(Boolean)
  return parts.join(' · ')
})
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
const displayedSpecs = computed(() => {
  if (specsExpanded.value || activeSpecs.value.length <= 4) return activeSpecs.value
  const firstFour = activeSpecs.value.slice(0, 4)
  if (selectedSpec.value && !firstFour.some(s => s.id === selectedSpec.value?.id)) {
    return [...firstFour.slice(0, 3), selectedSpec.value]
  }
  return firstFour
})
const activePrice = computed(() => selectedSpec.value?.price ?? product.value?.price ?? '0.00')
const activeListPrice = computed(() => selectedSpec.value ? selectedSpec.value.list_price : product.value?.list_price)
const activeUnit = computed(() => selectedSpec.value?.unit ?? product.value?.unit ?? '份')
const activeStock = computed(() => selectedSpec.value ? selectedSpec.value.stock_quantity : (product.value?.stock_quantity ?? 0))
const selectedSummaryLabel = computed(() => selectedSpec.value?.label || activeUnit.value)
const afterSalesQuestion = computed(() => afterSalesQuestionForProduct(product.value?.name))
const presaleLimitNum = computed(() => product.value?.presale_limit || Math.max((product.value?.presale_sold_count || 0) + activeStock.value, 50))
const presaleProgressPct = computed(() => {
  const lim = presaleLimitNum.value
  const sold = Math.min(lim, product.value?.presale_sold_count || 0)
  return lim > 0 ? Math.min(100, Math.round((sold / lim) * 100)) : 0
})
const shippingPolicyLabel = computed(() => {
  const pol = shippingPolicy.value
  if (!pol) return '产地直发 · 运费与可用自提点以结算页实时核算为准'
  const parts: string[] = []
  if (pol.local_enabled) {
    parts.push(pol.local_free_threshold ? `同城满¥${yuan(pol.local_free_threshold)}包邮` : `同城配送¥${yuan(pol.local_fee)}`)
  }
  if (pol.express_enabled) {
    parts.push(pol.express_free_threshold ? `全国冷链满¥${yuan(pol.express_free_threshold)}包邮` : '支持全国冷链直达')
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

async function focusSpecsIfRequested() {
  if (!shouldScrollToSpecs || !activeSpecs.value.length) return
  shouldScrollToSpecs = false
  await nextTick()
  await new Promise(resolve => setTimeout(resolve, 60))
  const query = uni.createSelectorQuery()
  query.select('#product-specs').boundingClientRect()
  query.select('.detail-nav').boundingClientRect()
  query.select('.purchase-dock').boundingClientRect()
  query.selectViewport().scrollOffset(() => {})
  query.exec(([specRect, navRect, dockRect, viewport]) => {
    const winHeight = typeof uni.getWindowInfo === 'function'
      ? uni.getWindowInfo().windowHeight
      : uni.getSystemInfoSync().windowHeight
    if (specRect && viewport) {
      const navBottom = navRect?.height ?? (navTop.value + navHeight.value)
      const dockHeight = dockRect?.height ?? 104
      const visibleBottom = winHeight - dockHeight - 16
      const specBottomAbs = specRect.bottom + viewport.scrollTop
      const specTopAbs = specRect.top + viewport.scrollTop
      // Scroll far enough that the entire spec card (including the 3rd spec & quantity row)
      // clears the fixed bottom purchase dock, even on 375×667 short viewports.
      const minTopForBottomClear = specBottomAbs - visibleBottom
      const maxTopForHeaderClear = Math.max(0, specTopAbs - navBottom - 10)
      const targetScrollTop = Math.max(0, minTopForBottomClear, maxTopForHeaderClear)
      uni.pageScrollTo({ scrollTop: targetScrollTop, duration: 220 })
    } else {
      uni.pageScrollTo({ selector: '#product-specs', duration: 220 })
    }
  })
  specHighlight.value = true
  if (specHighlightTimer) clearTimeout(specHighlightTimer)
  specHighlightTimer = setTimeout(() => { specHighlight.value = false }, 1600)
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
      void focusSpecsIfRequested()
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
    // 登录态直接进入商品详情时，先同步云端菜篮子，避免未加载快照导致跨页超库存误放行（P1-01）
    const latestCart = isLoggedIn() ? await syncCart() : getCart()
    const existing = cartQuantityForLine(latestCart, current.id, selectedSpec.value?.id)
    if (productStock(activeStock.value, existing + quantity.value) === 'insufficient') {
      const specHint = selectedSpec.value ? `该规格（${selectedSpec.value.label}）` : '该商品'
      cartAddNote.value = `菜篮子已有 ${specHint} ${existing} ${unitLabel.value}，最多可买 ${maxQuantity.value} ${unitLabel.value}。`
      uni.showToast({ title: '库存不足，请调整数量', icon: 'none' })
      return
    }
    const targetSpecId = selectedSpec.value?.id
    const targetSpecLabel = selectedSpec.value?.label
    const result = await addToCartDetailed(current, quantity.value, targetSpecId)
    cartItems.value = cartCount()
    if (result.added < result.requested) {
      // 先刷新商品实时库存，再以最新库存上限生成提示，避免页面剩余库存与上限提示矛盾（P1-01）
      const refreshed = await load(false)
      const refreshedSpec = targetSpecId
        ? refreshed?.specs?.find(s => s.id === targetSpecId && s.is_active)
        : undefined
      const refreshedStock = refreshed
        ? (targetSpecId ? (refreshedSpec?.stock_quantity ?? 0) : refreshed.stock_quantity)
        : activeStock.value
      const refreshedMax = Math.max(0, Math.min(99, refreshedStock))
      const outcome = evaluateDetailAddResult({
        requested: result.requested,
        added: result.added,
        maxQuantity: refreshedMax,
        unitLabel: refreshedSpec?.unit || refreshed?.unit || unitLabel.value,
        specLabel: refreshedSpec?.label ?? targetSpecLabel,
      })
      cartAddNote.value = outcome.note
      uni.showToast({ title: outcome.toastTitle, icon: 'none', duration: 2200 })
      return
    }
    const outcome = evaluateDetailAddResult({
      requested: result.requested,
      added: result.added,
      maxQuantity: maxQuantity.value,
      unitLabel: unitLabel.value,
      specLabel: targetSpecLabel,
    })
    cartAddNote.value = ''
    uni.showToast({ title: outcome.toastTitle, icon: 'success' })
  } catch {
    uni.showToast({ title: '菜篮子更新失败，请重试', icon: 'none' })
  } finally {
    purchasePending.value = false
  }
}

// #ifndef MP-WEIXIN
function copyProductLink() {
  const url = new URL(window.location.href)
  url.hash = '/pages/product/detail?id=' + encodeURIComponent(productId.value)
  uni.setClipboardData({
    data: url.toString(),
    success: () => uni.showToast({ title: '商品链接已复制', icon: 'success' }),
    fail: () => uni.showToast({ title: '复制失败，请重试', icon: 'none' }),
  })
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
  shouldScrollToSpecs = params.pickSpec === '1'
  if (typeof params.specId === 'string' && params.specId) selectedSpecId.value = params.specId
  const entry = parseCheckoutEntry({ mode: 'direct', productId: params.id, quantity: params.quantity })
  if (entry.mode === 'direct') quantity.value = entry.quantity
  if (fromCart.value) {
    const requestedSpecId = typeof params.specId === 'string' && params.specId ? params.specId : null
    const item = findCartLineForEntry(getCart(), params.id, requestedSpecId)
    lastKnownName.value = item?.name || ''
    if (item?.availability === 'insufficient') quantity.value = item.quantity
  }
  void load()
})

onUnmounted(() => {
  if (specHighlightTimer) clearTimeout(specHighlightTimer)
})
</script>

<style scoped src="./detail.css"></style>
