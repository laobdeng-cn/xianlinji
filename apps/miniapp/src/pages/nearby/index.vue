<template>
  <view class="page-root">
    <view class="heading"><text class="page-title">本地农场</text><text class="muted">发现通过平台认证的身边好店</text></view>
    <view class="location-banner"><text class="location-icon">📍</text><view><text class="location-title">按地区查找好农场</text><text class="location-note">当前依据商家经营地区展示，不推测实时距离</text></view></view>
    <view class="filter surface">
      <input v-model="city" placeholder="城市，如重庆市" class="filter-input" confirm-type="search" @confirm="load"/>
      <input v-model="district" placeholder="区县，如渝北区" class="filter-input" confirm-type="search" @confirm="load"/>
      <view class="filter-button" @tap="load">筛选</view>
    </view>
    <view class="section-header"><text class="section-name">入驻好店</text><text class="section-more">共 {{total}} 家</text></view>
    <view v-if="loading"><view class="skeleton"/><view class="skeleton"/></view>
    <view v-else-if="error" class="empty-panel"><text class="empty-icon">🌿</text><text class="empty-title">农场列表加载失败</text><text class="empty-note">{{error}}</text><view class="retry" @tap="load">点击重试</view></view>
    <view v-else-if="stores.length">
      <view v-for="store in stores" :key="store.id" class="store-card surface" @tap="openStore(store.id)">
        <view class="store-photo">🌾</view>
        <view class="store-info">
          <text class="store-name">{{store.name}} <text class="cert">✓ 认证</text></text>
          <text class="store-desc">{{store.description || '本地农场，精选鲜货'}}</text>
          <text class="store-place">📍 {{[store.city,store.district].filter(Boolean).join(' · ')||'地区待完善'}}</text>
          <text class="visit">进入农场　›</text>
        </view>
      </view>
      <view v-if="stores.length < total" class="load-more" @tap="nextPage">加载更多农场</view>
    </view>
    <view v-else class="empty-panel"><text class="empty-icon">🌱</text><text class="empty-title">该地区暂无入驻农场</text><text class="empty-note">可清空筛选条件查看全部已认证商家</text><view class="retry" @tap="reset">查看全部</view></view>
    <BottomNav current="nearby"/>
  </view>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { onLoad,onPullDownRefresh } from '@dcloudio/uni-app'
import BottomNav from '@/components/BottomNav.vue'
import { fetchStores,type Store } from '@/services/api'
const stores=ref<Store[]>([])
const city=ref('')
const district=ref('')
const loading=ref(true)
const error=ref('')
const total=ref(0)
let lastRequest=0
async function load() {
  const req=++lastRequest;loading.value=true;error.value=''
  try {
    const result=await fetchStores({city:city.value.trim()||undefined,district:district.value.trim()||undefined,limit:20})
    if(req!==lastRequest)return
    stores.value=result.items;total.value=result.total
  }catch(e){ if(req===lastRequest)error.value=e instanceof Error?e.message:'网络异常' }
  finally{if(req===lastRequest)loading.value=false}
}
async function nextPage() {
  if(loading.value || stores.value.length >= total.value) return
  loading.value=true
  try {
    const result=await fetchStores({city:city.value.trim()||undefined,district:district.value.trim()||undefined,limit:20,offset:stores.value.length})
    stores.value.push(...result.items);total.value=result.total
  }catch{uni.showToast({title:'请稍后重试',icon:'none'})}
  finally{loading.value=false}
}
function reset(){city.value='';district.value='';load()}
function openStore(id:string){uni.navigateTo({url:'/pages/store/detail?id='+encodeURIComponent(id)})}
onLoad(load)
onPullDownRefresh(async()=>{await load();uni.stopPullDownRefresh()})
</script>
<style scoped>
.heading{display:flex;flex-direction:column;gap:8rpx;margin:13rpx 0 23rpx}
.location-banner{display:flex;align-items:center;gap:16rpx;background:linear-gradient(105deg,#dff3e0,#f0f8e9);border-radius:25rpx;padding:27rpx}
.location-icon{font-size:49rpx}.location-title{display:block;color:#246637;font-size:26rpx;font-weight:800}.location-note{display:block;font-size:21rpx;color:#729677;margin-top:6rpx}
.filter{display:flex;align-items:center;gap:10rpx;margin-top:20rpx;padding:12rpx}
.filter-input{flex:1;min-width:0;background:#f7faf5;border-radius:17rpx;font-size:23rpx;color:#21422a;padding:18rpx}
.filter-button{background:#117f3c;padding:19rpx 20rpx;color:#fff;border-radius:19rpx;font-size:23rpx}
.store-card{display:flex;gap:19rpx;margin-bottom:19rpx;padding:19rpx}
.store-photo{width:165rpx;height:175rpx;border-radius:21rpx;background:linear-gradient(135deg,#d7f1cc,#f7f2d9);display:flex;align-items:center;justify-content:center;font-size:84rpx}
.store-info{flex:1;min-width:0;padding-top:5rpx}
.store-name{display:block;font-size:29rpx;font-weight:800;color:#23482c}
.cert{font-size:18rpx;color:#11904a}
.store-desc{display:block;font-size:22rpx;color:#89968a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:9rpx 0}
.store-place{display:block;font-size:22rpx;color:#62856c}
.visit{display:block;color:#138c46;font-size:22rpx;margin-top:15rpx;font-weight:700}
.retry,.load-more{display:block;color:#178342;text-align:center;padding:24rpx;font-size:24rpx}
.load-more{background:#fff;border-radius:18rpx}
</style>
