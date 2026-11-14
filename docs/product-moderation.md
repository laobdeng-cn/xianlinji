# 商品图片上传、上架审核与上下架（Phase 4）

本阶段基于现有的商家资质认证、商品 CRUD 与库存管理，增加独立商品审核。

## Windows 本地升级

保留数据库卷与 `backend/.env`，先启动 Docker Desktop，确认 PostgreSQL 与 Redis 正常。

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji
git status --short
git pull --ff-only origin main
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

预期当前迁移版本是 **`20261114_0004 (head)`**。新迁移只增列、增加审核事件表，并把原先在售的历史商品标为已通过审核（兼容已有在售商品），不清空既有商品、店铺和库存。

另开 PowerShell 终端启动商家后台：

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\apps\merchant-admin
npm.cmd install
npm.cmd run dev -- --port 5174
```

若本来就运行着 FastAPI、Vite，先分别按 `Ctrl+C` 再重启。切勿重复运行两份后端占用同一个 8000 端口。

## 验证主流程

1. 使用已通过资质认证的商家账号访问 `http://localhost:5174/login`，进入「商品管理」。
2. 新建商品，填 SKU、分类、售价、商品说明和库存，并上传商品实拍图片（JPG、PNG、WebP，单张不超过 8 MB）。图片会标准化为 WebP，并去掉 GPS/EXIF 元信息。新建默认草稿。
3. 点击商品行「提交审核」。只有资质已通过、店铺正常营业、已上传图片的商品才能提交。待审核期间不可编辑或删除商品。
4. 另开 `http://localhost:5174/platform-review`，使用之前单独创建的平台审核员账号登录，点击「商品上架审核」。平台审核员可以核实商品图、产地、价格与说明，批准或者填写至少 5 字的驳回原因。
5. 商品审核通过后仍是「已下架」，商家点击「上架」才进入公开目录。商家可随时「下架」和「再次上架」，无需反复审核未改动的内容。
6. 审核驳回的商品显示原因，商家可修改图片/资料并再次提交。任何已获审核通过的商品，一旦修改资料或更换图片，会自动下架且失去当前审核许可，需要重新提交。**库存变化不触发资料重审**，原库存流水照常保留。

## 存储与安全约定

- 商品图仅可通过认证商家 API 上传；按图片内容解码后重新编码，最多 2000 万像素、最长边缩到 2200px。支持 JPEG、PNG、WebP；客户端扩展名不决定可信类型。
- Windows 图片目录为 `%LOCALAPPDATA%\XianLinJi\product-images`，不属于 Git 仓库；数据库存随机文件键。**迁移和 Git 更新不会删除图片**，但需要将这个目录与 PostgreSQL 数据一起备份。
- 审核前图片仅持有商家访问令牌的人及平台审核员可通过鉴权接口获取；公开图片接口要求商家资质、店铺状态、商品审核与商品展示状态全部合格。
- 平台审核操作与商家提交、上架、下架、修改事件记录在 `product_review_events` 中；平台审核员不能审核自己名下的商品，已决策的同一轮审核不可重复执行。
- 该阶段为本地 Demo/开发实现，不代替生产的对象存储、内容安全扫描、图片版权核验、CDN、细粒度 RBAC、监控与完整隐私治理。

## API 速查

| 角色 | 接口 | 用途 |
| --- | --- | --- |
| 商家 | `POST /api/v1/merchant/products` | 创建草稿（不可直接指定上架状态） |
| 商家 | `PATCH /api/v1/merchant/products/{id}` | 修改商品资料；审核中被锁定 |
| 商家 | `POST /api/v1/merchant/products/{id}/image` | multipart/form-data，字段 `file` |
| 商家 | `GET /api/v1/merchant/products/{id}/image` | 已登录商家预览自己的图片 |
| 商家 | `POST /api/v1/merchant/products/{id}/submit-review` | 提交审核 |
| 商家 | `POST /api/v1/merchant/products/{id}/publish` | 审核通过后上架 |
| 商家 | `POST /api/v1/merchant/products/{id}/unpublish` | 下架 |
| 商家 | `GET /api/v1/merchant/products/{id}/review-events` | 审核与上下架记录 |
| 平台 | `GET /api/v1/platform/products?status=pending` | 待审核商品列表 |
| 平台 | `GET /api/v1/platform/products/{id}` | 商品审核详情 |
| 平台 | `GET /api/v1/platform/products/{id}/image` | 鉴权获取待审商品图片 |
| 平台 | `POST /api/v1/platform/products/{id}/review` | `{"decision":"approved","note":"人工核验通过"}` 或驳回 |
| 公开 | `GET /api/v1/products/{id}/image` | **仅**已公开上架商品的图片 |

## 隔离测试（不修改你的 PostgreSQL）

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests
```
