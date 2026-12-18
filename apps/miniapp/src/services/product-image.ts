/** Public product image sources for the consumer mini program.
 *
 * In the WeChat desktop simulator the API uses loopback HTTP, which must never
 * be used as a production image host. For development and storefront preview builds download the
 * public image to a WeChat temporary path first. If that fails, fall back to
 * the original direct URL so the simulator behaves like Phase 5 (with an HTTP
 * warning) instead of hiding valid product photos entirely.
 *
 * Production uses the URL unchanged and requires the configured HTTPS domain.
 */
import { imageUrl } from './api'

const activeDownloads = new Map<string, Promise<string>>()

function isLoopbackHttp(url: string): boolean {
  return /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//i.test(url)
}

function downloadPreview(url: string): Promise<string> {
  const current = activeDownloads.get(url)
  if (current) return current

  const request = new Promise<string>((resolve, reject) => {
    uni.downloadFile({
      url,
      success(result) {
        if (result.statusCode === 200 && result.tempFilePath) {
          resolve(result.tempFilePath)
        } else {
          reject(new Error('商品图片下载未返回有效的本地文件（HTTP ' + result.statusCode + '）'))
        }
      },
      fail(error) {
        reject(new Error(error.errMsg || '商品图片下载失败'))
      }
    })
  })
  activeDownloads.set(url, request)
  // Do not retain temporary file paths indefinitely or cache an error.
  const release = () => { if (activeDownloads.get(url) === request) activeDownloads.delete(url) }
  request.then(release, release)
  return request
}

export async function productImageSource(path: string | null | undefined): Promise<string> {
  if (path?.startsWith('/static/')) return path
  const url = imageUrl(path)
  if (!url) return ''

  // #ifdef MP-WEIXIN
  if ((import.meta.env.DEV || import.meta.env.VITE_STOREFRONT_PREVIEW === '1') && isLoopbackHttp(url)) {
    try {
      return await downloadPreview(url)
    } catch (error) {
      console.warn('[自戎贡耕] 小程序模拟器本地图片下载失败，回退到原始 HTTP 图片地址', error)
      return url
    }
  }
  // #endif

  return url
}
