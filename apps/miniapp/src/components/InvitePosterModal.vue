<template>
  <view v-if="open" class="poster-mask" @tap="emit('close')">
    <view class="poster-dialog" @tap.stop>
      <view class="poster-head">
        <text class="poster-head-title">黑金专属邀请海报</text>
        <button class="poster-close" aria-label="关闭海报" @tap="emit('close')">×</button>
      </view>

      <!-- 渲染高清 PNG 预览图，长按或点击即可保存；失败时提供重试与复制邀请码 -->
      <view class="poster-stage">
        <image v-if="posterDataUrl" class="poster-preview-img" :src="posterDataUrl" mode="widthFix" show-menu-by-longpress />
        <view v-else-if="renderError" class="poster-error">
          <text class="poster-error-title">海报绘制暂未完成</text>
          <text class="poster-error-desc">{{ renderError }}</text>
          <view class="poster-error-actions">
            <button class="poster-retry-btn" @tap="retryRender">重新生成海报</button>
            <button class="poster-copy-code-btn" @tap="copyInviteCode">复制邀请码 {{ inviteCode }}</button>
          </view>
        </view>
        <view v-else class="poster-loading">正在绘制黑金邀请海报…</view>
      </view>

      <!-- 隐藏画布用于微信小程序生成临时图片 -->
      <!-- #ifdef MP-WEIXIN -->
      <canvas canvas-id="zrggInvitePoster" class="poster-offscreen" />
      <!-- #endif -->

      <text class="poster-tip">{{ posterTipText }}</text>

      <button
        v-if="codeVisualMode === 'code_card' && !renderError"
        class="poster-wxacode-retry"
        :disabled="!posterDataUrl"
        @tap="retryRender"
      >
        重新获取小程序码
      </button>

      <view class="poster-actions">
        <!-- #ifdef MP-WEIXIN -->
        <button class="poster-btn poster-btn--outline" open-type="share">转发微信好友</button>
        <!-- #endif -->
        <!-- #ifndef MP-WEIXIN -->
        <button class="poster-btn poster-btn--outline" @tap="copyLink">复制邀请链接</button>
        <!-- #endif -->
        <button v-if="renderError" class="poster-btn poster-btn--primary" @tap="retryRender">
          重新生成
        </button>
        <button v-else class="poster-btn poster-btn--primary" :disabled="!posterDataUrl" @tap="savePoster">
          保存海报图片
        </button>
      </view>
      <button class="poster-code-fallback" @tap="copyInviteCode">复制专属邀请码：{{ inviteCode }}</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, getCurrentInstance, ref, watch } from 'vue'
import { API_BASE } from '@/services/api'
import { token } from '@/services/consumer'
import { generateQrMatrix } from '@/utils/qrcode'

const props = defineProps<{
  open: boolean
  inviterName: string
  inviteCode: string
  remainingInvites: number
  inviteQuota: number
  rewardPoints: number
  couponLabel?: string
}>()

const emit = defineEmits<{
  (e: 'close'): void
}>()

const posterDataUrl = ref('')
const renderError = ref('')
const codeVisualMode = ref<'h5_qr' | 'official_wxacode' | 'code_card'>('h5_qr')
const instance = getCurrentInstance()
let renderSeq = 0

const posterTipText = computed(() => {
  if (codeVisualMode.value === 'official_wxacode') {
    return '好友微信扫码直达自戎贡耕小程序，自动填入您的专属邀请码'
  }
  if (codeVisualMode.value === 'code_card') {
    return '小程序码服务未就绪，海报已附专属邀请码，可转发微信好友或输入开通'
  }
  return '扫码直达开通页并自动填入邀请码，也可直接复制邀请码发给好友'
})

