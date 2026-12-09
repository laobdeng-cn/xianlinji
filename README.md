# 鲜邻集（Xianlinji）

本地农产品多商家电商平台，覆盖**消费者微信小程序 / H5**、**商家经营中心**、**平台运营审核中心**、**双模式直播带货引擎**以及 **FastAPI + PostgreSQL + Redis** 后端与异步履约对账体系。

---

## 系统架构

```mermaid
flowchart LR
  subgraph Client["前端应用"]
    MP["消费者端<br/>uni-app Vue 3 (mp-weixin / H5)"]
    MC["商家经营中心<br/>Vue 3 + Vite (纯白侧栏)"]
    PC["平台运营中心<br/>Vue 3 + Vite (深炭黑侧栏)"]
  end

  subgraph Edge["接入与流媒体层"]
    NGX["Nginx 网关<br/>REST / WS / HLS / WHIP 反代"]
    MTX["MediaMTX (本地自建流媒体)<br/>RTMP :1935 · HLS :8888 · WebRTC :8889"]
  end

  subgraph Core["后端与守护进程"]
    API["FastAPI API + WebSocket 直播间引擎"]
    WRK["后台 Workers<br/>超时关单 / 订阅消息派发 / 小店同步 / 监控告警"]
  end

  subgraph Data["存储层"]
    PG["PostgreSQL 17<br/>60 份 Alembic 迁移"]
    RD["Redis 8<br/>缓存 / Token / 队列"]
  end

  subgraph External["外部通道（默认 Fail-Closed）"]
    WX["微信登录 / 微信支付 v3 / 发货信息录入<br/>订阅消息 / 视频号 / 微信小店 / 云直播 CDN"]
  end

  MP --> NGX
  MC --> NGX
  PC --> NGX
  NGX --> API
  NGX --> MTX
  MTX -->|鉴权 & 上下线回调| API
  API --> PG
  API --> RD
  WRK --> PG
  WRK --> RD
  API -.->|正式凭据开启后| WX
  WRK -.->|正式凭据开启后| WX
```

---

## 核心功能模块

### 1. 消费者端（`apps/miniapp/` — 微信小程序分包 + H5）
- **逛店与发现**：首页区域筛选与瀑布流分页加载、当季分类、附近好店、店铺主页、商品溯源批次与消费者评价。
- **营销与领券**：平台券 / 店铺券 / 满减 / 折扣 / 新人券完整体系；商品详情页直领店铺券、结算页**自动推荐最优优惠券**并精准试算满减与折扣上限。
- **购物与交易闭环**：购物车一键清理失效商品与直达店铺领券、多店拆单结算、本地配送时段选择、微信地址一键导入、订单详情「再来一单」、完整售后退货物流与退款追踪。
- **触达与会员体系**：站内消息中心（含一键全部已读）、微信订阅消息授权与异步派发（发货提醒 / 退款进度）、会员权益与积分体系、发票抬头与开票申请、分销推广员链接归因。
- **双模式沉浸式直播间 & 回放**：9:16 全屏直播间（低延迟 HLS 播放、实时 WebSocket 弹幕、主播公告、实时「正在讲解」商品浮卡、直播间专享券弹窗、小黄车抽屉、点赞飘心动画与订单归因）；支持直播回放播放、倍速、观看进度跨端同步与完播统计。

### 2. 商家经营中心（`apps/merchant-admin/` — 纯白侧栏 + 鲜邻红 `#DC2430`）
- **经营工作台**：待发货、待审售后、配送中、在售商品核心指标与最近订单缩略图速览。
- **商品与溯源**：商品建档/多图上传/审核提报、库存调整与流水、产地采摘批次与装箱溯源、消费者评价查看。
- **订单与履约**：多状态订单管理、发货与快递单号/批次绑定、本地配送规则与配送时段配置、订单开票处理、售后审核。
- **直播带货与中控台**：场次排期/开播/结束、挂品排序、**双模式推拉流切换**、浏览器摄像头一键开播（WebRTC WHIP）、OBS 推流密钥管理、实时弹幕互动/置顶/删评/禁言、实时切「正在讲解」商品、实时向直播间推送店铺券、微信小店商品映射及回放上传与数据复盘。
- **营销与资质**：店铺优惠券活动创建、商品分销比例设置、店铺装修与商家资质材料提报。

