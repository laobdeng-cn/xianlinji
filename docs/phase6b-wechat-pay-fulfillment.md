# Phase 6B — 微信支付 API v3 + 商家订单履约（联调基础版）

> **重要：本版本包含真实支付协议代码，但尚未持有商户凭据/无法实测资金链路，不能视为已生产验收。** 默认 `WECHAT_PAY_ENABLED=false`，本地消费者测试账号 `dev:` 无法发起真实付款。没有假支付成功入口。

## 已实现

- 服务端直连普通商户微信支付 API v3：RSA 请求签名、微信支付公钥 ID 固定验签、响应签名校验、AES-256-GCM 通知解密
- `POST /api/v1/consumer/orders/{id}/wechat-prepay`：在微信已登录消费者的未支付订单上发起小程序预支付；向微信传后端已核算人民币分金额、真实 `openid`、`time_expire`、公网 HTTPS `notify_url`
- `POST /api/v1/payments/wechat/notify`：首先验证微信签名及 AES-GCM，再验证 `trade_state`、商户号、AppID、订单号、数据库金额和消费者 `openid`；按订单锁写入 `paid` 与店铺子订单 `awaiting_fulfillment`，重复回调幂等
- 不能匹配订单的已验证支付，或本地订单已取消/过期后收到真实成功通知：仅进入 `payment_notifications` 异常审计 + `payment_exception`，**绝不自动发货**，须人工退款/对账
- 所有已发起支付的订单不会被旧版取消/超时任务自动释放库存，直到微信**已签名查单结果**确认 `CLOSED`，或服务端验证 `SUCCESS`
- `python -m app.scripts.reconcile_wechat --apply`：对超时已发起支付订单进行签名查单，未支付则关单再查单，已关闭才释放库存；不确定则继续占用并记录待对账
- 商家 /orders 页面：仅展示当前商家的子订单、已支付后才提供收货信息；只有 `awaiting_fulfillment` 且父订单 `paid` 才可录入承运人及物流单号，同一运单幂等
- 消费者订单页：只有支付配置完整才显示微信支付按钮；`uni.requestPayment` 完成后仍依赖后端状态，不把前端返回值当作支付成功；可确认已发货订单收货
- Alembic `20261116_0006`：支付发起/完成信息、支付通知审计、承运人和发货/收货时间

## 关键安全规则

1. **无支付凭据时一律禁止生成 prepay**；开发者测试账号即使配置真实商户也不可付款。
2. 订单创建时的 15 分钟预占库存依旧有效；一旦触发真实预支付，**取消接口返回 409**，由后端对账关单后释放，不允许仅靠前端取消微信弹窗就回补。
3. 关闭微信订单须先查单，关单后再通过受签名保护的查单确认 `CLOSED`。不可对网络异常/不确定状态释放库存。
4. 在真实微信支付通知通过验签、解密、金额、openid、商户号核对前，不允许产生 `paid` 状态和商家发货权限。
5. 不能在生产系统中手工设置 `paid`、直接修改订单表或调用测试里的模拟验签函数。
6. 微信支付退款、对账单下载/逐笔财务对账、交易类小程序官方发货管理回传尚未完成；**不得正式对公众开放收款**。正式运营要增加对账告警与退款一致性测试。

## Mac 更新步骤

```bash
cd ~/Documents/GitHub/xianlinji
git status --short
git pull --ff-only origin main

cd backend
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m alembic current
python -m unittest discover -s tests -p 'test_phase6b_payment_crypto.py' -v
```

Alembic 当前版本应为 `20261116_0006 (head)`。迁移只新增字段/表，不清理现有商品或订单。

启动三个服务（分别在不同终端执行）：

```bash
# Terminal A, infra
cd ~/Documents/GitHub/xianlinji/infra
docker compose up -d
docker compose ps

# Terminal B, backend
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal C, merchant
cd ~/Documents/GitHub/xianlinji/apps/merchant-admin
npm install
npm run type-check
npm run dev -- --port 5174

# Terminal D, miniapp
cd ~/Documents/GitHub/xianlinji/apps/miniapp
npm install
npm run type-check
npm run dev:mp-weixin
```

商家浏览器打开 `http://127.0.0.1:5174/orders`，微信开发者工具导入 `apps/miniapp/dist/dev/mp-weixin`。本机无需设置支付密钥即可检查状态/拒绝发货。

### 无真实微信商户凭据的本地验收（安全，不触发资金）

```bash
curl -sS http://127.0.0.1:8000/api/v1/payments/capabilities
```

预期 `{"wechat_pay_enabled":false}`。

1. 使用已有消费者开发账号下单，订单应该仍为 `pending_payment`。
2. 打开商家管理「订单管理」，应该看到店铺子订单，但收件电话/地址不可见，且没有“确认发货”按钮。
3. 通过普通消费者订单页取消待支付订单，库存仍能准确回补；未发起支付的超时释放行为保持不变。
4. 已发起微信支付的正式订单，在未查单/关单前不会自动释放库存。

隔离的 PostgreSQL CI 通过**人工构造的签名/加密样本及测试数据库**验证后端状态机。这些测试数据不能用于真实系统。若想在本机重放集成测试，务必使用**单独可丢弃的 PostgreSQL 数据库**，不可在常用库设置 `XIANLINJI_RUN_DB_TESTS=1`。

## 真实微信商户联调前的配置（只有你拿到凭据后）

在 `backend/.env` 中配置：

```dotenv
WECHAT_PAY_ENABLED=false
WECHAT_PAY_MCHID=实际商户号
WECHAT_PAY_MERCHANT_SERIAL=商户API证书序列号
WECHAT_PAY_PRIVATE_KEY_PATH=/Users/leon/.secrets/wechatpay/apiclient_key.pem
WECHAT_PAY_PUBLIC_KEY_ID=PUB_KEY_ID_...
WECHAT_PAY_PUBLIC_KEY_PATH=/Users/leon/.secrets/wechatpay/wechatpay_pub.pem
WECHAT_PAY_APIV3_KEY=32字节APIv3密钥
WECHAT_PAY_NOTIFY_URL=https://<公网域名>/api/v1/payments/wechat/notify
```

此示例仍为 `WECHAT_PAY_ENABLED=false`，直到具备：真实微信小程序 AppID、真实消费者登录、与商户号绑定、JSAPI 付款权限、可由微信回调公网访问的 HTTPS 接口、退款处理和支付/关单对账机制。**不要将任何 PEM、API v3 密钥、AppSecret、消费者 token、真实收货信息贴进聊天或 GitHub。**

支付上线后需用可信调度器每分钟运行：

```bash
python -m app.scripts.expire_orders --apply
python -m app.scripts.reconcile_wechat --apply
```

第一条只处理**从未发起微信支付**的超时订单。第二条只在支付网关配置完整且已确认远程交易状态时释放库存。不能只运行第一条。

### 官方文档

- [小程序下单](https://pay.wechatpay.cn/doc/v3/merchant/4012791897)
- [小程序调起支付](https://pay.wechatpay.cn/doc/v3/merchant/4012791898)
- [商户订单查询](https://pay.wechatpay.cn/doc/v3/merchant/4012791900)
- [关闭订单](https://pay.wechatpay.cn/doc/v3/merchant/4012791901)
- [支付成功通知](https://pay.wechatpay.cn/doc/v3/merchant/4012791902)
- [JSAPI 接入清单](https://pay.wechatpay.cn/doc/v3/merchant/4012791870)