function fetchOfficialWxacodePath(): Promise<string> {
  return new Promise(resolve => {
    const auth = token()
    if (!auth) {
      resolve('')
      return
    }
    const base = API_BASE || ''
    uni.downloadFile({
      url: `${base}/api/v1/consumer/membership/invites/wxacode`,
      header: { Authorization: `Bearer ${auth}` },
      success: res => {
        if (res.statusCode === 200 && res.tempFilePath) {
          resolve(res.tempFilePath)
        } else {
          resolve('')
        }
      },
      fail: () => resolve(''),
    })
  })
}

function buildShareUrl() {
  const path = `/pages/mine/membership?invite=${encodeURIComponent(props.inviteCode)}`
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location?.origin) {
    return `${window.location.origin}/#${path}`
  }
  // #endif
  return `自戎贡耕专属邀请码：${props.inviteCode}（微信搜索「自戎贡耕」小程序，在「我的 → 私域会员」输入即可免审核开通）`
}

function drawRoundedRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

function renderPosterH5() {
  // #ifdef H5
  if (typeof document === 'undefined' || !props.inviteCode) return
  const W = 750
  const H = 1160
  const canvas = document.createElement('canvas')
  canvas.width = W
  canvas.height = H
  const ctx = canvas.getContext('2d')
  if (!ctx) return

  // 1. Luxury dark-gold obsidian background
  const bg = ctx.createLinearGradient(0, 0, W, H)
  bg.addColorStop(0, '#16120f')
  bg.addColorStop(0.55, '#261d16')
  bg.addColorStop(1, '#120f0d')
  ctx.fillStyle = bg
  ctx.fillRect(0, 0, W, H)

  // Subtle ambient warm radial glow
  const glow = ctx.createRadialGradient(W * 0.5, 220, 20, W * 0.5, 220, 440)
  glow.addColorStop(0, 'rgba(232, 195, 130, 0.22)')
  glow.addColorStop(1, 'rgba(232, 195, 130, 0)')
  ctx.fillStyle = glow
  ctx.fillRect(0, 0, W, H)

  // 2. Double gold heritage border
  drawRoundedRect(ctx, 28, 28, W - 56, H - 56, 28)
  ctx.strokeStyle = 'rgba(232, 195, 130, 0.55)'
  ctx.lineWidth = 2.5
  ctx.stroke()

  drawRoundedRect(ctx, 40, 40, W - 80, H - 80, 22)
  ctx.strokeStyle = 'rgba(232, 195, 130, 0.22)'
  ctx.lineWidth = 1.2
  ctx.stroke()

  // 3. Brand Kicker Pill
  drawRoundedRect(ctx, W / 2 - 170, 84, 340, 48, 24)
  ctx.fillStyle = 'rgba(232, 195, 130, 0.16)'
  ctx.fill()
  ctx.strokeStyle = 'rgba(232, 195, 130, 0.45)'
  ctx.lineWidth = 1.5
  ctx.stroke()
  ctx.fillStyle = '#f5d8a2'
  ctx.font = '600 22px "PingFang SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText('自戎贡耕 · 会员推荐邀请制', W / 2, 108)

  // 4. Main Title & Inviter Line
  ctx.fillStyle = '#fff8ec'
  ctx.font = '800 58px "PingFang SC", "Songti SC", serif'
  ctx.fillText('挚友私域邀约函', W / 2, 208)

  ctx.fillStyle = 'rgba(245, 216, 162, 0.88)'
  ctx.font = '500 28px "PingFang SC", sans-serif'
  const inviter = (props.inviterName || '自戎贡耕会员').slice(0, 14)
  ctx.fillText(`${inviter} 诚邀您品鉴川南核心产区好农产`, W / 2, 272)

  // Decorative gold divider
  ctx.strokeStyle = 'rgba(232, 195, 130, 0.35)'
  ctx.lineWidth = 1.5
  ctx.beginPath()
  ctx.moveTo(130, 322)
  ctx.lineTo(W - 130, 322)
  ctx.stroke()

  // 5. Invite Code Showcase Card
  drawRoundedRect(ctx, 84, 356, W - 168, 178, 22)
  ctx.fillStyle = 'rgba(255, 248, 236, 0.06)'
  ctx.fill()
  ctx.strokeStyle = 'rgba(232, 195, 130, 0.38)'
  ctx.lineWidth = 1.8
  ctx.stroke()

  ctx.fillStyle = 'rgba(248, 241, 229, 0.68)'
  ctx.font = '500 24px "PingFang SC", sans-serif'
  ctx.fillText(`专属邀请码（剩余名额 ${props.remainingInvites} / ${props.inviteQuota}）`, W / 2, 404)

  ctx.fillStyle = '#f8dfa8'
  ctx.font = '800 54px ui-monospace, "SF Mono", Menlo, monospace'
  ctx.fillText(props.inviteCode, W / 2, 474)

  // 6. Dual Welcome Reward Pills
  const pills: string[] = []
  if (props.rewardPoints > 0) pills.push(`受邀立赠 ${props.rewardPoints} 积分`)
  if (props.couponLabel) pills.push(props.couponLabel)
  else pills.push('无门槛新人礼券')
  pills.push('解锁直播与产地直发')

  const pillY = 584
  ctx.font = '600 22px "PingFang SC", sans-serif'
  const pillWidths = pills.map(t => Math.min(220, ctx.measureText(t).width + 38))
  const gap = 14
  const totalW = pillWidths.reduce((a, b) => a + b, 0) + gap * (pills.length - 1)
  let px = (W - totalW) / 2
  pills.forEach((label, idx) => {
    const pw = pillWidths[idx]!
    drawRoundedRect(ctx, px, pillY - 22, pw, 44, 22)
    ctx.fillStyle = idx === 0 ? 'rgba(220, 36, 48, 0.28)' : 'rgba(232, 195, 130, 0.16)'
    ctx.fill()
    ctx.strokeStyle = idx === 0 ? 'rgba(248, 113, 113, 0.5)' : 'rgba(232, 195, 130, 0.35)'
    ctx.lineWidth = 1.2
    ctx.stroke()
    ctx.fillStyle = idx === 0 ? '#ffd8db' : '#f7dfae'
    ctx.fillText(label, px + pw / 2, pillY + 1)
    px += pw + gap
  })

  // 7. Scannable QR Code White Card
  const qrBoxSize = 336
  const qrX = (W - qrBoxSize) / 2
  const qrY = 656
  drawRoundedRect(ctx, qrX, qrY, qrBoxSize, qrBoxSize, 24)
  ctx.fillStyle = '#ffffff'
  ctx.fill()

  try {
    const shareUrl = buildShareUrl()
    const matrix = generateQrMatrix(shareUrl)
    const count = matrix.length
    const quiet = 28
    const cell = (qrBoxSize - quiet * 2) / count
    ctx.fillStyle = '#16120f'
    for (let r = 0; r < count; r++) {
      for (let c = 0; c < count; c++) {
        if (matrix[r]![c]) {
          ctx.fillRect(
            qrX + quiet + c * cell,
            qrY + quiet + r * cell,
            Math.ceil(cell),
            Math.ceil(cell),
          )
        }
      }
    }
  } catch {
    ctx.fillStyle = '#16120f'
    ctx.font = '700 24px sans-serif'
    ctx.fillText(props.inviteCode, W / 2, qrY + qrBoxSize / 2)
  }

  // 8. Footer Guidance
  ctx.fillStyle = '#f5d8a2'
  ctx.font = '700 26px "PingFang SC", sans-serif'
  ctx.fillText('微信扫码或长按识别 · 即刻开通会员', W / 2, 1044)

  ctx.fillStyle = 'rgba(248, 241, 229, 0.56)'
  ctx.font = '400 21px "PingFang SC", sans-serif'
  ctx.fillText('自戎贡耕 · 一物一档产地溯源 · 同城鲜配与全国冷链直达', W / 2, 1088)

  try {
    posterDataUrl.value = canvas.toDataURL('image/png')
    codeVisualMode.value = 'h5_qr'
    renderError.value = ''
  } catch {
    renderError.value = '当前浏览器暂不支持导出海报，请复制邀请码或链接分享给好友。'
  }
  // #endif
}

