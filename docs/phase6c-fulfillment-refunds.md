# Phase 6C · 订单履约与售后闭环

2026-11-17，基于 Phase 6B.2 和订单超时任务实现。

## 范围与状态

- 商家已核验付款订单可发货并填写真实承运人和运单号（沿用旧接口，原运单幂等）；未付款、已取消、已超时和待审核/已同意售后申请禁止发货。
- 物流节点支持揽件、运输中、派送中、派送未成功、重新派送；追加写入、禁止向较早状态回退、完全相同的最近节点不重复写入。明确标注商家人工录入而非快递公司官方轨迹。
- 消费者可以确认收货，订单及物流节点持久化；已确认收货再次提交不会多写记录。
- 售后仍为消费者发起 → 商家审核通过/驳回。业务审核状态与真实退款资金状态**严格分离**。
- 平台审核员单独访问 `/platform-refunds`，查看商家审核通过的申请，按店铺子订单一次性全额退还（总额来自已付款父订单）。
- 退款操作前检查订单状态、已核验微信 transaction_id、365 天窗口和金额；通过原子行锁持久化单一 `out_refund_no = XLJ + 售后申请 UUID`，然后才调用微信支付 V3 退款申请。
- 同一申请不可生成第二个退款单号。退款申请超时也不会重复扣款，必须先查单；结果不确定时保留 `verification_required`。
- 申请接口返回成功只代表 **已受理**，状态显示 `processing`，绝不立即显示成功。只有官方签名查询或签名+AES 解密的退款通知满足原交易号、商户退款单号、微信退款号、金额和币种的多重校验，才推进 `succeeded`。
- 对 `CLOSED`、`ABNORMAL` 保持独立异常状态，不盲目创建二次退款，需平台人工处理；退款成功不会自动恢复商品库存（商品是否退回另行核销）。

### 退款资金状态

| 状态 | 含义 | 前端 |
|---|---|---|
| 未生成退款单 | 商家已同意，平台尚未发起 | 待平台退款 |
| `submitting` | 已持久化固定退款编号，发起中/尚未确认 | 待查单 |
| `processing` | 微信已验签受理，仍在退款中 | 处理中 |
| `verification_required` | 申请/查询结果不确定或资料不符 | 需人工核查 |
| `succeeded` | 官方退款结果可信 SUCCESS | 微信已确认退款成功 |
| `closed` | 官方退款 CLOSED | 已关闭，需人工处理 |
| `abnormal` | 官方退款 ABNORMAL | 退款异常，需人工处理 |

**注意：** 微信退款成功与银行卡到账时间可能不一致；不得使用审核通过或退款申请 HTTP 200 作为资金到账证据。正式生产还需微信交易账单/退款账单比对以及人工异常退款处理能力。

## 核心接口

```
# 商家（商家 JWT）
GET    /api/v1/merchant/orders/{id}
POST   /api/v1/merchant/orders/{id}/ship
POST   /api/v1/merchant/orders/{id}/logistics
GET    /api/v1/merchant/after-sales
POST   /api/v1/merchant/after-sales/{request_id}/review

# 消费者（消费者 JWT）
GET    /api/v1/consumer/orders/{id}
POST   /api/v1/consumer/merchant-orders/{id}/confirm-receipt
POST   /api/v1/consumer/merchant-orders/{id}/after-sale

# 平台审核员（独立 platform JWT）
GET    /api/v1/platform/refunds
GET    /api/v1/platform/refunds/{request_id}
POST   /api/v1/platform/refunds/{request_id}/submit
POST   /api/v1/platform/refunds/{request_id}/recheck

# 微信支付回调（无用户 JWT，强制验证微信签名和解密）
POST   /api/v1/payments/wechat/refund-notify
```

平台退款页面：`http://127.0.0.1:5174/platform-refunds`，商家订单详情：`http://127.0.0.1:5174/orders`。

## Mac 更新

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

预期迁移版本 `20261117_0009 (head)`。只新增 `refund_records` 与 `refund_events`，不删除已存在的产品、订单或库存。继续保持已启动的订单超时扫描独立工作进程；如果仍运行旧代码，停止后重新启动 `--apply --watch --interval 60`。

在独立终端重启后端：

```bash
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

重启商家前端：

```bash
cd ~/Documents/GitHub/xianlinji/apps/merchant-admin
npm run build
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort
```

重编微信小程序：

```bash
cd ~/Documents/GitHub/xianlinji/apps/miniapp
npm run type-check
npm run build:mp-weixin
npm run dev:mp-weixin
```

## 本地验收（未配置微信支付的 Mac）

1. 原有 3 笔订单均已超时：不应出现发货、确认收货、退款成功等操作。商家订单详情应能读取；小程序显示超时状态。
2. 商家后台登录、查看 `订单详情`、`物流时间线` 和 `售后状态`；现有无已支付订单时，物流/售后保持空状态。
3. 平台审核员独立登录，查看 `/platform-refunds` 空队列。商家 token 或消费者 token 访问该 API 应返回 401。
4. 未配置真实支付证书及回调地址时，平台发起真实退款一律返回 503，不会产生退款记录。
5. PostgreSQL 只读查看新表：

```bash
cd ~/Documents/GitHub/xianlinji/infra
docker compose exec postgres psql -U xianlinji -d xianlinji \
  -c "SELECT state, COUNT(*) FROM refund_records GROUP BY state ORDER BY state;"
docker compose exec postgres psql -U xianlinji -d xianlinji \
  -c "SELECT source, action, created_at FROM refund_events ORDER BY created_at DESC LIMIT 20;"
```

完整已支付 → 发货 → 收货 → 售后 → 官方退款 SUCCESS 的状态机由 GitHub Actions 的**独立 CI PostgreSQL + 合成签名结果测试**覆盖；不能用手工 SQL 更新本地 `paid` 或 `succeeded` 作为验收方法。

## 真实商户联调前的必备条件

只有拥有真实微信支付普通商户账号且能接收公开 HTTPS 回调时，才应设置 backend/.env 中：
- `WECHAT_PAY_ENABLED=true` 以及原有 `WECHAT_PAY_*` 商户签名配置
- `WECHAT_PAY_NOTIFY_URL=https://域名/api/v1/payments/wechat/notify`
- `WECHAT_PAY_REFUND_NOTIFY_URL=https://域名/api/v1/payments/wechat/refund-notify`

不要提交密钥和 .env 到 GitHub。还需申请微信支付退款权限、配置实际资金账户，并完成真实对账和异常退款处理验收；这部分无法用本地演示账号替代。

微信官方参考：
- https://pay.wechatpay.cn/doc/v3/merchant/4013071031
- https://pay.wechatpay.cn/doc/v3/merchant/4012791862
- https://pay.wechatpay.cn/doc/v3/merchant/4012791863
