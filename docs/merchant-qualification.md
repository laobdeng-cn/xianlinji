# 商家资质认证与平台人工审核（Phase 3）

本阶段把原有“商家账号已授权登录”与“经营资质已人工审核”彻底分开。

## 升级顺序（Windows PowerShell）

数据库升级前，请先确保 Docker Desktop 已启动，`infra` 中的 PostgreSQL 与 Redis 正常运行。**不要删除数据卷，不要覆盖现有 `backend/.env`。**

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji
git status --short
git pull --ff-only origin main
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

迁移版本应为 `20261114_0003 (head)`；迁移增加 `users.is_platform_admin`、商家资质状态及审核申请/文件元数据表，**不删除原有店铺、商品及库存数据**。但旧商家统一标记为 `unverified`，历史店铺/商品从公开浏览接口隐藏，直到通过一次新的人工资质审核。

使用独立邮箱创建审核员账号（只需要首次执行；不要使用商家登录邮箱）：

```powershell
.\.venv\Scripts\python.exe -m app.scripts.setup_platform_admin --apply
```

按提示输入审核员邮箱、至少 12 位的强密码并确认，密码不会回显。该命令是**唯一授权的平台审核员开通入口**；没有对外开放的管理员注册 API。登录仍依赖本地 `.env` 中的 `JWT_SECRET`。

重启原来的 FastAPI（先在后端运行窗口按 `Ctrl+C`）：

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

另一终端启动前端：

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\apps\merchant-admin
npm.cmd install
npm.cmd run dev -- --port 5174
```

## 验证步骤

1. 打开 `http://localhost:5174`，使用已有的青禾农场商家账号登录。在侧栏选择「资质认证」。
2. 选择主体类型：农户需「负责人身份证明 + 农业经营或产地证明」；企业/个体工商户需「负责人身份证明 + 营业执照」，并填写登记编号、联系人、地址。
3. 先建立草稿，再上传两类材料（单份不超过 8MB，仅接受有 PDF/JPEG/PNG 文件签名的材料），提交后状态变成「等待平台审核」，商家不可更改已提交的申请。
4. 新标签页打开 `http://localhost:5174/platform-review`，用独立的**平台审核员账号**登录。下载核验两份原始证明，审核通过或填写原因后驳回。
5. 商家刷新认证中心，看到审核意见。驳回可重建新的申请，历史驳回记录仍保留。通过后公开 `/api/v1/stores` 才重新展示在营店铺；**新建商品**还需要独立的商品上架审核，详见 [商品审核与图片上传](product-moderation.md)。升级前已经在售的历史商品兼容保留。

## 安全与数据治理

- 商家凭据与平台审核员凭据使用不同受众的 JWT；商家不能调用审核 API，未登录或其他商家不能下载证明。
- 平台审核员 `is_platform_admin` 默认 `false`，仅由本地交互式命令创建；平台审核和商家登录分别限流。
- 证明文件**不**通过 Web 静态目录发布，不保存在 GitHub。Windows 默认存储在 `%LOCALAPPDATA%\XianLinJi\qualification-evidence`，而不是 OneDrive 项目目录。数据库只保存随机文件名、类型、大小和 SHA256；下载需要鉴权且强制附件方式。
- 审核申请提交后不可修改；平台审核仅允许对 `submitted` 申请决策一次，并记录审核人、时间和原因。驳回后重新申请是新记录，旧记录不会覆盖。
- 新店铺的公开展示及商品上架依赖 `merchants.qualification_status = approved`；审核未通过仍可登录准备商品草稿与库存。
- 此阶段**不**对接工商部门联网核验，所谓“通过”仅表示平台人工审核。正式上线仍需 HTTPS、HttpOnly 会话、加密存储与备份、杀毒扫描、文件保留/删除政策、审核员操作日志和权限分级；不要将本地开发版直接公开在互联网上。

## API 快速索引

| 路径 | 用途 |
| --- | --- |
| `GET /api/v1/merchant/qualification` | 我的认证状态、申请和审核历史 |
| `POST /api/v1/merchant/qualification` | 创建资质草稿 |
| `POST /api/v1/merchant/qualification/{id}/documents` | multipart 私有文件上传 |
| `DELETE /api/v1/merchant/qualification/{id}/documents/{doc_id}` | 草稿材料移除 |
| `GET /api/v1/merchant/qualification/{id}/documents/{doc_id}` | 商家下载自己的材料 |
| `POST /api/v1/merchant/qualification/{id}/submit` | 提交待审核申请 |
| `POST /api/v1/platform/auth/login` | 独立审核员登录 |
| `GET /api/v1/platform/me` | 平台审核员身份检查 |
| `GET /api/v1/platform/verifications` | 按状态查询审核队列 |
| `GET /api/v1/platform/verifications/{id}` | 审核详情 |
| `GET /api/v1/platform/verifications/{id}/documents/{doc_id}` | 审核员下载私有材料 |
| `POST /api/v1/platform/verifications/{id}/review` | 审核通过/驳回（附原因） |

本地隔离测试（不会连接或修改自己的 PostgreSQL）：

```powershell
cd C:\Users\66799\OneDrive\Desktop\xianlinji\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q tests\test_merchant_api.py tests\test_qualification_api.py
```