async function renderPosterMp(seq: number) {
  // #ifndef H5
  if (!props.inviteCode) return
  const wxacodePath = await fetchOfficialWxacodePath()
  if (seq !== renderSeq || !props.open) return

  const W = 750
  const H = 1160
  const ctx = uni.createCanvasContext('zrggInvitePoster', instance?.proxy)
  if (!ctx) {
    renderError.value = '画布初始化失败，请点击下方重新生成或直接复制邀请码。'
    return
  }

  const bg = ctx.createLinearGradient(0, 0, W, H)
  bg.addColorStop(0, '#16120f')
  bg.addColorStop(0.55, '#261d16')
  bg.addColorStop(1, '#120f0d')
  ctx.setFillStyle(bg)
  ctx.fillRect(0, 0, W, H)

  ctx.setStrokeStyle('rgba(232, 195, 130, 0.55)')
  ctx.setLineWidth(3)
  ctx.strokeRect(28, 28, W - 56, H - 56)
  ctx.setStrokeStyle('rgba(232, 195, 130, 0.22)')
  ctx.setLineWidth(1.5)
  ctx.strokeRect(42, 42, W - 84, H - 84)

  ctx.setFillStyle('rgba(232, 195, 130, 0.16)')
  ctx.fillRect(W / 2 - 170, 84, 340, 48)
  ctx.setFillStyle('#f5d8a2')
  ctx.setFontSize(22)
  ctx.setTextAlign('center')
  ctx.fillText('自戎贡耕 · 会员推荐邀请制', W / 2, 116)

  ctx.setFillStyle('#fff8ec')
  ctx.setFontSize(54)
  ctx.fillText('挚友私域邀约函', W / 2, 214)

  ctx.setFillStyle('rgba(245, 216, 162, 0.88)')
  ctx.setFontSize(26)
  const inviter = (props.inviterName || '自戎贡耕会员').slice(0, 14)
  ctx.fillText(`${inviter} 诚邀您品鉴川南核心产区好农产`, W / 2, 276)

  ctx.setFillStyle('rgba(255, 248, 236, 0.08)')
  ctx.fillRect(84, 348, W - 168, 178)
  ctx.setStrokeStyle('rgba(232, 195, 130, 0.42)')
  ctx.setLineWidth(2)
  ctx.strokeRect(84, 348, W - 168, 178)

  ctx.setFillStyle('rgba(248, 241, 229, 0.72)')
  ctx.setFontSize(24)
  ctx.fillText(`专属邀请码（剩余名额 ${props.remainingInvites} / ${props.inviteQuota}）`, W / 2, 404)

  ctx.setFillStyle('#f8dfa8')
  ctx.setFontSize(52)
  ctx.fillText(props.inviteCode, W / 2, 480)

  const rewardLine = [
    props.rewardPoints > 0 ? `立赠 ${props.rewardPoints} 积分` : '',
    props.couponLabel || '无门槛新人礼券',
    '解锁直播与产地直发',
  ].filter(Boolean).join(' · ')
  ctx.setFillStyle('#ffd8db')
  ctx.setFontSize(23)
  ctx.fillText(rewardLine, W / 2, 592)

  const qrBoxSize = 336
  const qrX = (W - qrBoxSize) / 2
  const qrY = 648

  if (wxacodePath) {
    codeVisualMode.value = 'official_wxacode'
    ctx.setFillStyle('#ffffff')
    ctx.fillRect(qrX, qrY, qrBoxSize, qrBoxSize)
    ctx.drawImage(wxacodePath, qrX + 18, qrY + 18, qrBoxSize - 36, qrBoxSize - 36)
    ctx.setFillStyle('#f5d8a2')
    ctx.setFontSize(26)
    ctx.fillText('微信扫码或长按识别 · 直达小程序自动填码', W / 2, 1044)
  } else {
    codeVisualMode.value = 'code_card'
    ctx.setFillStyle('#faf6ef')
    ctx.fillRect(84, qrY + 24, W - 168, 286)
    ctx.setStrokeStyle('#c9a25b')
    ctx.setLineWidth(2)
    ctx.strokeRect(98, qrY + 38, W - 196, 258)

    ctx.setFillStyle('#7a5a26')
    ctx.setFontSize(24)
    ctx.fillText('微信搜索「自戎贡耕」小程序', W / 2, qrY + 106)
    ctx.setFillStyle('#1c1714')
    ctx.setFontSize(22)
    ctx.fillText('进入「我的 → 会员与积分」输入以下邀请码', W / 2, qrY + 150)

    ctx.setFillStyle('#dc2430')
    ctx.setFontSize(48)
    ctx.fillText(props.inviteCode, W / 2, qrY + 228)

    ctx.setFillStyle('#6b5e50')
    ctx.setFontSize(20)
    ctx.fillText('校验通过即刻开通 · 立享积分与无门槛礼券', W / 2, qrY + 276)

    ctx.setFillStyle('#f5d8a2')
    ctx.setFontSize(25)
    ctx.fillText('转发给微信好友，凭邀请码免审核开通', W / 2, 1044)
  }

  ctx.setFillStyle('rgba(248, 241, 229, 0.56)')
  ctx.setFontSize(21)
  ctx.fillText('自戎贡耕 · 一物一档产地溯源 · 同城鲜配与全国冷链直达', W / 2, 1088)

  ctx.draw(false, () => {
    setTimeout(() => {
      if (seq !== renderSeq || !props.open) return
      uni.canvasToTempFilePath(
        {
          canvasId: 'zrggInvitePoster',
          width: W,
          height: H,
          destWidth: W,
          destHeight: H,
          fileType: 'png',
          success: (res) => {
            if (seq !== renderSeq) return
            posterDataUrl.value = res.tempFilePath
            renderError.value = ''
          },
          fail: () => {
            if (seq !== renderSeq) return
            renderError.value = '海报生成失败，可点击下方重试或直接复制邀请码分享给好友。'
          },
        },
        instance?.proxy,
      )
    }, 60)
  })
  // #endif
}

