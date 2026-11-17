# Phase 7 · 鲜邻集平台运营与数据分析中心

2026-11-17。基于 Phase 6C.1 的已验证支付和退款模型，以**平台审核员独立权限**提供只读数据分析，不新增假交易、模拟收入或真实资金操作。

## 页面与 API

- 入口：[平台审核中心](http://127.0.0.1:5174/platform-review) → **平台运营数据分析**
- 直接访问：`http://127.0.0.1:5174/platform-analytics`
- `GET /api/v1/platform/analytics/overview?start=2026-11-01&end=2026-11-17&low_stock_threshold=10`
- `GET /api/v1/platform/analytics/daily.csv?start=2026-11-01&end=2026-11-17`
- 仅 `platform_access` JWT 且数据库中 `is_platform_admin=true` 的账号可访问。商家/消费者 JWT 不会泄露全站统计。
- 日期筛选是北京时间 `Asia/Shanghai` 的**起止自然日均包含**，数据库查询则使用对应的 UTC 左闭右开时间段；最长连续 180 天。默认最近 30 天（含今天）。

## 指标口径

| 指标 | 唯一事实来源 | 注意事项 |
| --- | --- | --- |
| 新建订单 | `consumer_orders.created_at` | 包括待支付/超时/取消，是下单量而不是收入 |
| 可信支付订单数 | `consumer_orders.status='paid'` 且 `paid_at` 在窗口 | 父订单只算一次，不重复将多店铺子订单计入 |
| 可信成交额 GMV | 上述父订单 `total_amount` 精确 Decimal 求和 | 付款时间口径，无支付凭证的待支付订单不会计入 |
| 成功退款额 | `refund_records.state='succeeded'` 且 `verified_at` 在窗口，金额 `refund_cents / 100` | 商家审核通过、微信受理处理中、退款异常都不算退款成功 |
| 净验证资金流 | 统计窗口内 GMV - 窗口内成功退款 | **不是利润/微信结算账单**；退款可对应窗口外的原订单，数值可能为负 |
| 每日曲线 | `paid_at`、`verified_at` 转北京时间的自然日 | 每日没有数据的日期补零 |
| 订单状态 | **本窗口创建的**订单当前状态 | 是订单创建 cohort 的实时状态快照 |
| 履约进度 | **本窗口确认支付**订单下的 `merchant_orders.status` | 按店铺子订单统计，可能大于父订单数 |
| 售后状态 | `after_sale_requests.created_at` 在窗口 | 商家同意不表示退款已到账 |
| 退款单状态 | `refund_records.created_at` 在窗口 | 状态为最新实时状态，不能代替退款业务确认时间 |
| 店铺/商品排行 | 本窗口已验证支付订单关联的 `merchant_orders.subtotal_amount` / `order_items.line_total` | 金额采用订单的不可变快照；不扣除后来发生的退款 |
| 库存预警 | 当前活跃店铺、已审核在售且未删除的产品 `stock_quantity <= threshold` | **实时快照**，不受日期窗口限制；仅显示库存最低前 20 件，另给总数 |
| 店铺/商品资产 | 当前 `stores` 和未删除的 `products` | 当前状态快照，不是历史任一天的状态 |

金额在后端坚持 SQL Numeric / Python Decimal / 整数分，输出固定两位小数字符串。没有逐条加载订单、消费者地址、微信交易密钥或原始回调的接口。真实结算账单对账和支付手续费暂未包含。

## 本地同步与启动（Mac M1）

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

预计 `20261117_0010 (head)`。此版本只新增 4 条分析查询索引，不修改业务表数据或订单状态。若 Uvicorn 正运行且使用 `--reload`，代码会自动热加载；也可停止后重启：

```bash
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另开终端重启商家/平台前端：

```bash
cd ~/Documents/GitHub/xianlinji/apps/merchant-admin
npm run build
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

登录独立平台审核员账号，再进入 `http://127.0.0.1:5174/platform-analytics`。商家账号不能访问。测试环境里此前三笔订单均为 `expired`，**成交额和退款额显示 ¥0.00 才是正确结果**。

## 验收

1. 先访问平台登录页：`http://127.0.0.1:5174/platform-review`，使用之前配置的审核员账号登录
2. 打开运营页，确认总成交、成功退款、每日曲线、店铺/商品排行均来自本机真实数据库。没有可信付款时金额显示 0
3. 切换最近 7/30/90 天与自定义日期。最多连续 180 天；日期不合法提示 HTTP 422
4. 更改库存阈值（0～100），确认预警数及 SKU 表格相应变化
5. 点击“导出每日 CSV”，检查 Excel/Numbers 打开的 UTF-8 中文表头、日期及金额
6. 在不登录和使用商家 token 时，API 必须返回 401；不包含敏感消费者信息
7. 日常环境仅运行只读 API，不得把测试中的人工验证支付样本写入演示数据库

CI 在独立 PostgreSQL 17 里运行 `test_phase7_analytics_db.py`，涵盖金额精度、父/子订单防重、付款与退款确认时间口径、跨日边界、退款处理中不计成功、库存预警、CSV 和角色隔离。

**注意：** 与 Phase 6C.1 的测试一样，CI 测试中的合成付款/退款只能证明计算逻辑，不能代表真实微信转账。正式经营财务报表仍需微信商户账单对账、手续费、结算差异和退款到账差异的独立核销。
