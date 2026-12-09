<template>
  <view class="region-page">
    <view class="reg-sticky">
      <view class="reg-nav" :style="{ paddingTop: navTop + 'px' }">
        <view class="reg-nav-bar" :style="{ height: navHeight + 'px' }">
          <button class="reg-nav-back" aria-label="返回" @tap="back">
            <view class="reg-back-chevron" aria-hidden="true" />
          </button>
          <text class="reg-nav-title" role="heading">选择地区</text>
          <view class="reg-nav-spacer" aria-hidden="true" />
        </view>
      </view>

      <view class="search-wrap">
        <view class="region-search">
          <image class="search-icon" src="/static/storefront/icons/search.svg" mode="aspectFit" aria-hidden="true" />
          <input
            v-model="filter"
            class="region-input"
            placeholder="搜索省、市、区县"
            placeholder-class="region-placeholder"
            aria-label="搜索省、市、区县"
            maxlength="40"
            confirm-type="search"
          />
          <button v-if="filter" class="filter-clear" aria-label="清空地区关键词" @tap="filter = ''">×</button>
        </view>
      </view>
    </view>

    <view class="region-body">
      <!-- 当前浏览地区卡片 -->
      <view class="reg-card current-card">
        <view class="current-top">
          <view class="current-heading">
            <image class="pin-icon" src="/static/storefront/icons/region-pin-red.svg" mode="aspectFit" aria-hidden="true" />
            <text class="current-title">当前浏览地区</text>
          </view>
          <text class="current-label" :class="{ empty: !currentLabel }">{{ currentDisplay || '尚未选择地区' }}</text>
        </view>
        <view class="current-bottom">
          <text class="region-caption">地区选择用于浏览，实际配送范围以收货地址校验为准。</text>
          <button v-if="current" class="farms-pill" @tap="openLocalFarms">查看当地农场 ›</button>
        </view>
      </view>

      <!-- 搜索结果视图 -->
      <view v-if="filter && filter.trim()" class="reg-card search-card">
        <text class="card-title">搜索结果</text>
        <template v-if="searchMatches.length">
          <view class="search-results">
            <button
              v-for="entry in searchMatches"
              :key="entry.id"
              class="search-result"
              :class="{
                chosen: entry.district
                  ? pending?.province === entry.province && pending?.city === entry.city && pending?.district === entry.district
                  : entry.city
                    ? province === entry.province && city === entry.city
                    : province === entry.province
              }"
              :title="entry.context ? entry.label + ' · ' + entry.context : entry.label"
              @tap="chooseSearch(entry)"
            >
              <text class="search-main">{{ entry.label }}</text>
              <text v-if="entry.context" class="search-context">{{ entry.context }}</text>
            </button>
          </view>
          <!-- #ifdef MP-WEIXIN -->
          <view class="region-tools">
            <picker mode="region" :value="pickerValue" @change="pickNative">
              <view class="other-regions" role="button">找不到所需地区？选择其他地区 ›</view>
            </picker>
          </view>
          <!-- #endif -->
        </template>
        <view v-else class="region-no-result">
          <text class="empty-title">未找到匹配地区</text>
          <text class="region-caption">试试省、市或区县的简称。</text>
          <!-- #ifdef MP-WEIXIN -->
          <picker mode="region" :value="pickerValue" @change="pickNative">
            <view class="other-regions" role="button">选择其他地区 ›</view>
          </picker>
          <!-- #endif -->
        </view>
      </view>

      <!-- 默认视图：快捷选择 + 省市区三级联动 -->
      <template v-else>
        <view v-if="common.length || popular.length" class="reg-card quick-card">
          <text class="card-title">快捷选择</text>

          <view v-if="common.length" class="quick-group">
            <view class="quick-label">
              <image class="quick-icon" src="/static/storefront/icons/region-clock-gray.svg" mode="aspectFit" aria-hidden="true" />
              <text class="quick-label-text">常用地区</text>
            </view>
            <view class="region-chips">
              <button
                v-for="entry in common"
                :key="regionLabel(entry)"
                class="region-chip"
                :class="{ chosen: pending?.province === entry.province && pending?.city === entry.city && pending?.district === entry.district }"
                :title="regionLabel(entry)"
                @tap="chooseCommon(entry)"
              >
                <text class="chip-text">{{ entry.district || entry.city || regionLabel(entry) }}</text>
              </button>
            </view>
          </view>

          <view v-if="popular.length" class="quick-group" :class="{ 'quick-group--spaced': common.length }">
            <view class="quick-label">
              <image class="quick-icon" src="/static/storefront/icons/region-flame-red.svg" mode="aspectFit" aria-hidden="true" />
              <text class="quick-label-text">热门城市</text>
            </view>
            <view class="region-chips">
              <button
                v-for="entry in popular"
                :key="entry.province + '-' + entry.city"
                class="region-chip"
                :class="{ chosen: province === entry.province && city === entry.city }"
                :title="entry.province + ' ' + entry.city"
                @tap="choosePopular(entry.province, entry.city)"
              >
                <text class="chip-text">{{ entry.city }}</text>
              </button>
            </view>
          </view>
        </view>

        <view class="reg-card cascade-card">
          <view class="cascade-head">
            <text class="card-title">省市区县选择</text>
            <view class="breadcrumb">
              <image class="crumb-pin" src="/static/storefront/icons/region-pin-red.svg" mode="aspectFit" aria-hidden="true" />
              <text class="crumb-text">{{ breadcrumbs || '请选择省、市、区县' }}</text>
            </view>
          </view>

          <view class="col-headers" aria-hidden="true">
            <text class="col-header">省份</text>
            <text class="col-header">城市</text>
            <text class="col-header">区县</text>
          </view>

          <view class="region-columns">
            <scroll-view scroll-y class="region-column" aria-label="省份列表">
              <button
                v-for="name in provinces"
                :key="name"
                class="region-row"
                :class="{ chosen: province === name }"
                :title="name"
                :aria-label="name"
                :aria-pressed="province === name"
                @tap="chooseProvince(name)"
              >
                <text class="row-label">{{ name }}</text>
                <text class="row-indicator" aria-hidden="true">›</text>
              </button>
              <text v-if="!provinces.length" class="column-empty">暂无省份</text>
            </scroll-view>

            <scroll-view :key="province" scroll-y class="region-column region-column--mid" aria-label="城市列表">
              <button
                v-for="name in cities"
                :key="name"
                class="region-row"
                :class="{ chosen: city === name }"
                :title="name"
                :aria-label="name"
                :aria-pressed="city === name"
                @tap="chooseCity(name)"
              >
                <text class="row-label">{{ name }}</text>
                <text class="row-indicator" aria-hidden="true">›</text>
              </button>
              <text v-if="!cities.length" class="column-empty">{{ province ? '暂无可选城市' : '请先选择省份' }}</text>
            </scroll-view>

            <scroll-view :key="province + '/' + city" scroll-y class="region-column" aria-label="区县列表">
              <button
                v-for="name in districts"
                :key="name"
                class="region-row"
                :class="{ chosen: pending?.province === province && pending?.city === city && pending?.district === name }"
                :title="name"
                :aria-label="name"
                :aria-pressed="pending?.province === province && pending?.city === city && pending?.district === name"
                @tap="chooseDistrict(name)"
              >
                <text class="row-label">{{ name }}</text>
                <text
                  v-if="pending?.province === province && pending?.city === city && pending?.district === name"
                  class="row-check"
                  aria-hidden="true"
                >✓</text>
              </button>
              <text v-if="!districts.length" class="column-empty">{{ city ? '暂无可选区县' : '请先选择城市' }}</text>
            </scroll-view>
          </view>

          <!-- #ifdef MP-WEIXIN -->
          <view class="region-tools">
            <picker mode="region" :value="pickerValue" @change="pickNative">
              <view class="other-regions" role="button">找不到所需地区？选择其他地区 ›</view>
            </picker>
          </view>
          <!-- #endif -->
        </view>
      </template>

      <text v-if="error" class="region-error" role="alert">{{ error }}</text>
    </view>

    <!-- 底部固定确认栏 -->
    <view class="region-footer">
      <view class="pending-row">
        <text class="pending-caption">{{ pending ? '待切换地区' : '请选择完整的省、市、区县' }}</text>
        <text v-if="pending" class="pending-value">{{ regionLabel(pending) }}</text>
      </view>
      <button
        class="region-primary"
        :class="{ 'is-disabled': !pending || saving }"
        :disabled="!pending || saving"
        @tap="confirmRegion"
      >
        <text class="region-primary-text">{{ saving ? '正在保存…' : '确认选择' }}</text>
      </button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, getCurrentInstance, onMounted, onUnmounted, ref } from 'vue'
