# Phase 6C.1 — 隔离端到端验收（不影响 Mac 演示数据）

## 验收范围

Phase 6C.1 针对消费者 / 商家 / 平台审核员三种身份执行完整 HTTP API 业务流程，使用一次性 PostgreSQL 测试数据与**合成的、仅注入测试进程的支付提供商结果**，不需要也不会联系微信支付服务器。

核心正向路径：

1. 消费者创建待支付订单：服务端价格与库存预占；未支付的发货被拒绝。
2. 使用隔离 CI 数据库中的可信支付核验辅助函数，将订单转换为已付款（**没有新增假支付接口**）。
3. 商家发货，重试同一运单幂等；录入揽收→运输→派送节点，重复和逆序节点不能污染物流。
4. 消费者读取物流并确认收货，重复确认不重复写入收货事件；其他账号无权访问。
5. 消费者申请售后，商家审核同意，重复申请/审核被拒绝。
6. 独立平台审核员创建唯一退款单号：同单重复点击/并发点击只调用一次合成退款提供商。
7. 退款受理保持 PROCESSING；可信 SUCCESS 查询才置为成功；重复查单不重复写审计事件；后续过期 PROCESSING 不能回退成功。
8. 确认消费者和商家订单详情均看到一致的 `refund.status` 和 `funds_settled`。
9. 验证单笔及多店铺拆单退款金额、不可重复退款、全链路期间不发生错误库存回补。
10. 验证支付结果不确定时保持 `verification_required`，不生成第二笔退款。
11. 验证最危险的网络竞态：微信回调先写入 SUCCESS、申请 API 的 HTTP 响应后到，不能覆盖已成功退款状态。

注意：测试模拟网关只在 `unittest.mock.patch` 作用域内存在，未改生产接口，未写入普通 Mac 数据库。

## 代码修复

- `backend/app/api/v1/routes/refunds.py`：所有受锁定保护的退款对象加 `populate_existing`，杜绝同一个 SQLAlchemy Session 缓存的旧状态覆盖更早抵达的已验证退款通知。
- `backend/app/services/refund_flow.py`：重复官方查单且状态未变化时不追加重复日志，仍保留真实不同签名回调的事件审计。

## GitHub CI

`.github/workflows/phase6-check.yml` 的 `orders-integration` 使用单独运行的 PostgreSQL 17 + Redis 服务，应用迁移后运行：

```text
python -m unittest discover -s tests -p 'test_phase6c1_e2e_db.py' -v
```

CI 自动设置 `XIANLINJI_RUN_DB_TESTS=1`、`XIANLINJI_E2E_TESTS=1`。仓库原来的订单/支付/售后/超时扫描回归测试继续运行。

## Mac 上独立执行（推荐）

要在本机执行*隔离*验收，使用新 `infra/compose.e2e.yaml`，其 Docker 项目名为 `xianlinji-phase6c1-e2e`：

| 环境 | 正常演示环境 | Phase 6C.1 独立验收 |
| --- | --- | --- |
| PostgreSQL | `127.0.0.1:5432` | `127.0.0.1:15432` |
| Redis | `127.0.0.1:6379` | `127.0.0.1:16379` |
| 数据库名 | `xianlinji` | `xianlinji_e2e` |
| Compose 项目名 | `xianlinji` | `xianlinji-phase6c1-e2e` |

Mac Terminal：

```bash
cd ~/Documents/GitHub/xianlinji
git status --short
git pull --ff-only origin main

cd backend
source .venv/bin/activate
python -m pip install -r requirements.txt
bash scripts/run_phase6c1_e2e_mac.sh
```

脚本明确设置测试专属 POSTGRES_DB / PORT、Redis 端口和仅用于测试的 JWT 秘钥，并执行数据库迁移、运行 E2E 测试。

**重要：** 测试容器默认保持运行，以便检查问题，不主动执行任何容器/卷删除。可用以下命令单独停止测试环境（不影响普通 Docker Compose 项目）：

```bash
cd ~/Documents/GitHub/xianlinji
docker compose -f infra/compose.e2e.yaml ps
docker compose -f infra/compose.e2e.yaml stop
```

绝不要在普通演示数据库运行 `XIANLINJI_RUN_DB_TESTS=1` 测试。E2E 测试模块包含环境门禁，必须指向正确的专用数据库及端口才能运行。

## 注意边界

通过模拟的可信支付结果仅验证程序业务状态和事务行为，**不是微信真实付款/退款成功或官方快递轨迹的证据**。正式生产仍需证书、退款权限、回调、微信账单对账、快递系统对接、退款失败人工闭环和真实商户联调。
