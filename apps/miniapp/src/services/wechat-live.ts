type ChannelsOptions = {
  finderUserName: string
  fail: (error: { errMsg?: string }) => void
}

type WechatLiveRuntime = {
  openChannelsLive?: (options: ChannelsOptions & { feedId?: string; nonceId?: string }) => void
  openChannelsLiveNoticeInfo?: (options: ChannelsOptions) => void
  openChannelsUserProfile?: (options: ChannelsOptions) => void
}

declare const wx: WechatLiveRuntime

export function getWechatLiveRuntime(): WechatLiveRuntime | null {
  // #ifdef MP-WEIXIN
  if (typeof wx !== 'undefined') return wx
  // #endif
  return null
}
