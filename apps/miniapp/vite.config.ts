import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'

export default defineConfig({
  plugins: [uni()],
  // H5 development uses same-origin /api. MP-WEIXIN uses VITE_API_BASE_URL
  // or 127.0.0.1 by default in the desktop simulator.
  server: {
    proxy: {
      '/api': {
        target: process.env.XIANLINJI_H5_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
        ws: true
      },
      '/live-hls': {
        target: process.env.XIANLINJI_H5_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true
      },
      '/live-rtc': {
        target: process.env.XIANLINJI_H5_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true
      }
    }
  }
})
