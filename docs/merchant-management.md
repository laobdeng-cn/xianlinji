# 商家认证、商品管理与库存（Phase 2）

这一阶段提供真实的商家所有者登录及商品管理：不是开放注册，不会把其他商家的数据暴露给当前商家。

## Windows 本地升级步骤

先确保 `infra` 下 PostgreSQL 及 Redis 已启动，`backend/.env` 的数据库账号密码仍然正确。保留原有 `.env`，**不要覆盖**。

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji
git status --short
git pull --ff-only origin main
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

新的 `20261114_0002` 迁移只增加 `products.deleted_at` 列与 `inventory_movements` 流水表，不清空已有商品。

为已有青禾农场店铺绑定管理员（**只需首次初始化时运行；再次运行会修改该账号密码**）：

```powershell
.\.venv\Scripts\python.exe -m app.scripts.setup_merchant --store-slug qinghe-farm-demo --apply
```

按照终端提示：

1. 输入用于登录的邮箱，也可以直接回车沿用现有的演示邮箱。
2. 输入至少 12 位的密码，再确认一次（输入时不会回显）。
3. 脚本会给现有店铺所属用户设置密码；若 `JWT_SECRET` 尚未配置，会自动在 **git 忽略的** `backend/.env` 中生成足够强的随机密钥，不输出到终端。

执行完毕后 **重启 FastAPI**（原后端终端先 `Ctrl+C`）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

新开一个终端启动商家后台：

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\apps\merchant-admin
npm.cmd install
npm.cmd run dev -- --port 5174
```

访问 http://localhost:5174 ，登录后即可新增、编辑、上下架、删除商品，并在库存中心执行入库、出库和查看流水。Vite 开发代理会把 `/api` 转发到 `127.0.0.1:8000`。

## API

认证入口：`POST /api/v1/merchant/auth/login`（JSON 邮箱、密码）。返回短期 Bearer JWT，客户端必须在后续管理接口发送 `Authorization: Bearer <token>`。

| 路径 | 方法 | 用途 |
| --- | --- | --- |
| `/api/v1/merchant/me` | GET | 当前商家身份与店铺 |
| `/api/v1/merchant/products` | GET | 商家自有商品（包含草稿/下架） |
| `/api/v1/merchant/products` | POST | 为自有店铺新增商品，返回 201 |
| `/api/v1/merchant/products/{id}` | GET | 自有商品详情 |
| `/api/v1/merchant/products/{id}` | PATCH | 编辑字段与上下架 |
| `/api/v1/merchant/products/{id}` | DELETE | 下架后软删除，返回 204 |
| `/api/v1/merchant/products/{id}/inventory` | POST | 增减库存，记录流水，返回 201 |
| `/api/v1/merchant/products/{id}/inventory` | GET | 该商品库存流水 |

`POST /inventory` JSON 示例：

```json
{
  "request_id": "91f42e92-26f3-452b-bc2b-43a85b121519",
  "delta": -2,
  "reason": "线下售出两件"
}
```

- `delta > 0` 是入库，`delta < 0` 是出库，库存不允许为负数。
- `request_id` 必须为每次真实操作生成新的 UUID；相同商品同一请求号重复提交只返回原结果，不能复用请求号执行另一笔操作。
- 所有管理端 API 都会校验 JWT、用户是否有效、商家是否已审核、商品是否归属本商家。跨商家的商品 ID 返回 404。
- 在售商品必须先下架再删除；删除采用软删除，原库存流水保留。公开 `/api/v1/products` 自动排除已删除商品。
- 密码使用 PBKDF2-HMAC-SHA256、随机盐与 600000 次迭代，登录失败使用 Redis 的 15 分钟限流窗口。

## 验证

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests\test_merchant_api.py
```

测试以内存 SQLite 和模拟 Redis 隔离，不连接或清空你的真实 PostgreSQL；包括未登录访问、跨商家隔离、商品 CRUD、软删除、库存幂等与登录限流。

## 生产环境前的事项

目前商家后台是本地开发版：JWT 放在浏览器会话存储中，商家创建由本地 CLI 控制。生产上线前应改为安全的 HttpOnly Cookie + HTTPS、完整的注册/审核与角色权限流程，配合可审计的订单扣减库存机制；不要把当前演示账号直接作为线上正式运营账号。
