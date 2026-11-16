# Phase 6A 最终验收：取消订单 / 库存准确回补 / 超时释放

本次不改变数据库模型及 API，重点验证已有订单逻辑的事务安全性。

## 已在 GitHub CI 使用独立 PostgreSQL 测试库自动验证

`backend/tests/test_phase6_db.py` 新增以下场景：

- **两次并发取消同一订单**：只产生一次正向库存流水；商品库存恢复至下单前值
- **实际执行超时释放脚本**：dry-run 不写库，首次 `--apply` 释放库存并更新主/子订单状态；第二次 `--apply` 释放 0 单，库存保持不变
- **多店铺订单取消**：各店铺商品各回补一次；其他消费者的取消请求返回 404
- 原有测试仍覆盖：创建订单服务端定价、重复下单幂等、缺货/下架拒绝、不同消费者订单隔离

注意：这组 DB 集成测试使用 `XIANLINJI_RUN_DB_TESTS=1`，**仅允许在独立、可丢弃的 CI 测试数据库运行**。测试会真实写入、修改商品状态和订单；不得对你的 Mac 常用开发库直接运行该测试文件。

## Mac 本地同步和非破坏性验证

```bash
cd ~/Documents/GitHub/xianlinji
git status --short
git pull --ff-only origin main

cd backend
source .venv/bin/activate
python -m unittest discover -s tests -p 'test_phase6_schemas.py' -v
python -m alembic current
```

此次只新增测试和文档，**没有新的 Alembic migration，正常不需要运行 upgrade**。

在微信开发者工具中，先打开「我的 → 我的订单」，选择一个状态为「待支付（测试）」的订单。

打开另一终端，记录当前演示商品库存：

```bash
cd ~/Documents/GitHub/xianlinji/infra
docker compose exec postgres psql -U xianlinji -d xianlinji -c "SELECT id, name, stock_quantity FROM products WHERE name = '测试商品01';"
```

然后在小程序点击 **取消订单**，刷新商家商品列表或重新执行库存 SQL：

- 如果订单内有 3 件，则库存应比取消前增加 **3** 件
- 订单状态变为 `cancelled`（如果已过期则可能为 `expired`）
- 再次取消同一订单，不应重复增加库存

可以在 PostgreSQL 中检查最近订单的公开状态（不要分享用户联系方式、完整收货地址或 token）：

```bash
docker compose exec postgres psql -U xianlinji -d xianlinji -c "SELECT id, status, total_amount, expires_at FROM consumer_orders ORDER BY created_at DESC LIMIT 5;"
```

库存流水核对：

```bash
docker compose exec postgres psql -U xianlinji -d xianlinji -c "SELECT delta, quantity_before, quantity_after, reason, created_at FROM inventory_movements WHERE product_id = (SELECT id FROM products WHERE name = '测试商品01' ORDER BY created_at DESC LIMIT 1) ORDER BY created_at DESC LIMIT 10;"
```

取消后应有对应的负向预占与正向释放流水。两条流水相加为零，不等同于所有历史库存调整都应抵消。

## 超时清理

本地正常业务可以执行：

```bash
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m app.scripts.expire_orders
python -m app.scripts.expire_orders --apply
```

第一条只打印待处理数量；第二条对**所有已超过 15 分钟的待支付订单**执行库存回补，可能更改你已有的测试订单，所以务必确认确实要清理这些订单。

CI 使用独立数据库把测试订单的到期时间设置在过去，自动验证完整脚本并再次执行确认不会重复回补；无须修改 Mac 本地数据库的到期时间。

## 上线范围

Phase 6A 仍为**未支付订单基础**：开发环境没有真实微信付款、自动定时任务、配送履约、退款。请勿把测试订单展示成已付款或让商家发货。Phase 6B 应在接入微信支付之前增加验签、幂等通知和支付/取消/超时竞争测试。
