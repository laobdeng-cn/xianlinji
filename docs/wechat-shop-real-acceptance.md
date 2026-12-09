# 微信小店真实首店联调与首播验收

## 准备联调环境

这套部署运行正式 API、同步、告警和订单超时进程，使用独立数据库与 Redis。本机后台入口为 [平台运营中心](http://127.0.0.1:18081/platform-review)。首次启动从空库迁移，平台账号和真实店铺资料由授权运营人员提供。如已有真实联调服务器，可直接在该服务的运行环境执行自检。

```bash
bash backend/scripts/wechat_shop_real.sh init
bash backend/scripts/wechat_shop_real.sh up
bash backend/scripts/wechat_shop_real.sh status
bash backend/scripts/wechat_shop_real.sh check
```

在受控主机的 `infra/.env.wechat-shop-real` 设置小程序凭据、选定店铺的小店凭据和授权预览账号。把微信支付文件放入 `backend/.private/wechat-shop-real-keys/`，交给容器的只读挂载。主机文件权限须允许容器运行 UID 10001 读取相应密钥。通过自检确认 RSA 密钥加载成功。按现有发布流程部署独立 HTTPS 反向代理，将允许的联调流量转发至宿主机 `127.0.0.1:18081`，在小程序后台配置对应请求域名。支付与退款回调使用直接可访问的 HTTPS 路径。[微信支付成功回调](https://pay.wechatpay.cn/doc/v3/merchant/4012791902) · [微信支付退款接入](https://pay.wechatpay.cn/doc/v3/merchant/4012791903)

授权平台管理员可用 `bash backend/scripts/wechat_shop_real.sh setup-platform-admin` 交互设置账号。真实店铺资料经审核后，可用 `bash backend/scripts/wechat_shop_real.sh setup-merchant --store-slug <店铺标识>` 配置已有商家的登录。已有授权联调数据库时，使用其现有账号和店铺。

在运营确认联调域名和 AppID 后，在开发机生成体验版候选包。命令输出导入微信开发者工具的绝对目录。

```bash
bash backend/scripts/wechat_shop_real.sh build-miniapp https://<联调域名> <小程序AppID>
```

## 真实联调自检

在商家端核验小店授权和挂载商品 SKU，再从平台端「首店灰度与值守」选择店铺、场次和记账日，启动受控预览。验收人员登录小程序后复制账号编号，由部署人员加入 `WECHAT_SHOP_PILOT_TEST_CONSUMER_IDS`。更新环境文件后重启联调服务。

```bash
bash backend/scripts/wechat_shop_real.sh check \
  --origin https://<联调域名> --store <店铺UUID> --scene <场次UUID> --day <YYYY-MM-DD> --probe-wechat
```

脚本输出发布检查状态及逐项原因，退出码 `0` 代表通过、`1` 代表有阻塞、`2` 代表待人工检查。它对照数据库迁移、服务心跳、当前预览与验收记录，使用只读微信小店接口核对资料及当前商品规格。通知路径探测使用 GET 确认入口接受 POST，签名和实际送达由真实单据验证。已有联调环境可在已加载该环境变量的后端目录执行 `python -m app.scripts.check_wechat_shop_real`。

## 首播验收与留档

| 验收项 | 手动操作与证据 |
| --- | --- |
| 视频号直播入口 | 从体验版打开预告、直播中及收播状态，记录体验版构建、场次 ID 和实际跳转。 |
| 微信小店商品卡 | 在体验版核对至少一个已绑定商品的 SKU、可选规格和实际价格，记录结果。 |
| 小店成交、部分退款与结算 | 在授权场次验证一笔真实实付及同一笔订单的部分退款，记录订单号、退款号、SKU、金额及退款进入的记账日。账期开放后核对账单、归因报表和导出。 |
| 鲜邻集站内支付与退款 | 从小程序完成一笔站内实付与退款，在平台核对已验签的支付、退款回调与订单金额、状态及账单。 |

将四项证据记录到该场「上线检查」。补充已产生的单据样例可让脚本核对本场归因、小店退款和资金流水，以及站内回调。单号留在受控联调记录内。

```bash
bash backend/scripts/wechat_shop_real.sh check \
  --origin https://<联调域名> --store <店铺UUID> --scene <场次UUID> --day <退款记账日> \
  --shop-order <小店订单号> --shop-refund <小店退款号> \
  --native-order <站内订单UUID> --native-refund <站内商户退款单号> --probe-wechat
```

系统与人工检查通过后，平台可公开当前场次。开播时记录值守负责人和发布窗口，并关注成交、同步及未恢复告警。出现异常时暂停入口，按 [首店灰度与值守手册](wechat-shop-first-pilot.md#开播暂停与收播) 跟踪续跑与结算。收播后核对本场归因、退款和可用账期，交接未结事项。