function renderPoster() {
  const seq = ++renderSeq
  renderError.value = ''
  // #ifdef H5
  renderPosterH5()
  // #endif
  // #ifndef H5
  void renderPosterMp(seq)
  // #endif
}

function retryRender() {
  posterDataUrl.value = ''
  renderError.value = ''
  codeVisualMode.value = 'h5_qr'
  setTimeout(renderPoster, 30)
}

function copyInviteCode() {
  if (!props.inviteCode) return
  uni.setClipboardData({
    data: props.inviteCode,
    success: () => uni.showToast({ title: '邀请码已复制', icon: 'success' }),
  })
}

function savePoster() {
  if (!posterDataUrl.value) return
  // #ifdef H5
  const link = document.createElement('a')
  link.href = posterDataUrl.value
  link.download = `自戎贡耕-专属邀请海报-${props.inviteCode}.png`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  uni.showToast({ title: '海报已下载，可直接发微信群或朋友圈', icon: 'none' })
  // #endif
  // #ifndef H5
  uni.saveImageToPhotosAlbum({
    filePath: posterDataUrl.value,
    success: () => uni.showToast({ title: '已保存到手机相册', icon: 'success' }),
    fail: () => uni.showToast({ title: '请授权相册权限或长按海报保存', icon: 'none' }),
  })
  // #endif
}

