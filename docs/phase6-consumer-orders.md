# Phase 6A · 消费者身份、地址与多商家订单基础

本阶段在 Phase 5 商品目录基础上新增 **真实数据库订单 / 库存预占 / 取消与超时释放**，不代表已开放微信支付或发货。

## 功能 / 状态

- 消费者端独立 JWT audience `xianlinji-consumer`，与商家 / 平台审核员令牌互不通用
- 微信小程序 `uni.login` code → 后端调用 `jscode2session` → `users.wechat_openid` → 消费者 token。AppSecret 仅在 FastAPI 服务器中
- 单独的本机开发消费者，可选 `CONSUMER_DEV_AUTH_ENABLED=true`，只允许 FastAPI 看到的 loopback 请求，默认关闭
- 每位消费者最多 10 个地址，地址唯一默认项；订单会保存地址快照
- 服务端依据实时、已审核、已上架的商品价格创建订单；先获得商品行锁，再扣减库存与写入流水
- 一张 `consumer_orders` 主订单按店铺拆成多张 `merchant_orders` 子订单及 `order_items`；每张保留商品名称、SKU、单价、数量快照
- 同用户的 `client_request_id` 保证提交幂等，重复相同请求返回原订单，参数不同返回 409
- 状态初始 `pending_payment`；允许取消，15 分钟后由可信后台任务释放超时订单；不支持自行标为 paid
- 商家可以在 `GET /api/v1/merchant/orders` 查看自己店铺的子订单，但未支付订单**不能发货**，目前不提供发货入口

新增表：`consumer_addresses`、`consumer_orders`、`merchant_orders`、`order_items`。Alembic：`20261116_0005`。原有商品与资质数据不迁移、不清理。

## Mac 安装与启动

在你已配置好的项目 `~/Documents/GitHub/xianlinji`：

```bash
cd ~/Documents/GitHub/xianlinji
git status --short
git pull --ff-only origin main

cd backend
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m alembic current
python -m unittest discover -s tests -p 'test_phase6_schemas.py' -v
```

迁移应显示 `20261116_0005 (head)`。Docker Desktop/PostgreSQL/Redis 需处于已启动状态。

### 方案 A：本地开发测试消费者（无微信商户号）

这仅用于模拟器开发，**不要在公网服务器开启**。

1. 编辑 `backend/.env`，新增：

```dotenv
CONSUMER_DEV_AUTH_ENABLED=true
```

2. 在 `backend` 目录执行：

```bash
python -m app.scripts.setup_consumer --apply
```

3. 分别输入一个新的消费者测试邮箱和至少 12 位密码，**不能使用已有商家或平台审核员邮箱**。
4. 重启后端：

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

5. 微信开发者工具 / H5 打开「我的」→「消费者登录」→「本机开发测试账号」，登录后添加收货地址。

**注意**：本地开发消费者使用 `dev:` 前缀 openid，只为测试建立账户。不要为真实用户使用此机制。

### 方案 B：真实微信登录

在仅保留于服务器的 `backend/.env` 中配置：

```dotenv
WECHAT_APPID=你的小程序AppID
WECHAT_APPSECRET=你的小程序AppSecret
CONSUMER_DEV_AUTH_ENABLED=false
```

微信小程序 AppID 必须与编译应用一致。微信开发者工具临时测试 AppID 不一定有可用的 `jscode2session` 凭证。密钥不可提交 GitHub，也不能存放在前端代码。

## 微信小程序运行

```bash
cd ~/Documents/GitHub/xianlinji/apps/miniapp
npm install
npm run type-check
npm run build:mp-weixin
npm run dev:mp-weixin
```

在微信开发者工具导入开发构建目录：

```
/Users/leon/Documents/GitHub/xianlinji/apps/miniapp/dist/dev/mp-weixin
```

本机模拟器默认请求 `http://127.0.0.1:8000`。真机无法访问它：需要可达的 HTTPS 合法域名和请求域名配置。仅模拟器阶段可在本地设置关闭域名校验。

## 业务验收

1. 用商家后台保证至少一件商品已审核、已上架且有库存。
2. C 端「我的」使用消费者开发账号登录；创建地址 A，再新增默认地址 B，检查只有一个默认项。
3. 将商品加入购物车，进入「去结算（测试）」；勾选商品，创建待支付订单。订单金额以**服务端**为准。
4. 「我的订单」应显示待支付（测试）及按店铺拆分商品。
5. 商家端可使用 `GET /api/v1/merchant/orders` 查看自己的子订单（使用现有商家 token）。
6. 返回「我的订单」取消订单，验证库存恢复，不会增加两次。重新点取消接口应幂等。
7. 另建一单，等待 15 分钟后在后端运行：

```bash
python -m app.scripts.expire_orders
python -m app.scripts.expire_orders --apply
```

第一条只统计不修改；第二条正式释放。重复执行应显示 `0` 个新释放。

可查看 PostgreSQL：

```bash
cd ~/Documents/GitHub/xianlinji/infra
docker compose exec postgres psql -U xianlinji -d xianlinji -c "SELECT id, status, total_amount, expires_at FROM consumer_orders ORDER BY created_at DESC LIMIT 5;"
```

不要分享消费者电话、真实地址、JWT 或 AppSecret。

## 上线前必须完成

- 微信支付 API v3 的 JSAPI/小程序下单、回调验签、平台证书和幂等通知处理；**只有验证后的支付回调可以把状态变为 paid**
- 支付成功与取消 / 超时的并发冲突、订单金额核对、支付对账和退款
- 运费模板、配送范围、履约工单、售后与退款一致性
- 超时释放任务交给可靠的定时调度，监控失败与重试；不能依赖开发者手动执行
- 真机 HTTPS 域名、真实用户数据保护、日志脱敏、压测和安全审计

本阶段所有订单都保持 **未支付**，不能触发真实资金流转与商家发货。
