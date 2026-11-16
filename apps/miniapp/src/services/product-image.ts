/** Preview local HTTP product images without handing HTTP URLs to wx <image>.
 *
 * Only WeChat DEV builds with a loopback backend use the binary -> local file
 * adapter. Release builds and non-loopback images remain standard HTTPS URLs.
 * Backend serves PUBLIC, approved product images here. Do not use for private
 * qualification documents, credentials, or other authenticated resources.
 */
import { imageUrl } from './api'

// Minimal native WeChat FS typing; no global WeChat SDK typings are required
// by uni-app's shared TypeScript build.
declare const wx: {
  env: { USER_DATA_PATH: string }
  getFileSystemManager(): {
    writeFile(options: {
      filePath: string
      data: ArrayBuffer
      success(): void
      fail(error: { errMsg?: string }): void
    }): void
  }
}

const pending = new Map<string, Promise<string>>()
let fileSequence = 0

function isLoopbackHttp(url: string): boolean {
  return /^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\//i.test(url)
}

function localImage(url: string): Promise<string> {
  const previous = pending.get(url)
  if (previous) return previous

  const task = new Promise<string>((resolve, reject) => {
    uni.request({
      url,
      method: 'GET',
      timeout: 12000,
      responseType: 'arraybuffer',
      success(res) {
        if (res.statusCode !== 200 || !(res.data instanceof ArrayBuffer)) {
          reject(new Error('商品图片请求失败或返回的不是图片数据'))
          return
        }
        const headers = res.header as Record<string, string>
        const mime = String(headers['content-type'] || headers['Content-Type'] || '').toLowerCase()
        const type = /^image\/(jpeg|jpg|png|webp)(?:;|$)/.exec(mime)
        if (!type || res.data.byteLength > 8 * 1024 * 1024) {
          reject(new Error('商品图片格式无效或超过 8MB'))
          return
        }
        const extension = type[1] === 'jpeg' || type[1] === 'jpg' ? 'jpg' : type[1]
        // #ifdef MP-WEIXIN
        const localPath = `${wx.env.USER_DATA_PATH}/xlj-preview-${Date.now()}-${++fileSequence}.${extension}`
        wx.getFileSystemManager().writeFile({
          filePath: localPath,
          data: res.data,
          success() { resolve(localPath) },
          fail(error) { reject(new Error(error.errMsg || '本地图片写入失败')) }
        })
        // #endif
        // #ifndef MP-WEIXIN
        reject(new Error('此平台不支持本地图片文件写入'))
        // #endif
      },
      fail(error) { reject(new Error(error.errMsg || '商品图片请求失败')) }
    })
  })
  pending.set(url, task)
  // Remove failures so the user can retry on a later page visit.
  task.catch(() => { if (pending.get(url) === task) pending.delete(url) })
  return task
}

export async function productImageSource(path: string | null | undefined): Promise<string> {
  const absolute = imageUrl(path)
  if (!absolute) return ''
  // #ifdef MP-WEIXIN
  if (import.meta.env.DEV && isLoopbackHttp(absolute)) {
    return localImage(absolute)
  }
  // #endif
  return absolute
}