function copyLink() {
  uni.setClipboardData({
    data: buildShareUrl(),
    success: () => uni.showToast({ title: '邀请链接已复制', icon: 'success' }),
  })
}

watch(
  () => [props.open, props.inviteCode, props.remainingInvites],
  ([isOpen]) => {
    if (isOpen) {
      posterDataUrl.value = ''
      setTimeout(renderPoster, 40)
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.poster-mask {
  position: fixed;
  inset: 0;
  z-index: 120;
  background: rgba(12, 10, 9, 0.72);
  backdrop-filter: blur(8px);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  box-sizing: border-box;
}
.poster-dialog {
  width: min(100%, 360px);
  max-height: 92vh;
  overflow-y: auto;
  background: var(--ui-video, #10291F);
  border: 1px solid rgba(255, 241, 214, 0.36);
  border-radius: 20px;
  padding: 16px 16px 18px;
  color: #FFFFFF;
  box-sizing: border-box;
}
.poster-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.poster-head-title {
  font-size: 17px;
  font-weight: 700;
  color: #FFF1D6;
}
.poster-close {
  margin: 0;
  width: 44px;
  height: 44px;
  line-height: 42px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.12);
  color: #FFFFFF;
  font-size: 24px;
}
.poster-close::after,
.poster-btn::after {
  border: 0;
}
.poster-stage {
  border-radius: 14px;
  overflow: hidden;
  background: #120f0d;
  min-height: 360px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.poster-preview-img {
  width: 100%;
  display: block;
}
.poster-loading {
  font-size: 13px;
  color: rgba(245, 216, 162, 0.75);
}
.poster-error {
  padding: 24px 18px;
  text-align: center;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}
.poster-error-title {
  font-size: 15px;
  font-weight: 700;
  color: #f8dfa8;
}
.poster-error-desc {
  font-size: 12px;
  line-height: 1.5;
  color: rgba(248, 241, 229, 0.72);
}
.poster-error-actions {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.poster-retry-btn,
.poster-copy-code-btn,
.poster-code-fallback {
  margin: 0;
  border-radius: 10px;
  font-size: 13px;
  font-weight: 600;
}
.poster-retry-btn::after,
.poster-copy-code-btn::after,
.poster-code-fallback::after {
  border: 0;
}
.poster-retry-btn {
  min-height: 44px;
  line-height: 44px;
  background: var(--ui-gold-soft, #FFF1D6);
  color: var(--ui-text, #202B23);
}
.poster-copy-code-btn {
  min-height: 44px;
  line-height: 42px;
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 241, 214, 0.45);
  color: #FFF1D6;
}
.poster-code-fallback {
  margin-top: 8px;
  width: 100%;
  min-height: 44px;
  line-height: 44px;
  background: transparent;
  color: #FFF1D6;
  font-size: 14px;
}
.poster-wxacode-retry {
  margin: 0 0 10px;
  width: 100%;
  min-height: 44px;
  line-height: 44px;
  border-radius: 12px;
  background: rgba(255, 241, 214, 0.16);
  border: 1px solid rgba(255, 241, 214, 0.45);
  color: #FFF1D6;
  font-size: 14px;
  font-weight: 700;
}
.poster-wxacode-retry::after {
  border: 0;
}
.poster-offscreen {
  position: fixed;
  left: -9999px;
  width: 750px;
  height: 1160px;
}
.poster-tip {
  display: block;
  text-align: center;
  font-size: 11px;
  color: rgba(248, 241, 229, 0.68);
  margin: 10px 0 12px;
}
.poster-actions {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.poster-btn {
  margin: 0;
  padding: 0 12px;
  height: 40px;
  line-height: 40px;
  border-radius: 11px;
  font-size: 13px;
  font-weight: 700;
}
.poster-btn--outline {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(232, 195, 130, 0.42);
  color: #f5d8a2;
}
.poster-btn--primary {
  background: linear-gradient(135deg, #f3d499 0%, #dfb062 100%);
  color: #211810;
}
</style>
