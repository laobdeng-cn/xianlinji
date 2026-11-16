<template>
  <view class="page-root">
    <view class="section-header"><text class="section-name">收货地址</text><text class="section-more">最多 10 个</text></view>
    <view v-if="loading" class="skeleton"/>
    <view v-else-if="error" class="empty-panel"><text class="empty-title">{{error}}</text><view class="link" @tap="load">重试</view></view>
    <view v-else-if="!addresses.length" class="empty-panel"><text class="empty-icon">📍</text><text class="empty-title">尚未添加收货地址</text><text class="empty-note">下单前请先填写收件人、电话和详细地址</text></view>
    <view v-else>
      <view v-for="a in addresses" :key="a.id" class="address-card surface">
        <view class="recipient"><text>{{a.recipient_name}}</text><text class="phone">{{a.recipient_phone}}</text><text v-if="a.is_default" class="default">默认</text></view>
        <text class="location">{{a.province}} {{a.city}} {{a.district}} {{a.detail}}</text>
        <view class="actions"><text @tap="edit(a.id)">编辑</text><text @tap="remove(a.id)">删除</text></view>
      </view>
    </view>
    <view class="primary-button add" @tap="edit('')">＋ 新增收货地址</view>
  </view>
</template>
<script setup lang="ts">
import {ref} from 'vue'
import {onShow} from '@dcloudio/uni-app'
import {fetchAddresses,deleteAddress,isLoggedIn,type Address} from '@/services/consumer'
const addresses=ref<Address[]>([])
const loading=ref(true),error=ref('')
async function load(){
  if(!isLoggedIn()){uni.navigateTo({url:'/pages/auth/login'});loading.value=false;return}
  loading.value=true;error.value=''
  try{addresses.value=await fetchAddresses()}
  catch(e){error.value=e instanceof Error?e.message:'加载失败'}
  finally{loading.value=false}
}
function edit(id:string){uni.navigateTo({url:'/pages/address/edit'+(id?'?id='+encodeURIComponent(id):'')})}
function remove(id:string){uni.showModal({title:'删除地址',content:'确认删除这个收货地址？',success:async r=>{if(!r.confirm)return;try{await deleteAddress(id);await load()}catch(e){uni.showToast({title:e instanceof Error?e.message:'删除失败',icon:'none'})}}})}
onShow(load)
</script>
<style scoped>
.address-card{padding:26rpx;margin-bottom:19rpx}
.recipient{display:flex;align-items:center;gap:15rpx;font-size:29rpx;font-weight:800;color:#263e2a}
.phone{font-size:24rpx;color:#6f8373;font-weight:500}.default{font-size:20rpx;background:#e8f5e7;color:#168441;border-radius:10rpx;padding:5rpx 12rpx}
.location{display:block;font-size:23rpx;color:#647968;margin:18rpx 0;line-height:1.6}
.actions{border-top:1rpx solid #edf1eb;padding-top:17rpx;display:flex;justify-content:flex-end;gap:40rpx;color:#237849;font-size:23rpx}
.add{margin-top:30rpx}.link{color:#0b803e;margin-top:20rpx}
</style>