import { onShow, onUnload } from '@dcloudio/uni-app'
import {
  cityNames, districtNames, popularCities, provinceNames, readBrowseRegion, recentBrowseRegions, regionLabel, regionValue,
  saveBrowseRegion, type BrowseRegion,
} from '@/services/browse-region'
import { fetchRegionDirectory, type ConfiguredRegion } from '@/services/market-region'

const navTop = ref(0)
const navHeight = ref(44)
// #ifdef MP-WEIXIN
function measureNav() {
  const info = typeof uni.getWindowInfo === 'function' ? uni.getWindowInfo() : uni.getSystemInfoSync()
  const capsule = uni.getMenuButtonBoundingClientRect()
  navTop.value = info.statusBarHeight || 0
  const valid = capsule.width > 0 && capsule.top >= navTop.value
  navHeight.value = valid ? Math.max(44, capsule.height + 2 * (capsule.top - navTop.value)) : 44
}
measureNav()
onMounted(() => uni.onWindowResize?.(measureNav))
onUnmounted(() => uni.offWindowResize?.(measureNav))
// #endif

type SearchLevel = 'province' | 'city' | 'district'
interface SearchMatch {
  id: string
  label: string
  context: string
  level: SearchLevel
  province: string
  city: string
  district: string
}
interface PopularCity {
  province: string
  city: string
}
interface DirectoryCity {
  name: string
  districts: string[]
}
interface DirectoryProvince {
  name: string
  cities: DirectoryCity[]
}

