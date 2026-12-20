import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import LiveStudioPanel from '../LiveStudioPanel.vue'
import type { LiveDetail, MerchantRoomState } from '../../api/live'

const api = vi.hoisted(() => ({
  liveRoomState: vi.fn(),
  rotateLiveStreamKey: vi.fn(),
  setLiveFeaturedProduct: vi.fn(),
  pushLiveCoupon: vi.fn(),
  postLiveHostComment: vi.fn(),
  deleteLiveComment: vi.fn(),
  muteLiveViewer: vi.fn(),
  unmuteLiveViewer: vi.fn(),
}))

vi.mock('../../api/merchant', () => ({
  merchantApi: api,
  merchantSession: { token: '' },
}))

class MockWebSocket {
  static OPEN = 1
  static CLOSED = 3
  static instances: MockWebSocket[] = []
  url: string
  onopen: (() => void) | null = null
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: ((event: Event) => void) | null = null
  onclose: ((event: CloseEvent) => void) | null = null
  readyState = MockWebSocket.OPEN
  send = vi.fn()
  close = vi.fn(() => {
    this.readyState = MockWebSocket.CLOSED
  })
  constructor(url: string) {
    this.url = url
    MockWebSocket.instances.push(this)
    queueMicrotask(() => {
      if (this.readyState === MockWebSocket.OPEN) {
        this.onopen?.()
      }
    })
  }
  emitMessage(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) } as MessageEvent)
  }
  emitClose(code = 1006, wasClean = false) {
    this.readyState = MockWebSocket.CLOSED
    this.onclose?.({ code, wasClean } as CloseEvent)
  }
}

class MockRTCPeerConnection {
  static instances: MockRTCPeerConnection[] = []
  iceGatheringState = 'complete'
  localDescription: { type: 'offer'; sdp: string } | null = { type: 'offer', sdp: 'v=0 offer' }
  addTrack = vi.fn()
  createOffer = vi.fn().mockResolvedValue({ type: 'offer', sdp: 'v=0 offer' })
  setLocalDescription = vi.fn().mockResolvedValue(undefined)
  setRemoteDescription = vi.fn().mockResolvedValue(undefined)
  addEventListener = vi.fn()
  removeEventListener = vi.fn()
  close = vi.fn()
  constructor() {
    MockRTCPeerConnection.instances.push(this)
  }
}

function createDeferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const sampleDetail: LiveDetail = {
  id: 'live-session-1',
  store_id: 'store-1',
  store_name: '青禾生态农场',
  title: '冬日鲜采草莓专场',
  description: '产地现摘直发',
  status: 'live',
  stream_mode: 'self_hosted',
  playback_hls_url: null,
  playback_flv_url: null,
  scheduled_at: '2026-12-12T10:00:00Z',
  started_at: '2026-12-12T10:05:00Z',
  ended_at: null,
  wechat_channels: null,
  featured_product_id: null,
  products: [
    {
      id: 'prod-1',
      name: '有机红颜草莓',
      price: 39.8,
      stock_quantity: 28,
      wechat_shop: null,
      available: true,
    },
  ],
  metrics: {
    orders: 12,
    paid_orders: 10,
    gross_amount: '480.00',
    refund_amount: '0.00',
  },
  shop_metrics: { orders: 0, paid_orders: 0, gross_cents: 0, refund_cents: 0 },
  wechat_shop_connection: {
    status: 'not_configured',
    shop_appid: null,
    shop_name: null,
    checked_at: null,
  },
  wechat_shop_attribution: null,
}

