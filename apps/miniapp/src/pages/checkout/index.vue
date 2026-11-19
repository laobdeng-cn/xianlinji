<template>
  <view class="page-root checkout-page">
    <text class="page-title">确认订单</text>
    <view class="banner">创建待支付订单会预占库存 15 分钟。<text v-if="paymentEnabled === false">当前环境暂未开启微信支付。</text></view>
    <view class="section-header"><text class="section-name">收货地址</text><text class="section-more" @tap="addressesPage">管理地址 ›</text></view>
    <view v-if="recipient" class="address surface" @tap="addressesPage">
      <text class="recipient">{{recipient.recipient_name}}　{{recipient.recipient_phone}}</text>
      <text class="place">{{recipient.province}} {{recipient.city}} {{recipient.district}} {{recipient.detail}}</text>
      <text class="choose">更换地址　›</text>
    </view>
    <view v-else class="empty-panel" @tap="addressesPage"><text class="empty-title">＋ 添加收货地址</text><text class="empty-note">下单前必须填写配送地址</text></view>

    <view class="section-header"><text class="section-name">商品清单</text><text class="section-more">可按商品勾选</text></view>
    <view v-if="items.length" class="surface order-items">
      <view v-for="item in items" :key="item.productId" class="item" @tap="toggle(item.productId)">
        <text class="checkbox">{{selected?.includes(item.productId)?'☑':'□'}}</text>
        <view class="item-info"><text class="item-name">{{item.name}}</text><text class="item-sub">{{item.unit}} · 库存 {{item.stock}}</text></view>
        <view class="item-amount"><text>¥{{yuan(item.price)}}</text><text>× {{item.quantity}}</text></view>
      </view>
    </view>
    <view v-else class="empty-panel"><text class="empty-title">购物车没有可结算商品</text></view>
    <view class="section-header"><text class="section-name">订单备注</text></view>
    <input v-model="note" maxlength="200" class="note surface" placeholder="选填：配送或商品备注" :disabled="busy" />
    <view class="summary surface">
      <view><text>商品总额（本地预估）</text><text class="total">¥{{total}}</text></view>
      <text class="disclaimer">实际金额与库存由服务器下单时重新校验；当前不含运费计算。</text>
    </view>
    <view class="bottom-confirm"><view><text class="muted">预计合计</text><text class="total">¥{{total}}</text></view><view class="primary-button submit" @tap="submit">{{busy?'创建中...':loading?'加载中...':'创建待支付订单'}}</view></view>
  </view>
