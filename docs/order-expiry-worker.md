# 订单超时回收与微信支付对账（2026-11-17）

本阶段解决：订单到期后状态仍显示「待支付」、库存仍被预占的问题。原有 `backend/app/scripts/expire_orders.py` 只能手动运行；现在支持**独立定时扫描工作进程**以及安全的已发起支付订单查单/关单闭环。

## 状态和库存安全边界

| 订单状态及可信条件 | 处理方式 |
| --- | --- |
| 待支付、超时、从未发起微信支付，且没有支付异常/可信通知证据 | PostgreSQL 锁定父订单、事务内关闭主/子订单，库存回补一次，追加 `inventory_movements` |
| 待支付、超时、已有 `payment_initiated_at`，微信支付未配置 | 保留订单与库存、写入 `payment_exception` 和 `order_expiry_events` |
| 已发起支付，微信官方签名查单返回 `SUCCESS` 且交易号/商户号/AppID/金额/币种/openid 均匹配 | 通过原有 `apply_verified_payment` 更新为已支付，不回补库存 |
| 已发起支付，签名查单返回 `CLOSED` 且无其他资金异常 | 关闭本地订单与店铺子订单，事务性释放库存一次 |
| 已发起支付，查单返回 `NOTPAY` | 先请求微信关单，**再进行一次签名查单**；只有收到 `CLOSED` 后才释放；如果查到 `SUCCESS` 走验签支付确认 |
| 网关失败、查单失败、关单失败、关闭状态未确认、标识不匹配、金额不匹配、仍在付款 | **一律不释放库存、不伪造付款状态**；保存异常原因和工作进程审计记录 |
| 订单已经取消、过期或已支付 | 不重复处理，永不二次回补 |

注：即便 `payment_initiated_at` 为空，但订单有 `payment_exception` 或已经出现签名支付通知，也不允许盲目回补库存，需人工审查。

所有订单使用 `SELECT FOR UPDATE SKIP LOCKED`、稳定排序和单订单事务处理；单轮处理上限 1～200 笔，默认 50。多工作进程不会同时关闭同一订单。每轮执行失败后不会在同一轮中无限重复错误订单。

微信支付官方规范：
- [JSAPI 订单状态流转](https://pay.wechatpay.cn/doc/v3/merchant/4012791870)
- [支付成功回调与查单开发指引](https://pay.wechatpay.cn/doc/v3/partner/4012082568)
- [订单查单](https://pay.wechatpay.cn/doc/v3/merchant/4012791858)

## Mac 本地更新

先在 `~/Documents/GitHub/xianlinji` 检查未提交改动：

```bash
cd ~/Documents/GitHub/xianlinji
git status --short
git pull --ff-only origin main

cd infra
docker compose up -d
docker compose ps

cd ../backend
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m alembic current
```

预期迁移版本：`20261117_0008 (head)`。本次只新增审计表 `order_expiry_events`，**不清空已有订单、商品或库存**。

先预览历史超时订单数量（只读）：

```bash
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m app.scripts.expire_orders
```

注意输出的 `not_initiated` 是**安全可回收**、且不存在资金异常证据的超时订单。输出的 `payment_initiated` 表示已发起付款、需要可信查单的超时订单，未配置微信商户时一律保留。

执行一次回收（仅在确认使用本地演示数据库后）：

```bash
python -m app.scripts.expire_orders --apply --batch-size 50
```

启用每分钟自动扫描工作进程（**另开一个终端独立运行**）：

```bash
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m app.scripts.expire_orders --apply --watch --interval 60 --batch-size 50
```

此进程必须持续运行才能自动回收；Mac 睡眠、退出终端或关机时扫描暂停，重新运行后会继续处理历史超时订单。在部署到服务器时应由 systemd、Docker 独立服务或其他进程管理器托管，**不要**放进 `uvicorn --reload` 生命周期，也不要把每个 HTTP 请求变成扫描任务。

## 本地验收与 SQL 核对

不要手工 `UPDATE` 订单为 `paid` 或直接修改 `products.stock_quantity`。

```bash
cd ~/Documents/GitHub/xianlinji/infra

# 统计订单各状态（只读）
docker compose exec postgres psql -U xianlinji -d xianlinji \
  -c "SELECT status, COUNT(*) FROM consumer_orders GROUP BY status ORDER BY status;"

# 新的审计表记录（只读）
docker compose exec postgres psql -U xianlinji -d xianlinji \
  -c "SELECT remote_state,outcome,exception_code,created_at FROM order_expiry_events ORDER BY created_at DESC LIMIT 15;"

# 最近一次库存变动（只读）
docker compose exec postgres psql -U xianlinji -d xianlinji \
  -c "SELECT delta,reason,created_at FROM inventory_movements ORDER BY created_at DESC LIMIT 15;"
```

完成安全回收后，小程序重新打开「我的订单」并刷新，应看到原本从未发起支付的到期订单从「待支付」变为「已超时」，商品可售库存恢复到扣减前（视此前其他正常库存变动而定）。

## 注意事项

- 实际已发起支付但还没有完整微信商户凭据：**不可执行模拟关单或模拟成功，库存保持预占**；异常会出现在平台支付异常工作台。
- 跨设备迁移到 Mac 时 PostgreSQL 容器是独立的新库，订单数据以 Mac 本地容器为准；GitHub 只同步源码，不同步订单数据。
- 新的自动扫描只是订单生命周期兜底，不等同正式日账单对账、退款履约或交易资金结算能力。