const defaults: BrowseRegion[] = [
  { province: '四川省', city: '自贡市', district: '富顺县' },
  { province: '重庆市', city: '重庆市', district: '北碚区' },
  { province: '四川省', city: '成都市', district: '锦江区' },
]
const featuredPopularCities: PopularCity[] = [
  { province: '四川省', city: '自贡市' },
  { province: '重庆市', city: '重庆市' },
  { province: '四川省', city: '成都市' },
]

const current = ref<BrowseRegion | null>(null)
const configuredRegions = ref<ConfiguredRegion[]>([])
const recent = ref<BrowseRegion[]>([])
const province = ref('')
const city = ref('')
const filter = ref('')
const pending = ref<BrowseRegion | null>(null)
const error = ref('')
const saving = ref(false)
const page = getCurrentInstance()?.proxy as { getOpenerEventChannel?: () => { emit: (name: string) => void } } | undefined
const dirty = ref(false)
let finishTimer: ReturnType<typeof setTimeout> | null = null
let directoryRequest = 0

function cityKey(provinceName: string, cityName: string) {
  return `${provinceName}\0${cityName}`
}

const normalizedConfigured = computed<BrowseRegion[]>(() => {
  const valid = configuredRegions.value
    .map(row => regionValue([row.province, row.city, row.district]))
    .filter((row): row is BrowseRegion => row !== null)
  return [...new Map(valid.map(row => [regionLabel(row), row])).values()]
})

