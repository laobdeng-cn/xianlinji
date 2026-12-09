import { requestCatalog } from './api'
import { regionParams, type BrowseRegion } from './browse-region'

export interface ConfiguredRegion extends BrowseRegion {
  code: string; banner_title: string | null; banner_subtitle: string | null; category_ids: string[]
}

export function fetchRegionalHome(region: BrowseRegion) {
  const query = Object.entries(regionParams(region)).map(([key,value]) => key + '=' + encodeURIComponent(value)).join('&')
  return requestCatalog<{ content: ConfiguredRegion | null }>('/api/v1/catalog/regional-home?' + query)
}

export async function fetchRegionDirectory() {
  const rows: ConfiguredRegion[] = []
  while (true) {
    const page = await requestCatalog<{ items: ConfiguredRegion[]; has_more:boolean }>('/api/v1/catalog/regions?offset=' + rows.length)
    rows.push(...page.items)
    if (!page.has_more || !page.items.length) return rows
  }
}
