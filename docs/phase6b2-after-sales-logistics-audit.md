# Phase 6B.2 — 订单详情、物流记录、售后与支付异常工作台

本阶段在 Phase 6B（支付状态机 + 多商家子订单）的基础上加入三个持久化审计模块，默认微信支付仍关闭，不模拟退款成功或快递公司物流轨迹。

## 实现范围

1. **订单详情**：
   - 商家订单列表点击「查看订单详情与售后」，打开 `/orders/:id`，展示订单金额、已支付时收件信息、物流节点和售后状态
   - 消费者「我的订单 → 查看订单详情、物流与售后」跳转 `pages/orders/detail`
   - 商家仅能查看自己店铺的子订单，消费者仅能查看本人订单；未支付前不泄露收件信息给商家
2. **物流记录**：
   - 发货时自动记录 `shipped`；消费者确认收货自动记录 `received`
   - 商家已发货订单可添加 `picked_up`/`in_transit`/`out_for_delivery`/`delivery_attempted` 节点
   - 不支持编辑或删除事件，一切显示明确标识**商家人工录入（非物流公司实时签名/官方轨迹）**
3. **退款售后**：
   - 消费者对经过**可信支付验证**的每个店铺子订单可申请一次全额售后，写入申请及事件表
   - 商家仅能审核所属店铺申请，同意后状态为 `approved_pending_refund`（**待退款处理**），驳回则 `rejected`
   - **不调用真实微信退款接口、不生成退款成功记录、不释放已经确认收款的商品库存**。退款申请与退款实际到账是两个不同的状态域
4. **支付异常对账工作台**：
   - 平台审核员独立登录后从 `/platform-review` 进入 `/platform-payments`
   - 列出已验签支付通知的异常记录、`consumer_orders.payment_exception` 和未关联订单的通知摘要，默认不返回收件人/手机/地址/原始通知
   - `POST /api/v1/platform/payment-anomalies/{order_id}/recheck` 仅使用配置真实微信支付网关并通过签名验证的查单响应，写入 `payment_investigations` 审计；未配置真实商户凭据返回 **503**；不接受人工输入微信交易状态
   - 可信 `SUCCESS` 只有在金额、商户号、AppID、openid 等核验全部通过时才更新付款状态；可信 `CLOSED` 只有仍待支付且已发起支付的订单才能释放库存
   - 不具备日账单下载、账单与银行出入账差异自动比对；仍需真实微信商户联调

## API

```
GET    /api/v1/merchant/orders/{id}
GET    /api/v1/merchant/orders/{id}/logistics
POST   /api/v1/merchant/orders/{id}/logistics
GET    /api/v1/merchant/after-sales
POST   /api/v1/merchant/after-sales/{request_id}/review
GET    /api/v1/consumer/merchant-orders/{id}/logistics
POST   /api/v1/consumer/merchant-orders/{id}/after-sale
GET    /api/v1/consumer/merchant-orders/{id}/after-sale
GET    /api/v1/platform/payment-anomalies
GET    /api/v1/platform/payment-anomalies/{order_id}
POST   /api/v1/platform/payment-anomalies/{order_id}/recheck
```

## macOS 本地更新

先检查当前工作区是否有未提交变更：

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

新迁移版本为 **`20261116_0007 (head)`**，仅新增物流、售后与核查事件相关表，不会清除商品或已有订单。

各服务分别在独立终端启动：

```bash
# 后端（先停旧进程）
cd ~/Documents/GitHub/xianlinji/backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# 商家后台（先停旧 Vite）
cd ~/Documents/GitHub/xianlinji/apps/merchant-admin
npm run type-check
npm run dev -- --host 127.0.0.1 --port 5174 --strictPort

# 小程序（先停旧 uni 编译）
cd ~/Documents/GitHub/xianlinji/apps/miniapp
npm run type-check
npm run dev:mp-weixin
```

### 人工验收建议

1. 商家 `http://127.0.0.1:5174/orders`，选择一笔待支付订单进入详情：应无收件信息、无法发货或申请退款。
2. 小程序「我的订单」进入详情：可查看订单号、店铺商品快照、配送轨迹为空的提示；待支付订单不得申请售后。
3. 商家审核员 `http://127.0.0.1:5174/platform-review` 登录后访问 `/platform-payments`：能看到异常队列或空状态，未配置商户凭据时主动查单不可用。
4. 真正的付款、发货、售后同意后退款等待态，在没有微信商户环境时只由 GitHub CI 的**临时独立数据库合成签名测试**验证。不建议对 Mac 常用开发库手动把订单改成 paid。

## 自动化验收

GitHub Actions 的 `orders-integration` 使用临时 PostgreSQL 与 Redis 实例；Phase 6B.2 测试包括：

- 未支付售后拒绝；其他消费者访问拒绝
- 已验证支付后售后申请、商家审核和审计事件完整性；审批不会写成退款成功
- 商家人工物流节点、消费者收货节点、跨用户访问拒绝
- 平台异常查询要求独立审核员 JWT；未配置商户密钥时主动查单 fail-closed

### 上线前不可跳过的事项

- 按微信支付官方退款接口创建稳定商户退款单号，处理回调并主动查询最终退款结果；暂不支持自动或人工资金结算
- 下载并核对官方交易/退款账单、逐笔匹配及异常报警
- 对真实已付款订单的售后资金分摊和每店铺退款上限增加事务校验
- 对接真实物流公司轨迹及微信交易类小程序发货管理能力
- 完成生产级支付/退款幂等、并发、告警和商户测试环境验收

官方参考：
- https://pay.wechatpay.cn/doc/v3/merchant/4013071031
- https://pay.wechatpay.cn/doc/v3/merchant/4012791862
