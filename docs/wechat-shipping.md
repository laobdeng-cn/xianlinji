# 微信小程序发货同步

现有结算把多个店铺子订单对应到一笔微信支付。商家记录发货后，系统等这笔付款下的所有子订单发货，再创建一条同步任务。快递使用微信提供的快递公司选项，一笔付款可上报最多 15 个包裹。预约本地配送单独结算，按同城配送上报。

后台任务先查微信侧的订单与运单，确认一致后记为已同步。提交发货时若响应超时，后续任务继续查单。平台可在「微信发货同步」查看结果、筛选异常并重新排队核查。正式环境中，微信的确认收货与结算结果仍通过微信侧核验。

## 开启和调度

1. 在目标数据库执行 `python -m alembic upgrade head`。发货同步表从 `20261119_0012` 起提供。
2. 微信小程序的订单发货管理权限和 AppID、AppSecret 就绪后，为 API 和后台任务配置 `WECHAT_SHIPPING_ENABLED=true`。默认值为 `false`，与 `WECHAT_PAY_ENABLED` 分开控制。
3. 从 `backend` 按分钟调度下列命令。它每次处理一批到期任务，多进程通过数据库锁抢占任务。

```bash
python -m app.scripts.report_wechat_shipping --limit 30
```

使用真实联调 Compose 部署时，在 `infra/.env.wechat-shop-real` 中配置开关。部署后可从同一环境执行 `bash backend/scripts/wechat_shop_real.sh shipping-pass --limit 30`，并把该命令加入按分钟运行的后台调度。

可用 `--order-id` 限定一笔已入队的订单。启用前已发货的历史订单需要在微信后台核对。发生本地与微信运单不一致时，先核对真实运单，再返回平台重新核查。接口使用的令牌和 AppSecret 保存在后端。

[发货信息录入](https://developers.weixin.qq.com/miniprogram/dev/server/API/order_shipping/api_uploadshippinginfo.html) · [查询订单发货状态](https://developers.weixin.qq.com/miniprogram/dev/server/API/order_shipping/api_getorder.html)