const directory = computed<DirectoryProvince[]>(() => {
  const provinceMap = new Map<string, Map<string, Set<string>>>()
  const addEntry = (provinceName: string, cityName: string, districtName?: string) => {
    let cityMap = provinceMap.get(provinceName)
    if (!cityMap) {
      cityMap = new Map<string, Set<string>>()
      provinceMap.set(provinceName, cityMap)
    }
    let districtSet = cityMap.get(cityName)
    if (!districtSet) {
      districtSet = new Set<string>()
      cityMap.set(cityName, districtSet)
    }
    if (districtName) districtSet.add(districtName)
  }

  for (const row of normalizedConfigured.value) {
    addEntry(row.province, row.city, row.district)
  }
  for (const provinceName of provinceNames()) {
    for (const cityName of cityNames(provinceName)) {
      const list = districtNames(provinceName, cityName)
      if (!list.length) {
        addEntry(provinceName, cityName)
      } else {
        for (const districtName of list) addEntry(provinceName, cityName, districtName)
      }
    }
  }
  for (const row of [current.value, ...recent.value, pending.value]) {
    if (row) addEntry(row.province, row.city, row.district)
  }

  return [...provinceMap.entries()].map(([name, cityMap]) => ({
    name,
    cities: [...cityMap.entries()].map(([cityName, districtSet]) => ({
      name: cityName,
      districts: [...districtSet],
    })),
  }))
})

function citiesForProvince(provinceName: string): string[] {
  return directory.value.find(item => item.name === provinceName)?.cities.map(item => item.name) ?? []
}

const currentLabel = computed(() => (current.value ? regionLabel(current.value) : ''))
const currentDisplay = computed(() => {
  if (!current.value) return ''
  return [...new Set([current.value.province, current.value.city, current.value.district].filter(Boolean))].join(' · ')
})

const common = computed<BrowseRegion[]>(() => {
  const candidates: BrowseRegion[] = [
    ...(current.value ? [current.value] : []),
    ...recent.value,
    ...normalizedConfigured.value,
    ...defaults,
  ]
  return [...new Map(candidates.map(region => [regionLabel(region), region])).values()].slice(0, 3)
})

const popular = computed<PopularCity[]>(() => {
  const saved = current.value
  const configured = normalizedConfigured.value
  const ranked = [
    ...(saved ? [saved, ...configured.filter(row => row.province === saved.province)] : []),
    ...featuredPopularCities,
    ...configured,
    ...popularCities,
  ]
  return [...new Map(ranked.map(({ province, city }) => [cityKey(province, city), { province, city }])).values()].slice(0, 3)
})

const provinces = computed(() => directory.value.map(item => item.name))
const cities = computed<string[]>(() => citiesForProvince(province.value))
const districts = computed(() => directory.value.find(item => item.name === province.value)
  ?.cities.find(item => item.name === city.value)?.districts ?? [])

const pickerValue = computed(() => {
  const value = pending.value || current.value
  return value ? [value.province, value.city, value.district] : []
})

const breadcrumbs = computed(() => {
  const activeDistrict = pending.value?.province === province.value && pending.value?.city === city.value
    ? pending.value.district
    : ''
  return [...new Set([province.value, city.value, activeDistrict].filter(Boolean))].join(' › ')
})

interface IndexedSearchEntry extends SearchMatch {
  labelLower: string
  joinedPath: string
  strippedPath: string
  levelRank: number
}

