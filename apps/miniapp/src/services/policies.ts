declare const wx: { openPrivacyContract?: (options: { fail: () => void }) => void }

export function openPolicy(kind: 'terms' | 'privacy', version?: string) {
  const query = '?kind=' + kind + (version ? '&version=' + encodeURIComponent(version) : '')
  uni.navigateTo({ url: '/pages/legal/terms' + query })
}

export function openNativePrivacy() {
  const showPrivacyNotice = (content: string) => uni.showModal({ title: '隐私政策', content, showCancel: false })
  // #ifdef MP-WEIXIN
  if (typeof wx.openPrivacyContract === 'function') {
    wx.openPrivacyContract({ fail: () => showPrivacyNotice('暂时无法打开隐私保护指引，请稍后重试。') })
    return
  }
  // #endif
  showPrivacyNotice('请在微信小程序内查看自戎贡耕的隐私保护指引。')
}
