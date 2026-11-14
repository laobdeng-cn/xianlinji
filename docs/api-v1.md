# 鲜邻集 API v1（首批公开查询接口）

本阶段仅实现 C 端公开查询，暂不开放无身份验证的新增、修改、删除操作。
后续 B 端商品管理接口将结合商家认证、RBAC 与店铺归属校验实现。

## 接口

| Method | Path | 描述 |
| --- | --- | --- |
| GET | `/api/v1/categories` | 在用分类，按排序权重返回 |
| GET | `/api/v1/stores` | 已审核商家旗下营业中的店铺 |
| GET | `/api/v1/stores/{store_id}` | 营业店铺详情 |
| GET | `/api/v1/products` | 在售商品（仅营业店铺、已审核商家） |
| GET | `/api/v1/products/{product_id}` | 在售商品详情 |

店铺列表支持 `city`、`district`、`q`，商品列表支持 `store_id`、`category_id`、`q`。
列表接口使用 `limit`（1–100，默认 20）和 `offset`（默认 0）分页。
响应包含 `items`、`total`、`limit`、`offset`。

金额使用 `Decimal`，JSON 中以字符串形式输出，以避免浮点精度损失。

## 本地启动和验证

1. 在根目录拉取最新 GitHub 代码：`git pull --ff-only origin main`。
2. 确认 Docker 中的 PostgreSQL、Redis 已启动，并完成迁移：`alembic upgrade head`。
3. 从 `backend` 目录执行：`python -m uvicorn app.main:app --reload`。
4. 打开 `http://127.0.0.1:8000/docs` 或直接请求上述 API。

空数据库会返回空列表，这是正常行为。若需要原型数据，可从 `backend` 目录运行：

```bash
python -m app.scripts.seed_demo --apply
```

该操作只用于本地开发，且不会在启动 API 或迁移时自动运行。脚本按唯一标识检查已有记录，重复执行不会创建重复的演示商品。请勿在生产数据库上运行。