const searchIndex = computed<IndexedSearchEntry[]>(() => {
  const entries: IndexedSearchEntry[] = []
  const seen = new Set<string>()
  const push = (entry: SearchMatch, levelRank: number) => {
    if (seen.has(entry.id)) return
    seen.add(entry.id)
    const parts = [...new Set([entry.province, entry.city, entry.district].filter(Boolean))]
    entries.push({
      ...entry,
      labelLower: entry.label.toLowerCase(),
      joinedPath: parts.join('').toLowerCase(),
      strippedPath: parts.map(part => part.replace(/(省|市)$/, '')).join('').toLowerCase(),
      levelRank,
    })
  }

  for (const provinceItem of directory.value) {
    const isMunicipality = provinceItem.cities.length === 1 && provinceItem.cities[0].name === provinceItem.name
    if (isMunicipality) {
      push({
        id: `city:${provinceItem.name}:${provinceItem.name}`,
        label: provinceItem.name,
        context: '直辖市',
        level: 'city',
        province: provinceItem.name,
        city: provinceItem.name,
        district: '',
      }, 1)
    } else {
      push({
        id: `province:${provinceItem.name}`,
        label: provinceItem.name,
        context: '省份',
        level: 'province',
        province: provinceItem.name,
        city: '',
        district: '',
      }, 0)
      for (const cityItem of provinceItem.cities) {
        push({
          id: `city:${provinceItem.name}:${cityItem.name}`,
          label: cityItem.name,
          context: provinceItem.name,
          level: 'city',
          province: provinceItem.name,
          city: cityItem.name,
          district: '',
        }, 1)
      }
    }

    for (const cityItem of provinceItem.cities) {
      const districtContext = [...new Set([provinceItem.name, cityItem.name])].join(' · ')
      for (const districtName of cityItem.districts) {
        push({
          id: `district:${provinceItem.name}:${cityItem.name}:${districtName}`,
          label: districtName,
          context: districtContext,
          level: 'district',
          province: provinceItem.name,
          city: cityItem.name,
          district: districtName,
        }, 2)
      }
    }
  }

  return entries
})

const searchMatches = computed<SearchMatch[]>(() => {
  const raw = filter.value.trim().toLowerCase()
  if (!raw) return []
  const tokens = raw.split(/[\s·›>/\\,，、-]+/).filter(Boolean)
  if (!tokens.length) return []
  const compact = tokens.join('')
  const lastToken = tokens[tokens.length - 1]

  const matched: Array<{ item: IndexedSearchEntry; score: number }> = []
  for (const item of searchIndex.value) {
    const isMatch = tokens.length > 1
      ? tokens.every(token => item.joinedPath.includes(token) || item.strippedPath.includes(token))
      : item.joinedPath.includes(compact) || item.strippedPath.includes(compact)
    if (!isMatch) continue

    let score = 6
    if (item.labelLower === compact) score = 0
    else if (item.joinedPath === compact || item.strippedPath === compact) score = 1
    else if (item.labelLower.startsWith(compact)) score = 2
    else if (item.labelLower.includes(compact)) score = 3
    else if (tokens.length > 1 && item.labelLower.includes(lastToken)) score = 4
    else if (item.strippedPath.endsWith(compact)) score = 5
    matched.push({ item, score })
  }

  matched.sort((left, right) => left.score - right.score || left.item.levelRank - right.item.levelRank)
  return matched.slice(0, 20).map(({ item }) => ({
    id: item.id,
    label: item.label,
    context: item.context,
    level: item.level,
    province: item.province,
    city: item.city,
    district: item.district,
  }))
})

function clearFinishTimer() {
  if (finishTimer !== null) {
    clearTimeout(finishTimer)
    finishTimer = null
  }
}

function syncInitialPosition() {
  const guide = current.value ?? common.value[0] ?? null
  if (guide) {
    province.value = guide.province
    city.value = guide.city
    return
  }
  const firstProvince = directory.value[0]
  province.value = firstProvince?.name ?? ''
  city.value = firstProvince?.cities[0]?.name ?? ''
}

function finish() {
  const home = () => uni.reLaunch({ url: '/pages/index/index' })
  if (getCurrentPages().length > 1) uni.navigateBack({ fail: home })
  else home()
}

