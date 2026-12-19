# 自戎贡耕（xianlinji）

**本地内部熟人免费推荐邀请制**农产品严选电商与直播带货平台，覆盖**消费者微信小程序 / H5**、**商家经营中心**、**平台运营与私域治理中心**、**安全加固的双模式直播引擎**以及 **FastAPI + PostgreSQL + Redis + S3/OSS/COS 对象存储**后端体系。

> **私域业务定位**：**永久免会费、不设会员等级**。游客可自由浏览商品、产区溯源档案与商家介绍；**下单结算与观看直播严格限受邀内部成员**。老成员按限额发放专属邀请码，好友校验通过立即免费开通并自动发放双边积分与无门槛礼券。

---

## 系统架构

```mermaid
flowchart LR
  subgraph Client["前端应用"]
    MP["消费者端 & 小程序商家工作台<br/>uni-app Vue 3 (mp-weixin / H5)<br/>11 主包页 + 19 分包 (37 页)"]
    MC["商家经营中心<br/>Vue 3 + Vite (纯白侧栏 · 11 项)"]
    PC["平台运营中心<br/>Vue 3 + Vite (深炭黑侧栏 · 2 组 12 项)"]
  end

  subgraph Edge["生产接入与流媒体层"]
    CAD["Caddy 2 自动 HTTPS 网关<br/>shop / admin 域名隔离 · TLS 自动续期"]
    H5["shop-h5 (Nginx)<br/>消费端 H5 静态资源"]
    ADM["admin-web (Nginx)<br/>管理端 SPA + API 反代"]
    MTX["MediaMTX (可选 self-hosted-live)<br/>RTMP :1935 · HLS :8888 · WebRTC :8889"]
  end

  subgraph Core["后端与守护进程"]
    API["FastAPI API (33 路由模块)<br/>+ WebSocket 实时直播间引擎"]
    WRK["后台 Workers<br/>expiry 超时关单 · maintenance 订阅消息与维护"]
  end

  subgraph Data["隔离数据层 (data internal network)"]
    PG["PostgreSQL 17<br/>73 份 Alembic 迁移 (0001 ~ 0073)"]
    RD["Redis 8<br/>缓存 / 限流 / 播放租约 / 队列"]
  end

  subgraph External["外部通道（默认 Fail-Closed）"]
    WX["微信小程序登录 / 微信支付 v3 与退款回调<br/>发货信息录入 / 订阅消息 / 短信 / 物流 / 云直播 CDN"]
  end

  MP --> CAD
  MC --> CAD
  PC --> CAD
  CAD -->|SHOP_DOMAIN| H5
  CAD -->|SHOP_DOMAIN /api/* & /health*| API
  CAD -->|ADMIN_DOMAIN| ADM
  ADM --> API
  CAD -.->|可选 /live-hls/*| MTX
  MTX -->|Webhook 密钥鉴权 & 上下线回调| API
  API --> PG
  API --> RD
  WRK --> PG
  WRK --> RD
  API -.->|正式凭据开启后| WX
  WRK -.->|正式凭据开启后| WX
```

---

## 核心功能模块

### 1. 小程序端（`apps/miniapp/` — 11 主包页 + 19 分包，含独立商家工作台分包）
- **私域免费推荐邀请制（P0）**：自动识别分享链接 `?invite=CODE`，游客可浏览商品与产地档案，下单与看播自动唤起邀请码激活卡；校验通过**立即免费开通**并自动入账双边积分与无门槛礼券。内置 **Canvas 黑金专属邀请海报**（内嵌纯 TypeScript 零依赖 **ISO/IEC 18004 二维码**矩阵生成），扫码直达开通页并自动回填邀请码。
- **社交送礼与时令预售（P0）**：支持**「送给好友」**赠礼下单，生成 `GIFT-XXXXXX` 礼券，受赠方 **0 元填址领取并自动免费入会**；内置**时令预售日历与开售提醒**，覆盖节气鲜货上新预约。
- **储值、周期购与电子提货卡（P1）**：在「贡耕权益中心」（`pages/club/wallet`）提供：
  - **会员储值卡**：充值赠金、**本金与赠金拆分记账**及完整流水（真实支付环境默认 Fail-Closed）。
  - **贡耕周期购**：支持储值余额开通、**一键顺延一期**、随时**暂停/恢复**配送计划。
  - **企业电子提货卡**：凭卡密兑换 **0 元提货并自动免费入会**。
