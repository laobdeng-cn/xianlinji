export interface BrowseRegion {
  province: string
  city: string
  district: string
}

export function regionParams(value?: BrowseRegion | null) {
  return value ? { region_province:value.province, region_city:value.city, region_district:value.district } : {}
}

const regionKey = 'xianlinji:browse-region:v1'
const recentKey = 'xianlinji:browse-region-recent:v1'

type City = { name: string; districts: string[] }
type Province = { name: string; cities: City[] }
const cities = (rows: Record<string, string[]>): City[] => Object.entries(rows).map(([name, districts]) => ({ name, districts }))

// A quick directory for the storefront's launch region. The native picker covers other regions.
const localDirectory: Province[] = [
  { name: '四川省', cities: cities({
    自贡市: ['富顺县', '大安区', '沿滩区', '荣县', '自流井区', '贡井区'],
    成都市: ['锦江区', '青羊区', '金牛区', '武侯区', '成华区', '龙泉驿区', '温江区', '双流区', '郫都区', '都江堰市'],
    泸州市: ['江阳区', '龙马潭区', '纳溪区', '泸县', '合江县', '叙永县', '古蔺县'],
    宜宾市: ['翠屏区', '南溪区', '叙州区', '江安县', '长宁县', '高县', '筠连县', '珙县', '兴文县', '屏山县'],
    内江市: ['市中区', '东兴区', '威远县', '资中县', '隆昌市'],
    乐山市: ['市中区', '沙湾区', '五通桥区', '金口河区', '犍为县', '井研县', '夹江县', '沐川县', '峨眉山市'],
  }) },
  { name: '重庆市', cities: cities({
    重庆市: ['北碚区', '渝北区', '渝中区', '江北区', '沙坪坝区', '九龙坡区', '南岸区', '巴南区', '大渡口区', '合川区', '璧山区'],
  }) },
]

export const regionPage = '/pages/region/index'
export const popularCities = localDirectory.flatMap(province => province.cities.map(city => ({ province: province.name, city: city.name })))

export function regionValue(values: unknown): BrowseRegion | null {
  if (!Array.isArray(values) || values.length !== 3 || !values.every(value => typeof value === 'string' && value.trim() && value.length <= 40)) return null
  const [province, city, district] = values.map(value => value.trim())
  if ([province, city, district].some(value => /^(全部|全省|全市|市辖区)$/.test(value))) return null
  return { province, city, district }
}
function normalize(row: unknown) {
  if (!row || typeof row !== 'object') return null
  const { province, city, district } = row as Partial<BrowseRegion>
  return regionValue([province, city, district])
}
export function readBrowseRegion() {
  try { return normalize(uni.getStorageSync(regionKey)) } catch { return null }
}
export function regionLabel(region: BrowseRegion, separator = ' · ') {
  return [...new Set([region.province, region.city, region.district])].join(separator)
}
export function recentBrowseRegions(): BrowseRegion[] {
  try {
    const stored: unknown = uni.getStorageSync(recentKey)
    return Array.isArray(stored) ? stored.map(normalize).filter((row): row is BrowseRegion => row !== null) : []
  } catch { return [] }
}
export function saveBrowseRegion(region: BrowseRegion) {
  const normalized = normalize(region)
  if (!normalized) throw new Error('请选择完整的省、市、区县')
  uni.setStorageSync(regionKey, normalized)
  const label = regionLabel(normalized)
  const next = [normalized, ...recentBrowseRegions().filter(row => regionLabel(row) !== label)].slice(0, 5)
  try { uni.setStorageSync(recentKey, next) } catch { /* The current selection is already saved. */ }
}
export function provinceNames() { return localDirectory.map(province => province.name) }
export function cityNames(province: string) { return localDirectory.find(row => row.name === province)?.cities.map(city => city.name) ?? [] }
export function districtNames(province: string, city: string) {
  return localDirectory.find(row => row.name === province)?.cities.find(row => row.name === city)?.districts ?? []
}