### 3. 平台运营审核中心（`apps/merchant-admin/` — 深炭黑侧栏 `#141519` + 鲜邻红 `#DC2430`）
- **经营总览与风控**：全站成交/退款趋势、订单履约分布、店铺经营排行、低库存预警、CSV 脱敏导出。
- **审核治理**：商家资质审核、商品上架审核、产地批次审核、消费者评价审核、消费者反馈工单处理、站内公告发布、平台优惠券配置。
- **交易、退款与对账**：退款审核工作台、支付异常核查、微信交易账单 / 资金账单对账、分销佣金提现审核、微信发货同步、微信小店试运营/结算/告警/多场次对比全套治理工具。

### 4. 双模式直播架构（本地打通 → 零重写上线）
- **本地 / 演示 / H5 阶段（`self_hosted`）**：通过 Docker 单容器 **MediaMTX** 实现 RTMP / WebRTC WHIP 推流与低延迟 HLS 拉流，配齐 FastAPI WebSocket 实时互动与商家中控台。
- **正式上线阶段（`cloud_cdn` / `wechat_channels`）**：场次管理、挂品、弹幕、发券、订单归因与报表**零代码重写**，只需在场次配置切换为云直播 CDN（如腾讯云 CSS / 阿里云直播 `.m3u8`）或微信视频号原生入口（`wx.openChannelsLive` + `<store-product>`）。
- 详见 [双模式直播架构与联调手册](docs/live-dual-mode.md) 及 [视频号与微信小店接入文档](docs/wechat-live.md)。

---

## 技术栈

| 层级 | 技术选型 |
| --- | --- |
| 后端 API & 实时引擎 | Python 3.13、FastAPI、SQLAlchemy 2、Alembic（60 个迁移版本）、Pydantic v2、WebSocket |
| 数据与缓存 | PostgreSQL 17、Redis 8 |
| 消费者端 | uni-app (Vue 3 + TypeScript + Vite 5)，支持 `mp-weixin`（20 个分包，主包 `< 2MB`）与 H5（按需加载 `hls.js`） |
| 商家 / 平台双后台 | Vue 3.5、TypeScript、Pinia、Vue Router 5、Vite 8、Vitest、`hls.js` |
| 本地流媒体与部署 | MediaMTX v1.22.1（RTMP / LL-HLS / WebRTC WHIP）、Nginx Alpine、Docker Compose |
| 自动化测试 & CI | pytest（260+ 数据库集成与契约测试）、Vitest、Node Test、`vue-tsc`、GitHub Actions |

---

## 目录结构

```text
xianlinji/
├── backend/                     # FastAPI 后端、Alembic 迁移、后台 Worker 与 pytest 套件
│   ├── alembic/versions/        # 0001 ~ 0060 完整数据库迁移脚本
│   ├── app/
│   │   ├── api/v1/routes/       # 消费者、商家、平台、直播间 WS、支付与小店路由
│   │   ├── models/              # SQLAlchemy 2 ORM 模型
│   │   ├── services/            # 领域服务（结算、优惠券、直播间 Broker、订阅消息、对账等）
│   │   └── scripts/             # CLI 与守护 Worker（超时关单、维护、预发布初始化等）
│   └── tests/                   # 数据库集成测试与 API 契约测试
├── apps/
│   ├── miniapp/                 # 消费者微信小程序 / H5（uni-app Vue 3）
│   └── merchant-admin/          # 商家中心 + 平台运营中心统一双端应用（Vue 3 + Vite）
├── infra/
│   ├── compose.yaml             # 本地开发 PostgreSQL + Redis
│   ├── compose.wechat-shop-preprod.yaml  # 隔离预发布全栈编排（含 MediaMTX 直播服务）
│   ├── compose.wechat-shop-real.yaml     # 真实微信小店试运营编排
│   ├── Dockerfile.mediamtx      # MediaMTX 流媒体镜像
│   ├── mediamtx.yml             # RTMP / LL-HLS / WebRTC 与后端回调配置
│   └── scripts/push-demo-live-stream.sh  # FFmpeg 一键模拟推流脚本
├── docs/                        # 架构、验收、对账与上线手册
└── .github/workflows/           # CI 流水线（后端测试 + 后台单测构建 + 小程序主包 2MB 红线）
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
python -m app.scripts.expire_orders --apply --watch                  # 超时未支付自动关单并释放库存
python -m app.scripts.consumer_maintenance --watch --interval 60     # 微信订阅消息派发 & 过期会话/验证码清理
python -m app.scripts.sync_wechat_shop --watch                       # 微信小店订单/售后同步
python -m app.scripts.monitor_wechat_shop --watch                    # 微信小店巡检与告警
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

### 方式二：一键隔离预发布全栈演练（含自建直播流媒体）

通过 Docker Compose 一键拉起全套服务（`postgres`、`redis`、`migrate`、`seed`、`api`、`sync`、`alerts`、`maintenance`、`mediamtx`、`web`）：

```bash
cd infra
PILOT_PORT=18083 docker compose -f compose.wechat-shop-preprod.yaml up -d --build
```

启动后可访问：
- **商家中心 / 平台运营中心**：`http://127.0.0.1:18083/`
  - 本地演练商家账号：`merchant.pilot@example.test` / `Local-Pilot-Preview-2026`
  - 本地演练平台账号：`platform.pilot@example.test` / `Local-Pilot-Preview-2026`