- **本地熟人私域服务（P2）**：在「本地熟人服务」（`pages/club/local`）提供：
  - **本地定点自提**：结算页支持**本地免费自提**，生成 **`ZT-XXXXXX` 核销码 + 可扫描二维码**，供商家工作台扫码/输码核销。
  - **单位/企业福利集采**：在线提交集采需求，由平台跟进并一键转化为电子提货卡。
  - **简洁版老带新榜**：无等级、无付费门槛，仅展示脱敏邻里成员推荐人数与推荐积分。
- **独立小程序商家工作台分包（`pages/merchant/*`，一期 + 二期 + 三期完整闭环）**：买家与商家 JWT 令牌和本地存储严格隔离，视觉与品牌黑金 + 朱红体系完全统一；合作商家可在「我的 → 商家工作台」一键微信绑定与切换身份，支持**今日经营概览**、**手机实时改价/调库存/上下架/拍照换图**（降价与 ≤ +20% 调价即时生效，> +20% 自动风控拦截）、**移动直播中控台**（一键开播/停播、RTMP 推流参数与微信 `<live-pusher>` 挂接、单手切讲解品、发直播专享券与弹幕/禁言场控）、**自提扫码核销、快递扫码录单发货与手机端售后审核**、**员工子账号分权（店主 / 主播场控 / 自提核销员，24h 一次性邀请码 `STF-XXXXXX` 与实时撤权）**、**微信新单/售后订阅提醒偏好**，以及**定向受邀合作农户移动入驻通道**（凭平台 `MCH-XXXXXX` 定向码拍照提交资质，严格不对外公开）。
- **逛店、多规格、产地溯源与双模式履约**：首页由平台后台可视化配置 Banner、热搜词与私域横幅文案；商品支持**多规格 SKU** 与黑金**产地溯源档案卡**；支持平台券 / 店铺券 / 无门槛礼券 / 积分抵扣及同城预约鲜配 + 全国冷链快递；「我的」页集成黑金会员横卡、账户权益三栏（会员储值 / 优惠券 / 我的积分）、订单 5 格、关注直播间、**2×5 常用服务宫格**与 1v1 **专属会员管家**弹窗。
- **安全加固的沉浸式直播间**：仿抖音 9:16 沉浸式直播间（仅限受邀成员观看，拉流携带短期签名 `play_token`），支持低延迟 HLS / WebRTC 播放、实时 WebSocket 弹幕（限流与敏感词过滤）、禁言实时推送、主播公告、讲解浮卡、专享券、**直播间内多规格 SKU 选品加购**与**实时成单飘条**。

### 2. 商家经营中心（`apps/merchant-admin/` — 纯白侧栏 + 朱红 `#DC2430`，5 组 11 项）
- **经营**：工作台（核心经营指标与待办订单速览）。
- **订单与履约**：订单管理、配送履约、配送设置（同城预约鲜配、满额包邮与全国冷链配置）。
- **商品**：商品管理（含多规格 SKU 弹窗与产地批次入口）、消费者评价、库存管理。
- **直播与营销**：直播带货（双模式推拉流切换、OBS / 浏览器摄像头推流、直播中控台实时战报、实时弹幕管理/删评/禁言、讲解品切换、发券与成单飘条）、店铺优惠券。
- **店铺设置**：店铺装修（含专属会员管家信息配置）、资质认证。

### 3. 平台运营与私域治理中心（`apps/merchant-admin/` — 深炭黑侧栏 `#141519` + 朱红 `#DC2430`，2 组 12 项）
- **经营与私域（6 项）**：
  - 运营总览（`/platform-analytics`）
  - 私域会员与邀请（`/platform-membership`：签发限额邀请码、配置双边积分与无门槛券、推荐关系链与名额治理）
  - 首页运营与自检（`/platform-storefront`：Banner 与热搜词配置、全站生产上线就绪自检）
  - 储值周期与提货卡（`/platform-retention`：储值档位、周期购套餐、企业电子提货卡批量发卡）
  - 自提与集采（`/platform-local`：定点自提点与核销、单位集采申请审核与一键转电子提货卡）
  - 直播场次报表（`/platform-live`：场次状态与订单归因统计）