</template>
<script setup lang="ts">
import {ref,computed} from 'vue'
import {onShow} from '@dcloudio/uni-app'
import {refreshCart,removeFromCart,type CartItem} from '@/services/cart'
import {yuan} from '@/services/api'
import {fetchAddresses,isLoggedIn,createOrder,newRequestId,paymentCapabilities,type Address} from '@/services/consumer'
const addresses=ref<Address[]>([])
const items=ref<CartItem[]>([])
const selected=ref<string[] | null>(null)
const note=ref('')
const busy=ref(false)
const loading=ref(false)
const ready=ref(false)
const paymentEnabled=ref<boolean | null>(null)
let lastSubmission: { fingerprint: string; id: string } | undefined
const recipient=computed(()=>addresses.value.find(x=>x.is_default)||addresses.value[0])
const chosen=computed(()=>items.value.filter(x=>x.available && selected.value?.includes(x.productId)))
const total=computed(()=> (chosen.value.reduce((sum,x)=>sum+Math.round(Number(x.price)*100)*x.quantity,0)/100).toFixed(2))
function addressesPage(){if (!busy.value) uni.navigateTo({url:'/pages/address/index'})}
function toggle(id:string){
  if (busy.value || loading.value || !selected.value) return
  selected.value=selected.value.includes(id)?selected.value.filter(x=>x!==id):[...selected.value,id]
}
onShow(async()=>{
  if (busy.value || loading.value) return
  if(!isLoggedIn()){uni.navigateTo({url:'/pages/auth/login'});return}
  ready.value=false
  loading.value=true
  void paymentCapabilities().then(result => { paymentEnabled.value = result.wechat_pay_enabled }).catch(() => { paymentEnabled.value = null })
  try {
    const [cart, list]=await Promise.all([refreshCart(),fetchAddresses()])
    items.value=cart.filter(x=>x.available);addresses.value=list
    const previous = selected.value
    selected.value=items.value.filter(x=>previous===null||previous.includes(x.productId)).map(x=>x.productId)
    ready.value=true
  }catch(e){uni.showToast({title:e instanceof Error?e.message:'加载订单资料失败',icon:'none'})}
  finally{loading.value=false}
})
async function submit(){
  if(busy.value || loading.value)return
  if(!ready.value)return uni.showToast({title:'订单资料尚未加载，请返回后重试',icon:'none'})
  if(!recipient.value)return uni.showToast({title:'请先添加收货地址',icon:'none'})
  if(!chosen.value.length)return uni.showToast({title:'至少选择一件商品',icon:'none'})
  const draft = {
    address_id: recipient.value.id,
    buyer_note: note.value.trim(),
    items: chosen.value.map(x => ({product_id:x.productId, quantity:x.quantity}))
      .sort((left, right) => left.product_id.localeCompare(right.product_id)),
  }
  const fingerprint = JSON.stringify(draft)
  if (lastSubmission?.fingerprint !== fingerprint) lastSubmission = { fingerprint, id: newRequestId() }
  busy.value=true
  try{
    const result=await createOrder({ ...draft, client_request_id: lastSubmission.id })
    // Only remove the purchased lines, preserve other local-cart products.
    for(const item of draft.items)removeFromCart(item.product_id)
    uni.redirectTo({url:'/pages/orders/index?created='+encodeURIComponent(result.id)})
  }catch(e){uni.showToast({title:e instanceof Error?e.message:'创建失败',icon:'none',duration:3500})}
  finally{busy.value=false}
}
</script>
<style scoped>
.checkout-page{padding-bottom:250rpx}.banner{background:#fff6e8;color:#a96b27;font-size:22rpx;padding:19rpx;border-radius:19rpx;line-height:1.6;margin-top:20rpx}
.address{padding:27rpx}.recipient{display:block;color:#21472b;font-size:28rpx;font-weight:800}.place{display:block;color:#6c816d;font-size:24rpx;line-height:1.6;margin-top:12rpx}.choose{display:block;color:#128341;font-size:22rpx;margin-top:13rpx}
.order-items{padding:7rpx 22rpx}.item{display:flex;align-items:center;gap:16rpx;padding:24rpx 0;border-bottom:1rpx solid #eef1eb}.item:last-child{border:0}.checkbox{color:#15894a;font-size:32rpx}.item-info{flex:1;min-width:0}.item-name{display:block;font-size:27rpx;font-weight:700;color:#29442f}.item-sub{display:block;font-size:21rpx;color:#9cad9b;margin-top:8rpx}.item-amount{text-align:right;color:#ef602b;font-size:25rpx}.item-amount text{display:block}
.note{height:85rpx;padding:0 24rpx;font-size:25rpx}.summary{margin-top:30rpx;padding:25rpx}.summary>view{display:flex;justify-content:space-between;font-size:25rpx;color:#44614a}.total{color:#f15b23;font-weight:900;font-size:34rpx}.disclaimer{display:block;font-size:21rpx;color:#90a091;margin-top:20rpx;line-height:1.6}
.bottom-confirm{position:fixed;bottom:0;left:0;right:0;background:#fff;padding:21rpx 25rpx calc(20rpx + env(safe-area-inset-bottom));display:flex;align-items:center;justify-content:space-between;gap:20rpx;z-index:30;border-top:1rpx solid #e8eee7}.bottom-confirm>view:first-child{display:flex;flex-direction:column}.submit{flex:1;font-size:24rpx;padding:0 14rpx}
</style>
