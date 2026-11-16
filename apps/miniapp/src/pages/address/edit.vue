<template>
  <view class="page-root">
    <text class="page-title">{{id?'修改':'新增'}}收货地址</text>
    <view class="form surface">
      <view class="field"><text>收货人</text><input v-model="form.recipient_name" placeholder="请输入姓名" maxlength="80"/></view>
      <view class="field"><text>联系电话</text><input v-model="form.recipient_phone" placeholder="手机号" type="text" maxlength="32"/></view>
      <view class="field"><text>省份</text><input v-model="form.province" placeholder="如：重庆市" maxlength="80"/></view>
      <view class="field"><text>城市</text><input v-model="form.city" placeholder="如：重庆市" maxlength="80"/></view>
      <view class="field"><text>区县</text><input v-model="form.district" placeholder="如：渝北区" maxlength="80"/></view>
      <view class="field"><text>详细地址</text><input v-model="form.detail" placeholder="街道、门牌号、楼栋等" maxlength="255"/></view>
      <view class="field"><text>设为默认地址</text><switch color="#168842" :checked="form.is_default" @change="setDefault"/></view>
    </view>
    <view class="primary-button save" @tap="save">{{busy?'保存中...':'保存地址'}}</view>
  </view>
</template>
<script setup lang="ts">
import {reactive,ref} from 'vue'
import {onLoad} from '@dcloudio/uni-app'
import {fetchAddresses,addAddress,updateAddress,type AddressForm} from '@/services/consumer'
const id=ref(''),busy=ref(false)
const form=reactive<AddressForm>({
  recipient_name:'',recipient_phone:'',province:'',city:'',district:'',detail:'',is_default:false
})
function setDefault(e:any){form.is_default=!!e.detail.value}
onLoad(async params=>{
  if(typeof params?.id!=='string')return
  id.value=params.id
  try{const addresses=await fetchAddresses();const a=addresses.find(x=>x.id===id.value);if(a){form.recipient_name=a.recipient_name;form.recipient_phone=a.recipient_phone;form.province=a.province;form.city=a.city;form.district=a.district;form.detail=a.detail;form.is_default=a.is_default}}
  catch(e){uni.showToast({title:e instanceof Error?e.message:'加载失败',icon:'none'})}
})
async function save(){
  if(busy.value)return
  if(Object.entries(form).some(([key,value])=>key!=='is_default'&&!String(value).trim()))return uni.showToast({title:'请填写完整地址信息',icon:'none'})
  busy.value=true
  try{if(id.value)await updateAddress(id.value,{...form});else await addAddress({...form})
    uni.showToast({title:'地址已保存',icon:'success'})
    uni.navigateBack()
  }catch(e){uni.showToast({title:e instanceof Error?e.message:'保存失败',icon:'none',duration:3000})}
  finally{busy.value=false}
}
</script>
<style scoped>
.page-title{display:block;margin:15rpx 0 25rpx}
.form{padding:0 24rpx}
.field{display:flex;align-items:center;justify-content:space-between;border-bottom:1rpx solid #eef1eb;min-height:92rpx;gap:22rpx}
.field:last-child{border:0}
.field>text{color:#334d38;font-size:24rpx;width:153rpx;flex:none}
.field input{flex:1;font-size:25rpx;text-align:right;color:#264830}
.save{margin-top:34rpx}
</style>