- **审核与运营（6 项）**：
  - 平台审核（`/platform-review`）
  - 产地批次审核（`/platform-product-batches`）
  - 站内公告（`/platform-announcements`）
  - 平台优惠券（`/platform-coupons`）
  - 消费者反馈工单（`/platform-feedback`）
  - 退款售后（`/platform-refunds`）

### 4. 双模式直播架构与安全机制
- **视频源与业务层解耦**：支持 `self_hosted`（Docker 自建 **MediaMTX**，RTMP / WebRTC WHIP 推流 + 低延迟 HLS 拉流）、`cloud_cdn`（阿里云 / 腾讯云直播 CDN `.m3u8`）与 `wechat_channels`（微信视频号入口），场次、挂品、弹幕、发券与订单归因共用同一套后端 API。
- **私域拉流与推流安全**：
  - 播放侧启用短期签名 **`play_token`**（`pt` 参数）+ **IP 分片租约**校验；在私域门禁开启时，未签名直连直接返回 **`401`**。
  - MediaMTX 鉴权与上下线回调均校验 **`X-Live-Media-Secret` / `secret`** 密钥（`hmac.compare_digest` 恒定时间比对）。
  - 互动侧具备**弹幕限流**（消费者 5 秒内最多 3 条）、**点赞限流**、**敏感词过滤**、管理员删评与**禁言实时 WebSocket 推送**。
- 详见 [双模式直播架构与联调手册](docs/live-dual-mode.md) 与 [视频号直播入口说明](docs/wechat-live.md)。

---

## 技术栈

| 层级 | 技术选型 |
| --- | --- |
| 后端 API & 实时引擎 | Python 3.13、FastAPI（`api/v1/router.py` 共 **33 个路由模块**、39 组路由挂载）、SQLAlchemy 2、Alembic（**73 份迁移版本** `0001 ~ 0073`）、Pydantic v2、WebSocket、S3 SigV4 对象存储（OSS/COS/R2） |
| 数据与缓存 | PostgreSQL 17、Redis 8 |
| 小程序与 H5 端 | uni-app（Vue 3 + TypeScript + Vite 5），支持 `mp-weixin`（**11 主包页 + 19 分包 / 37 页**，共 48 页，含 `pages/merchant/*` 商家工作台 7 页分包）与 H5（`hls.js`） |
| 商家 / 平台双后台 | Vue 3.5、TypeScript、Pinia、Vue Router 5、Vite 8、Vitest、`hls.js` |
| 生产网关与流媒体 | Caddy 2 Alpine（自动 HTTPS）、Nginx Alpine、MediaMTX（可选 `--profile self-hosted-live`）、Docker Compose |
| 自动化测试 & CI | pytest（数据库集成测试、WebSocket 直播间与 API 契约测试）、Vitest、`vue-tsc`、GitHub Actions |

---

## 目录结构

