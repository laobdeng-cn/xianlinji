# 视频号直播入口与微信小店商品绑定

## 商家配置

1. 在商家中心进入「直播带货」，新建或编辑场次，选好店铺和站内商品。
2. 在「视频号入口」填写视频号助手中以 `sph` 开头的视频号 ID。通常只需填视频号 ID。要指定某一场直播时，将微信 `getChannelsLiveInfo` 返回的 Feed ID 和 Nonce ID 一起填写。
3. 在「微信小店连接」点击「验证连接」。连接成功后，点挂载商品旁的「绑定微信小店」，从小店上架商品中选品。也可以用商品 ID 直接查找。选具体规格或整个商品，点击「保存并核验」。
4. 保存场次。绑定挂在站内商品上，更新后会用于所有挂载该商品的场次。排期场次可发布预告，在视频号实际开播后再点击「开始场次」。

旧绑定会保留。打开「编辑小店绑定 → 重新核验原绑定」即可验证。消费者只看到已连接且核验通过的商品卡。发现小店商品下架、规格失效或授权异常时，消费者仍可查看鲜邻集站内商品。

平台运营可在「直播场次报表 → 详情」查看视频号、连接验证时间、商品和规格映射、异常原因及最近核验时间。报表展示鲜邻集站内成交数据。

## 自研试点店铺接入

1. 在自营微信小店后台「服务市场 → 经营工具 → 自研」获取小店 AppID 和 AppSecret。
2. 在 API 服务的环境变量配置 `WECHAT_SHOP_CREDENTIALS`，按鲜邻集店铺 UUID 指定小店 AppID 和 AppSecret。同一小店只能分配给一家鲜邻集店铺，配置格式见 [后台环境变量样例](../backend/.env.example)。AppSecret 仅交给维护该 API 服务的人员。
3. 若微信小店启用了 IP 白名单，配置 API 服务的出口 IP。重启服务后，通过商家账号验证连接。后台会使用小店凭证读取店铺资料和商品列表，检查商品读取权限。
4. 凭证轮换、停用后恢复或重新授权时，先验证连接，再逐一核验需要继续展示的原绑定。商品上下架变化在下一次保存或手动复核时读取。

本阶段采用微信官方的商家自研模式。第三方商家服务市场授权使用独立的服务商接入流程。[微信小店开发者使用指南](https://developers.weixin.qq.com/doc/store/shop/dev_before/guide.html) · [获取商品](https://developers.weixin.qq.com/doc/store/shop/API/channels-shop-product/shop/api_getproduct.html) · [获取商品列表](https://developers.weixin.qq.com/doc/store/shop/API/channels-shop-product/shop/api_getproductlist.html)

## 微信真机验收

- 使用具备相应视频号跳转和微信小店组件权限的小程序体验版。预告入口读取视频号在微信侧发布的预告，开始场次后验证直播入口，结束后验证视频号主页入口。
- 验证商品卡打开对应的小店商品。同一款小店商品的多个规格映射会展示一张商品卡，消费者在小店内选择规格。小店订单在微信小店处理。
- 解除绑定或下架站内商品后，重新打开场次并确认商品卡随之更新。Web 预览会提示使用微信小程序，站内商品入口可继续打开。

[微信小程序 API 定义](https://github.com/wechat-miniprogram/api-typings/blob/master/types/wx/lib.wx.api.d.ts) · [腾讯云微信小店商品组件说明](https://docs.cloudbase.net/lowcode/components/wedaUI/src/docs/compsdocs/wxOpen/WdStoreProduct)