function makeRoomState(overrides: Partial<MerchantRoomState> = {}): MerchantRoomState {
  const base: MerchantRoomState = {
    session_id: 'live-session-1',
    store_id: 'store-1',
    store_name: '青禾生态农场',
    status: 'live',
    stream_mode: 'self_hosted',
    stream_online: false,
    viewer_count: 18,
    like_count: 64,
    featured_product_id: null,
    active_coupon: null,
    pinned_comment: null,
    comments: [],
    playback: {
      mode: 'self_hosted',
      stream_online: false,
      hls_url: 'http://127.0.0.1:8888/live/key1/index.m3u8',
      flv_url: null,
    },
    stream_config: {
      session_id: 'live-session-1',
      stream_mode: 'self_hosted',
      stream_key: 'demo-key-001',
      publish_token: 'pub-token-001',
      rtmp_server: 'rtmp://127.0.0.1:1935/live',
      rtmp_stream_key: 'demo-key-001',
      rtmp_url: 'rtmp://127.0.0.1:1935/live/demo-key-001',
      whip_url: 'http://127.0.0.1:8889/live/demo-key-001/whip',
      hls_url: 'http://127.0.0.1:8888/live/demo-key-001/index.m3u8',
      playback_hls_url: null,
      playback_flv_url: null,
      stream_online: false,
    },
    available_coupons: [
      {
        id: 'coupon-1',
        title: '直播间专属立减券',
        coupon_kind: 'fixed_amount',
        scope_type: 'store',
        store_id: 'store-1',
        discount_cents: 500,
        discount_bps: null,
        max_discount_cents: null,
        minimum_cents: 3000,
        starts_at: '2026-12-01T00:00:00Z',
        ends_at: '2026-12-31T23:59:59Z',
      },
    ],
    muted_user_ids: [],
  }
  return { ...base, ...overrides }
}

