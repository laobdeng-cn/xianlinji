import { platformSession, request } from './qualification'
import { ApiError } from './merchant'

export type BannerLinkType = 'category' | 'product' | 'live' | 'membership' | 'none'

export interface StorefrontBanner {
  id: string
  kicker: string
  title: string
  headline: string
  caption: string
  image_url: string | null
  has_uploaded_image: boolean
  link_type: BannerLinkType
  link_target: string
  sort_order: number
  is_active: boolean
  updated_at: string
}

export interface StorefrontSettings {
  hot_searches: string[]
  club_banner_copy: string
}

export interface ReadinessCheckItem {
  key: string
  title: string
  status: 'ready' | 'warn' | 'blocked'
  detail: string
  action: string
}

export interface ProductionReadiness {
  checked_at: string
  ready_count: number
  total_count: number
  blocked_count: number
  storage: {
    backend: 'local' | 's3'
    ready: boolean
    s3_active: boolean
    bucket: string | null
    cdn_base_url: string | null
    missing: string[]
  }
  checks: ReadinessCheckItem[]
}

export const storefrontCmsApi = {
  banners: () => request<{ items: StorefrontBanner[] }>('/storefront/banners', 'platform'),
  createBanner: (payload: Omit<StorefrontBanner, 'id' | 'has_uploaded_image' | 'updated_at'>) =>
    request<StorefrontBanner>('/storefront/banners', 'platform', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateBanner: (id: string, payload: Partial<Omit<StorefrontBanner, 'id' | 'has_uploaded_image' | 'updated_at'>>) =>
    request<StorefrontBanner>(`/storefront/banners/${encodeURIComponent(id)}`, 'platform', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  uploadBannerImage: async (id: string, file: File): Promise<StorefrontBanner> => {
    const body = new FormData()
    body.set('file', file)
    const response = await fetch(`/api/v1/platform/storefront/banners/${encodeURIComponent(id)}/image`, {
      method: 'PUT',
      headers: { Authorization: `Bearer ${platformSession.token}` },
      body,
    })
    if (!response.ok) {
      const err = await response.json().catch(() => ({})) as { detail?: string }
      throw new ApiError(response.status, err.detail || `上传失败（HTTP ${response.status}）`)
    }
    return await response.json() as StorefrontBanner
  },
  deleteBanner: (id: string) =>
    request<void>(`/storefront/banners/${encodeURIComponent(id)}`, 'platform', { method: 'DELETE' }),
  settings: () => request<StorefrontSettings>('/storefront/settings', 'platform'),
  saveSettings: (payload: StorefrontSettings) =>
    request<StorefrontSettings>('/storefront/settings', 'platform', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  readiness: () => request<ProductionReadiness>('/readiness', 'platform'),
}