- **本地直播联调**：
  1. 登录商家中心 →「直播带货」→ 新建或打开场次（选择 `自建流媒体（本地 / H5）`）→ 点击「开始场次」；
  2. 在「直播中控台」点击**「浏览器摄像头开播」**，或复制 OBS 推流码，或运行测试推流脚本：
     ```bash
     ./infra/scripts/push-demo-live-stream.sh 'rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>'
     ```
  3. 在消费者 H5 端进入「本地直播」即可观看真实低延迟画面、发送实时弹幕、领取主播推送的优惠券并通过「正在讲解」浮卡 / 小黄车下单。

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
| [docs/live-dual-mode.md](docs/live-dual-mode.md) | 双模式直播（MediaMTX / 云 CDN / 微信视频号）架构、WebSocket 协议与联调指南 |
| [docs/wechat-live.md](docs/wechat-live.md) | 微信视频号直播入口与微信小店商品绑定说明 |
| [docs/wechat-shop-preprod.md](docs/wechat-shop-preprod.md) | 隔离预发布全栈演练与验收指南 |
| [docs/wechat-shop-real-acceptance.md](docs/wechat-shop-real-acceptance.md) | 真实微信小店试运营接入与验收清单 |
| [docs/miniapp-external-channel-readiness.md](docs/miniapp-external-channel-readiness.md) | 小程序正式上线外部通道就绪检查（微信登录、支付、发货、订阅消息、短信、物流） |
| [docs/api-v1.md](docs/api-v1.md) | 核心 API v1 设计说明 |
| [docs/order-expiry-worker.md](docs/order-expiry-worker.md) | 订单超时关闭与库存释放 Worker 说明 |
| [docs/phase6b-wechat-pay-fulfillment.md](docs/phase6b-wechat-pay-fulfillment.md) | 微信支付 v3 回调、履约与幂等设计 |
| [docs/phase7-platform-operations-analytics.md](docs/phase7-platform-operations-analytics.md) | 平台运营数据分析与风控看板说明 |
| [AGENTS.md](AGENTS.md) | 仓库多模型协作与验收规范 |

---

## 安全与上线约束

- **默认 Fail-Closed**：微信登录、微信支付/退款、发货上报、订阅消息、短信与物流查询在未配置完整正式凭据与公网 HTTPS 回调地址前均自动拒绝放行，避免误发生产请求。
- **严格隔离机密**：`.env`、`.env.*`（`.env.example` 除外）、`backend/.private/`、微信支付私钥及真实订单数据均已纳入 `.gitignore`，严禁提交至版本库。
- **正式发版前必检**：在 `apps/miniapp/src/manifest.json` 填入真实 `mp-weixin.appid`，关闭 `VITE_STOREFRONT_PREVIEW` 与 `VITE_STOREFRONT_TEST_LOGIN`，并按 [miniapp-external-channel-readiness.md](docs/miniapp-external-channel-readiness.md) 完成外部通道逐项配置。