function back() {
  clearFinishTimer()
  saving.value = false
  finish()
}

function chooseProvince(name: string) {
  if (!name) return
  error.value = ''
  dirty.value = true
  if (province.value === name) {
    if (!city.value) {
      city.value = citiesForProvince(name)[0] ?? ''
    }
    return
  }
  province.value = name
  pending.value = null
  city.value = citiesForProvince(name)[0] ?? ''
}

function chooseCity(name: string) {
  if (!name) return
  error.value = ''
  dirty.value = true
  if (city.value === name) return
  city.value = name
  pending.value = null
}

function chooseDistrict(name: string) {
  if (!province.value || !city.value || !name) return
  const region = regionValue([province.value, city.value, name])
  if (!region) {
    error.value = '请选择省、市和具体区县。'
    return
  }
  error.value = ''
  dirty.value = true
  pending.value = region
}

function chooseCommon(entry: BrowseRegion) {
  const region = regionValue([entry.province, entry.city, entry.district])
  if (!region) {
    error.value = '请选择省、市和具体区县。'
    return
  }
  error.value = ''
  filter.value = ''
  dirty.value = true
  province.value = region.province
  city.value = region.city
  pending.value = region
  uni.hideKeyboard()
}

function choosePopular(provinceName: string, cityName: string) {
  if (!provinceName || !cityName) return
  error.value = ''
  filter.value = ''
  dirty.value = true
  province.value = provinceName
  city.value = cityName
  pending.value = null
  uni.hideKeyboard()
}

function chooseSearch(entry: SearchMatch) {
  error.value = ''
  filter.value = ''
  dirty.value = true
  uni.hideKeyboard()
  if (entry.level === 'province') {
    province.value = entry.province
    pending.value = null
    city.value = citiesForProvince(entry.province)[0] ?? ''
    return
  }
  if (entry.level === 'city') {
    province.value = entry.province
    city.value = entry.city
    pending.value = null
    return
  }
  const region = regionValue([entry.province, entry.city, entry.district])
  if (!region) return
  province.value = region.province
  city.value = region.city
  pending.value = region
}

function pickNative(event: Event) {
  const values = (event as CustomEvent<{ value?: string[] }>).detail?.value
  const region = regionValue(values)
  if (!region) {
    error.value = '请选择省、市和具体区县。'
    return
  }
  error.value = ''
  filter.value = ''
  dirty.value = true
  province.value = region.province
  city.value = region.city
  pending.value = region
  uni.hideKeyboard()
}

function confirmRegion() {
  if (!pending.value || saving.value) return
  const target = pending.value
  error.value = ''
  saving.value = true
  try {
    saveBrowseRegion(target)
    current.value = target
    recent.value = recentBrowseRegions()
    dirty.value = false
    page?.getOpenerEventChannel?.()?.emit('browseRegionSaved')
    uni.showToast({ title: '地区已更新', icon: 'success', duration: 900 })
    clearFinishTimer()
    finishTimer = setTimeout(() => {
      finishTimer = null
      saving.value = false
      finish()
    }, 450)
  } catch {
    saving.value = false
    error.value = '地区保存失败，请重试。'
  }
}

function openLocalFarms() {
  if (!current.value) return
  uni.navigateTo({ url: '/pages/nearby/index?browseRegion=1' })
}

onShow(() => {
  current.value = readBrowseRegion()
  recent.value = recentBrowseRegions()
  if (!dirty.value && !pending.value) {
    syncInitialPosition()
  }
  const request = ++directoryRequest
  void fetchRegionDirectory()
    .then(rows => {
      if (request !== directoryRequest) return
      configuredRegions.value = rows
      if (!dirty.value && !pending.value && !current.value && !recent.value.length) {
        syncInitialPosition()
      }
    })
    .catch(() => {})
})

onUnload(() => {
  directoryRequest += 1
  clearFinishTimer()
})
</script>

<style scoped src="./region.css"></style>