```text
xianlinji/
├── backend/                     # FastAPI 后端、Alembic 迁移、后台 Worker 与 pytest 套件
│   ├── alembic/versions/        # 0001 ~ 0071 共 71 份数据库迁移脚本
│   ├── app/
│   │   ├── api/v1/
│   │   │   ├── router.py        # 聚合 31 个核心路由模块（37 组路由挂载）
│   │   │   └── routes/          # 消费者、私域会员/送礼/预售/储值周期提货卡/自提集采、商家、平台、直播 WS、支付与退款
│   │   ├── models/              # SQLAlchemy 2 ORM 模型
│   │   ├── services/            # 领域服务（私域门禁、结算、优惠券、积分、直播间 Broker 与安全签发等）
│   │   └── scripts/             # 运维与守护脚本（expire_orders、consumer_maintenance、setup_platform_admin 等）
│   └── tests/                   # 数据库集成测试与 API 契约测试
├── apps/
│   ├── miniapp/                 # 消费者微信小程序 / H5（11 主包页 + 18 分包）
│   │   └── src/
│   │       ├── components/      # 含 InvitePosterModal Canvas 邀请海报等公共组件
│   │       ├── utils/qrcode.ts  # 零依赖纯 TS ISO/IEC 18004 二维码矩阵生成器
│   │       └── pages/           # 主包与 product / gift / club / orders / after-sale 等分包
│   └── merchant-admin/          # 商家中心（11 项）+ 平台运营中心（2 组 12 项）统一应用
├── infra/
│   ├── compose.yaml             # 本地开发 PostgreSQL 17 + Redis 8
│   ├── compose.prod.yaml        # 生产全栈编排（可选 --profile self-hosted-live）
│   ├── Caddyfile.prod           # 生产自动 HTTPS 反代与 shop/admin 域名隔离规则
│   ├── .env.prod.example        # 生产环境变量模板
│   ├── Dockerfile.mediamtx      # MediaMTX 流媒体镜像（仅 self-hosted-live 使用）
│   ├── mediamtx.yml             # RTMP / HLS / WebRTC 与回调鉴权配置
│   └── scripts/
│       ├── prod-preflight.sh    # 生产部署前离线配置预检
│       ├── prod-backup.sh       # PostgreSQL 自动备份脚本
│       └── push-demo-live-stream.sh  # FFmpeg 模拟推流脚本
├── docs/                        # 生产上线、直播、API、支付与风控文档
└── .github/workflows/           # CI 流水线（后端测试 + 后台单测构建 + 小程序主包体积检查）
```

---

## 快速上手

### 方式一：本地开发模式

#### 1. 启动基础设施（PostgreSQL 17 + Redis 8）
```bash
cp infra/.env.example infra/.env
docker compose -f infra/compose.yaml up -d
```

#### 2. 启动后端 API
```bash
cp backend/.env.example backend/.env
# 确保 backend/.env 中的 POSTGRES_PASSWORD 与 infra/.env 一致，并配置至少 32 位 JWT_SECRET
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

可选后台守护 Worker：
```bash
python -m app.scripts.expire_orders --apply --watch              # 超时未支付自动关单并释放库存
python -m app.scripts.consumer_maintenance --watch --interval 60 # 微信订阅消息派发 & 过期会话/验证码清理
```

#### 3. 启动商家中心 & 平台运营中心
```bash
cd apps/merchant-admin
npm ci
npm run dev          # 默认 http://127.0.0.1:5173
```

#### 4. 启动消费者小程序 / H5
```bash
cd apps/miniapp
npm ci
npm run dev:h5            # H5 本地预览
npm run dev:mp-weixin     # 微信开发者工具导入 apps/miniapp/dist/dev/mp-weixin
npm run build:mp-weixin   # 生产分包构建（主包严格控制在 2MB 以内）
```

---

### 方式二：生产环境一键部署（Docker Compose + Caddy 自动 HTTPS）

依托 [infra/compose.prod.yaml](infra/compose.prod.yaml) 与 [infra/Caddyfile.prod](infra/Caddyfile.prod) 一键拉起完整生产栈（`postgres`、`redis`、`migrate`、`api`、`expiry`、`maintenance`、`admin-web`、`shop-h5`、`caddy`）：

```bash
# 1. 复制并配置生产环境变量（严禁提交 Git）
cp infra/.env.prod.example infra/.env.prod
chmod 600 infra/.env.prod
mkdir -p backend/.private/prod-keys && chmod 700 backend/.private/prod-keys

# 2. 执行上线前强制配置预检
bash infra/scripts/prod-preflight.sh infra/.env.prod

# 3. 启动完整生产栈（自动执行 0001~0071 迁移并签发 Let's Encrypt HTTPS 证书）
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml up -d --build

# 4. 幂等开服初始化（预置分类、储值档位与首批私域创始邀请码）
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml \
  exec api python -m app.scripts.bootstrap_production --apply --founder-code ZRGG2026 --founder-quota 50

# 如未使用云直播 CDN，可按需启用自建 MediaMTX 流媒体服务：
# docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml --profile self-hosted-live up -d --build

# 4. 首次创建平台管理员账号
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml \
  exec -it api python -m app.scripts.setup_platform_admin --apply