describe('LiveStudioPanel', () => {
  const originalWebSocket = globalThis.WebSocket
  const originalRTCPeerConnection = globalThis.RTCPeerConnection
  const originalFetch = globalThis.fetch
  const originalMediaDevices = navigator.mediaDevices
  const originalPlay = HTMLMediaElement.prototype.play
  const originalShowModal = HTMLDialogElement.prototype.showModal
  const originalClose = HTMLDialogElement.prototype.close

  beforeEach(() => {
    vi.resetAllMocks()
    MockWebSocket.instances = []
    MockRTCPeerConnection.instances = []
    vi.stubGlobal('WebSocket', MockWebSocket)
    HTMLMediaElement.prototype.play = vi.fn().mockResolvedValue(undefined)
    HTMLDialogElement.prototype.showModal = function showModal() {
      this.setAttribute('open', '')
    }
    HTMLDialogElement.prototype.close = function close() {
      this.removeAttribute('open')
    }
    api.liveRoomState.mockResolvedValue(makeRoomState())
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.stubGlobal('WebSocket', originalWebSocket)
    vi.stubGlobal('RTCPeerConnection', originalRTCPeerConnection)
    vi.stubGlobal('fetch', originalFetch)
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: originalMediaDevices,
    })
    HTMLMediaElement.prototype.play = originalPlay
    HTMLDialogElement.prototype.showModal = originalShowModal
    HTMLDialogElement.prototype.close = originalClose
  })

  it('loads room state, pins a featured product, and pushes a live coupon', async () => {
    api.setLiveFeaturedProduct.mockResolvedValue({ ok: true })
    api.pushLiveCoupon.mockResolvedValue({
      active_coupon: {
        id: 'coupon-1',
        title: '直播间专属立减券',
        discount_cents: 500,
        discount_bps: null,
        minimum_cents: 3000,
      },
    })

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    expect(wrapper.text()).toContain('直播中控台')
    expect(wrapper.text()).toContain('demo-key-001')
    expect(wrapper.text()).toContain('有机红颜草莓')

    const pinButton = wrapper.get('button.pin-btn')
    await pinButton.trigger('click')
    await flushPromises()
    expect(api.setLiveFeaturedProduct).toHaveBeenCalledWith('live-session-1', 'prod-1')
    expect(wrapper.emitted('featuredChanged')?.[0]).toEqual(['prod-1'])
    expect(wrapper.get('button.pin-btn').text()).toContain('讲解中')

    await wrapper.get('.coupon-push-row select').setValue('coupon-1')
    const pushBtn = wrapper.findAll('.coupon-push-row button').find(btn => btn.text() === '推送')!
    await pushBtn.trigger('click')
    await flushPromises()
    expect(api.pushLiveCoupon).toHaveBeenCalledWith('live-session-1', 'coupon-1')
    expect(wrapper.text()).toContain('当前展示中：直播间专属立减券')
    wrapper.unmount()
  })

  it('gates stream key rotation behind ActionConfirmDialog instead of window.confirm', async () => {
    api.rotateLiveStreamKey.mockResolvedValue({
      ...makeRoomState().stream_config,
      rtmp_stream_key: 'demo-key-002',
    })

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    const rotateBtn = wrapper.findAll('button').find(btn => btn.text() === '重置推流密钥')!
    await rotateBtn.trigger('click')
    await flushPromises()

    expect(api.rotateLiveStreamKey).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('重置推流密钥')
    const dialogEl = wrapper.get('dialog').element as HTMLDialogElement
    const confirmBtn = wrapper.findAll('dialog button').find(btn => btn.text() === '确认重置')!
    expect(confirmBtn.attributes('value')).toBe('confirm')
    dialogEl.returnValue = 'confirm'
    dialogEl.dispatchEvent(new Event('close'))
    await flushPromises()

    expect(api.rotateLiveStreamKey).toHaveBeenCalledWith('live-session-1')
    expect(wrapper.text()).toContain('demo-key-002')
    wrapper.unmount()
  })

  it('reconnects after abnormal close and 1013, clears heartbeats, restores init snapshot, and preserves private fields and WHIP broadcast', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })

    const mockTrack = { stop: vi.fn() }
    const mockStream = { getTracks: () => [mockTrack] }
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue(mockStream),
      },
    })
    vi.stubGlobal('RTCPeerConnection', MockRTCPeerConnection)
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      status: 201,
      text: vi.fn().mockResolvedValue('v=0 answer'),
    }))

    api.liveRoomState.mockResolvedValue(makeRoomState({
      muted_user_ids: ['user-muted-1'],
    }))

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    // Start browser WHIP broadcast before WS disconnect
    const startBroadcastBtn = wrapper.findAll('button').find(btn => btn.text() === '浏览器摄像头开播')!
    await startBroadcastBtn.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('停止摄像头推流')
    expect(MockRTCPeerConnection.instances).toHaveLength(1)
    const pc = MockRTCPeerConnection.instances[0]!
    expect(pc.close).not.toHaveBeenCalled()
    expect(mockTrack.stop).not.toHaveBeenCalled()

    // Initial WS connected and sending heartbeat
    expect(MockWebSocket.instances).toHaveLength(1)
    const ws1 = MockWebSocket.instances[0]!
    expect(wrapper.text()).toContain('实时通道已连')
    vi.advanceTimersByTime(20000)
    expect(ws1.send).toHaveBeenCalledTimes(1)
    expect(ws1.send).toHaveBeenCalledWith('ping')

    // Abnormal close (1006): clears heartbeat and retries after base delay (1000ms)
    ws1.emitClose(1006, false)
    await flushPromises()
    expect(wrapper.text()).toContain('实时通道重连中')

    vi.advanceTimersByTime(999)
    expect(MockWebSocket.instances).toHaveLength(1)
    vi.advanceTimersByTime(1)
    expect(MockWebSocket.instances).toHaveLength(2)
    const ws2 = MockWebSocket.instances[1]!

    // 1013 before open: applies exponential backoff (2000ms)
    ws2.emitClose(1013, true)
    vi.advanceTimersByTime(1999)
    expect(MockWebSocket.instances).toHaveLength(2)
    vi.advanceTimersByTime(1)
    expect(MockWebSocket.instances).toHaveLength(3)
    const ws3 = MockWebSocket.instances[2]!
    await flushPromises()
    expect(wrapper.text()).toContain('实时通道已连')

    // Old ws1 heartbeat stayed cleared, new ws3 heartbeat works
    vi.advanceTimersByTime(20000)
    expect(ws1.send).toHaveBeenCalledTimes(1)
    expect(ws3.send).toHaveBeenCalledTimes(1)
    expect(ws3.send).toHaveBeenCalledWith('ping')

    // 1013 after open: clears ws3 heartbeat and reconnects after 1000ms (backoff was reset on open)
    ws3.emitClose(1013, true)
    await flushPromises()
    expect(wrapper.text()).toContain('实时通道重连中')

    vi.advanceTimersByTime(1000)
    expect(MockWebSocket.instances).toHaveLength(4)
    const ws4 = MockWebSocket.instances[3]!
    await flushPromises()
    expect(wrapper.text()).toContain('实时通道已连')

    vi.advanceTimersByTime(20000)
    expect(ws3.send).toHaveBeenCalledTimes(1)
    expect(ws4.send).toHaveBeenCalledTimes(1)

    // Backend pushes public init snapshot upon reconnect
    ws4.emitMessage({
      type: 'init',
      state: {
        session_id: 'live-session-1',
        status: 'live',
        stream_mode: 'self_hosted',
        stream_online: true,
        playback: {
          mode: 'self_hosted',
          stream_online: true,
          hls_url: 'http://127.0.0.1:8888/live/recovered/index.m3u8',
          flv_url: null,
        },
        viewer_count: 99,
        like_count: 321,
        featured_product_id: 'prod-1',
        active_coupon: {
          id: 'coupon-1',
          title: '直播间专属立减券',
          coupon_kind: 'fixed_amount',
          scope_type: 'store',
          store_id: 'store-1',
          discount_cents: 500,
          discount_bps: null,
          max_discount_cents: null,
          minimum_cents: 3000,
          starts_at: '2026-12-01T00:00:00Z',
          ends_at: '2026-12-31T23:59:59Z',
        },
        pinned_comment: {
          id: 'c-pin',
          session_id: 'live-session-1',
          user_id: null,
          sender_role: 'merchant',
          sender_name: '主播',
          content: '断线期间更新的置顶公告',
          is_pinned: true,
          created_at: '2026-12-12T10:10:00Z',
        },
        comments: [
          {
            id: 'c-1',
            session_id: 'live-session-1',
            user_id: 'user-muted-1',
            sender_role: 'consumer',
            sender_name: '被禁言观众',
            content: '刚进来',
            is_pinned: false,
            created_at: '2026-12-12T10:09:00Z',
          },
          {
            id: 'c-pin',
            session_id: 'live-session-1',
            user_id: null,
            sender_role: 'merchant',
            sender_name: '主播',
            content: '断线期间更新的置顶公告',
            is_pinned: true,
            created_at: '2026-12-12T10:10:00Z',
          },
        ],
      },
    })
    await flushPromises()

    // Public snapshot fields synced
    expect(wrapper.text()).toContain('在线 99')
    expect(wrapper.text()).toContain('点赞 321')
    expect(wrapper.text()).toContain('实时弹幕互动（2）')
    expect(wrapper.text()).toContain('刚进来')
    expect(wrapper.text()).toContain('置顶公告：断线期间更新的置顶公告')
    expect(wrapper.get('button.pin-btn').text()).toContain('讲解中')
    expect(wrapper.emitted('featuredChanged')).toEqual([['prod-1']])
    expect(wrapper.text()).toContain('当前展示中：直播间专属立减券')

    // Merchant-private fields preserved
    expect(wrapper.text()).toContain('demo-key-001')
    expect(wrapper.text()).toContain('rtmp://127.0.0.1:1935/live')
    expect(wrapper.findAll('.coupon-push-row option').map(o => o.text())).toContain('直播间专属立减券（满¥30减¥5）')
    expect(wrapper.findAll('.chat-ops button').some(b => b.text() === '解禁')).toBe(true)

    // Ongoing WHIP broadcast unaffected
    expect(wrapper.text()).toContain('停止摄像头推流')
    expect(pc.close).not.toHaveBeenCalled()
    expect(mockTrack.stop).not.toHaveBeenCalled()

    wrapper.unmount()
    expect(pc.close).toHaveBeenCalledTimes(1)
    expect(mockTrack.stop).toHaveBeenCalledTimes(1)
  })

  it('syncs playback online state from init snapshot and does not auto-reconnect on clean 1000 close', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    expect(wrapper.find('video.monitor-video').exists()).toBe(false)
    expect(wrapper.find('.stream-dot.online').exists()).toBe(false)

    const ws1 = MockWebSocket.instances[0]!
    ws1.emitMessage({
      type: 'init',
      state: {
        session_id: 'live-session-1',
        stream_online: true,
        playback: {
          mode: 'self_hosted',
          stream_online: true,
          hls_url: 'http://127.0.0.1:8888/live/obs/index.m3u8',
          flv_url: null,
        },
      },
    })
    await flushPromises()

    expect(wrapper.find('video.monitor-video').exists()).toBe(true)
    expect(wrapper.find('.stream-dot.online').exists()).toBe(true)

    vi.advanceTimersByTime(20000)
    expect(ws1.send).toHaveBeenCalledTimes(1)

    ws1.emitClose(1000, true)
    await flushPromises()
    expect(wrapper.text()).toContain('实时通道重连中')

    vi.advanceTimersByTime(30000)
    expect(ws1.send).toHaveBeenCalledTimes(1)
    expect(MockWebSocket.instances).toHaveLength(1)
    wrapper.unmount()
  })

  it('cancels old connection and retry on session switch and blocks stale WS callbacks and stale HTTP responses', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    expect(MockWebSocket.instances).toHaveLength(1)
    const ws1 = MockWebSocket.instances[0]!
    expect(ws1.url).toContain('live-session-1')
    const staleOnMessage = ws1.onmessage
    const staleOnClose = ws1.onclose

    // Disconnect ws1 so a reconnect timer for session 1 is pending
    ws1.emitClose(1006, false)

    // Start a slow refresh HTTP request for session 1
    const staleRefresh = createDeferred<MerchantRoomState>()
    api.liveRoomState.mockImplementationOnce(() => staleRefresh.promise)
    const refreshBtn = wrapper.findAll('button').find(btn => btn.text() === '刷新')!
    await refreshBtn.trigger('click')

    // Switch to session 2 before session 1's reconnect or refresh completes
    const session2Detail: LiveDetail = { ...sampleDetail, id: 'live-session-2', title: '晚间果蔬专场' }
    const session2State = makeRoomState({
      session_id: 'live-session-2',
      viewer_count: 77,
      stream_config: {
        ...makeRoomState().stream_config,
        session_id: 'live-session-2',
        rtmp_stream_key: 'session-2-key',
      },
    })
    api.liveRoomState.mockResolvedValueOnce(session2State)

    await wrapper.setProps({ detail: session2Detail })
    await flushPromises()

    expect(MockWebSocket.instances).toHaveLength(2)
    const ws2 = MockWebSocket.instances[1]!
    expect(ws2.url).toContain('live-session-2')
    expect(wrapper.text()).toContain('在线 77')
    expect(wrapper.text()).toContain('session-2-key')

    // Advancing timers must NOT trigger session 1's cancelled reconnect
    vi.advanceTimersByTime(5000)
    expect(MockWebSocket.instances).toHaveLength(2)

    // Resolving session 1's stale HTTP response must NOT overwrite session 2 or open a new WS
    staleRefresh.resolve(makeRoomState({
      session_id: 'live-session-1',
      viewer_count: 999,
      stream_config: {
        ...makeRoomState().stream_config,
        rtmp_stream_key: 'stale-key-1',
      },
    }))
    await flushPromises()
    expect(wrapper.text()).toContain('在线 77')
    expect(wrapper.text()).toContain('session-2-key')
    expect(wrapper.text()).not.toContain('999')
    expect(wrapper.text()).not.toContain('stale-key-1')
    expect(MockWebSocket.instances).toHaveLength(2)

    // Invoking stale WS callbacks from session 1 must be ignored
    staleOnMessage?.({ data: JSON.stringify({ type: 'viewer_count', viewer_count: 888 }) } as MessageEvent)
    staleOnClose?.({ code: 1006, wasClean: false } as CloseEvent)
    await flushPromises()
    expect(wrapper.text()).toContain('在线 77')
    expect(wrapper.text()).not.toContain('888')
    vi.advanceTimersByTime(5000)
    expect(MockWebSocket.instances).toHaveLength(2)

    // Switching again while ws2 is open closes ws2 and stops its heartbeat
    const session3Detail: LiveDetail = { ...sampleDetail, id: 'live-session-3', title: '清晨现摘专场' }
    api.liveRoomState.mockResolvedValueOnce(makeRoomState({ session_id: 'live-session-3', viewer_count: 5 }))
    await wrapper.setProps({ detail: session3Detail })
    await flushPromises()

    expect(ws2.close).toHaveBeenCalledTimes(1)
    ws2.send.mockClear()
    vi.advanceTimersByTime(25000)
    expect(ws2.send).not.toHaveBeenCalled()

    wrapper.unmount()
  })

  it('cleans up active WS, heartbeat, pending reconnect, and in-flight HTTP on unmount', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })

    // 1. Unmount while a reconnect timer is pending
    const wrapper1 = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()
    const ws1 = MockWebSocket.instances[0]!
    vi.advanceTimersByTime(20000)
    expect(ws1.send).toHaveBeenCalledTimes(1)

    ws1.emitClose(1006, false)
    vi.advanceTimersByTime(500)
    expect(MockWebSocket.instances).toHaveLength(1)

    wrapper1.unmount()
    vi.advanceTimersByTime(30000)
    expect(MockWebSocket.instances).toHaveLength(1)
    expect(ws1.send).toHaveBeenCalledTimes(1)

    // 2. Unmount while WS is actively connected
    const wrapper2 = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()
    expect(MockWebSocket.instances).toHaveLength(2)
    const ws2 = MockWebSocket.instances[1]!
    const savedOnClose = ws2.onclose

    wrapper2.unmount()
    expect(ws2.close).toHaveBeenCalledTimes(1)
    savedOnClose?.({ code: 1006, wasClean: false } as CloseEvent)
    vi.advanceTimersByTime(30000)
    expect(MockWebSocket.instances).toHaveLength(2)
    expect(ws2.send).not.toHaveBeenCalled()

    // 3. Unmount while initial HTTP loadRoom() is still in flight
    const pendingLoad = createDeferred<MerchantRoomState>()
    api.liveRoomState.mockImplementationOnce(() => pendingLoad.promise)
    const wrapper3 = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    wrapper3.unmount()

    pendingLoad.resolve(makeRoomState())
    await flushPromises()
    expect(MockWebSocket.instances).toHaveLength(2)
  })

  it('renders live report metrics bar from room state and updates peak viewers on WS', async () => {
    api.liveRoomState.mockResolvedValue(makeRoomState({
      viewer_count: 18,
      peak_viewer_count: 42,
      total_view_count: 156,
      metrics: {
        orders: 9,
        paid_orders: 8,
        gross_amount: '358.20',
        refund_amount: '0.00',
      },
    }))

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()

    const reportBar = wrapper.get('.studio-report-bar')
    expect(reportBar.text()).toContain('本场实时战报')
    expect(reportBar.text()).toContain('当前在线')
    expect(reportBar.text()).toContain('18')
    expect(reportBar.text()).toContain('峰值在线')
    expect(reportBar.text()).toContain('42')
    expect(reportBar.text()).toContain('累计观看')
    expect(reportBar.text()).toContain('156')
    expect(reportBar.text()).toContain('直播成单')
    expect(reportBar.text()).toContain('9')
    expect(reportBar.text()).toContain('直播成交额')
    expect(reportBar.text()).toContain('¥358.20')

    const ws1 = MockWebSocket.instances[0]!
    ws1.emitMessage({ type: 'viewer_count', viewer_count: 60 })
    await flushPromises()
    expect(reportBar.text()).toContain('60')
    wrapper.unmount()
  })

  it('handles order_ticker banner and real-time user_muted sync over WebSocket without reloading room state', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })

    api.liveRoomState.mockResolvedValue(makeRoomState({
      comments: [
        {
          id: 'c-user-1',
          session_id: 'live-session-1',
          user_id: 'viewer-99',
          sender_role: 'consumer',
          sender_name: '自戎邻友8899',
          content: '玉米怎么保存？',
          is_pinned: false,
          created_at: '2026-12-12T10:05:00Z',
        },
      ],
      muted_user_ids: [],
    }))

    const wrapper = mount(LiveStudioPanel, { props: { detail: sampleDetail } })
    await flushPromises()
    expect(api.liveRoomState).toHaveBeenCalledTimes(1)
    expect(wrapper.find('.order-ticker-banner').exists()).toBe(false)
    expect(wrapper.findAll('.chat-ops button').some(b => b.text() === '禁言')).toBe(true)

    const ws1 = MockWebSocket.instances[0]!
    ws1.emitMessage({
      type: 'order_ticker',
      session_id: 'live-session-1',
      buyer_name: '张**',
      product_name: '嫩甜玉米',
      quantity: 2,
    })
    await flushPromises()

    const banner = wrapper.get('.order-ticker-banner')
    expect(banner.text()).toContain('实时成单播报')
    expect(banner.text()).toContain('张** 刚刚拍下了 嫩甜玉米 × 2')
    expect(banner.classes()).not.toContain('faded')

    vi.advanceTimersByTime(6000)
    await flushPromises()
    expect(wrapper.get('.order-ticker-banner').classes()).toContain('faded')
    expect(wrapper.get('.order-ticker-banner').text()).toContain('张** 刚刚拍下了 嫩甜玉米 × 2')

    ws1.emitMessage({ type: 'user_muted', user_id: 'viewer-99', muted: true })
    await flushPromises()
    expect(wrapper.findAll('.chat-ops button').some(b => b.text() === '解禁')).toBe(true)

    ws1.emitMessage({ type: 'user_muted', user_id: 'viewer-99', muted: false })
    await flushPromises()
    expect(wrapper.findAll('.chat-ops button').some(b => b.text() === '禁言')).toBe(true)

    expect(api.liveRoomState).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