```

生产网关域名隔离策略：
- **`SHOP_DOMAIN`**：承载消费端 H5、微信小程序 API、直播 WebSocket 与微信支付/退款回调；强拦截 `/api/v1/admin/*`、`/api/v1/platform/*`、`/api/v1/merchant/*`、`/api/v1/internal/*`、`/api/v1/ops/*`、`/api/v1/dev/*` 及 Swagger 文档路径（返回 `403`）。
- **`ADMIN_DOMAIN`**：承载商家中心与平台运营中心 Web 端及管理端 API；拦截 `/docs`、`/redoc` 与 `/openapi.json`。
- 完整域名、OSS/COS、微信登录/支付、短信、物流与备份步骤详见 [docs/production-launch-guide.md](docs/production-launch-guide.md)。

### 本地直播推流调试（可选）
```bash
# 商家中心开启自建流媒体场次后，可使用 FFmpeg 模拟推流联调
./infra/scripts/push-demo-live-stream.sh 'rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>'
```

---

## 运行全量测试与质量门禁

```bash
# 1. 后端全量测试（含数据库集成测试与 WebSocket 直播间测试）
cd backend
PYTHONPATH=. XIANLINJI_RUN_DB_TESTS=1 pytest -q

# 2. 商家与平台后台类型检查、构建及单元测试
cd apps/merchant-admin
npm run build
npm run test:unit -- --run

# 3. 小程序单元测试、类型检查及双端构建
cd apps/miniapp
npm test
npm run type-check
npm run build:h5
npm run build:mp-weixin
```

---

## 文档索引

| 文档 | 说明 |
| --- | --- |
| [docs/production-launch-guide.md](docs/production-launch-guide.md) | 「自戎贡耕」云端正式上线操作手册（域名、自动 HTTPS、OSS/COS、微信登录/支付、备份与验收） |
| [docs/live-dual-mode.md](docs/live-dual-mode.md) | 双模式直播（MediaMTX / 云 CDN / 微信视频号）架构、WebSocket 协议与联调指南 |
| [docs/wechat-live.md](docs/wechat-live.md) | 视频号直播入口说明 |
| [docs/miniapp-external-channel-readiness.md](docs/miniapp-external-channel-readiness.md) | 小程序正式上线外部通道就绪检查（历史阶段记录，上线配置以 `production-launch-guide.md` 为准） |
| [docs/api-v1.md](docs/api-v1.md) | 核心 API v1 设计说明 |
| [docs/order-expiry-worker.md](docs/order-expiry-worker.md) | 订单超时关闭与库存释放 Worker 说明 |
| [docs/phase6b-wechat-pay-fulfillment.md](docs/phase6b-wechat-pay-fulfillment.md) | 微信支付 v3 回调、履约与幂等设计 |
| [docs/phase7-platform-operations-analytics.md](docs/phase7-platform-operations-analytics.md) | 平台运营数据分析与风控看板说明 |
| [AGENTS.md](AGENTS.md) | 仓库多模型协作与验收规范 |

---

## 安全与上线约束

- **默认 Fail-Closed**：微信登录、微信支付/退款、储值真实支付、发货信息上报、订阅消息、短信与物流查询在未配置完整正式凭据与公网 HTTPS 回调地址前均自动拒绝放行，避免误发生产请求。
- **严格隔离机密**：`.env`、`.env.*`（`.env.example` 除外）、`backend/.private/`、微信支付私钥及真实订单数据均已纳入 `.gitignore`，严禁提交至版本库。
- **数据库与管理面隔离**：生产环境 `postgres`（`5432`）、`redis`（`6379`）与 `api`（`8000`）均处于 `data` 内部隔离网络，禁止直接暴露公网。
- **正式发版前必检**：在 `apps/miniapp/src/manifest.json` 填入真实 `mp-weixin.appid`，关闭 `VITE_STOREFRONT_PREVIEW` 与 `VITE_STOREFRONT_TEST_LOGIN`，先运行 `bash infra/scripts/prod-preflight.sh infra/.env.prod`，再按 [docs/production-launch-guide.md](docs/production-launch-guide.md) 逐项核对平台端「生产上线就绪自检」。
