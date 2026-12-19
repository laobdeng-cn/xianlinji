# 自戎贡耕 · 云端正式上线操作手册

本手册面向将「自戎贡耕」从本地/公网演示环境部署至正式云服务器的完整上线流程，配套以下生产级资产：

- 生产编排：[infra/compose.prod.yaml](../infra/compose.prod.yaml)
- 自动 HTTPS 反代：[infra/Caddyfile.prod](../infra/Caddyfile.prod)
- 环境变量模板：[infra/.env.prod.example](../infra/.env.prod.example)
- 消费端 H5 生产镜像：[apps/miniapp/Dockerfile.prod](../apps/miniapp/Dockerfile.prod) + [apps/miniapp/prod.nginx.conf](../apps/miniapp/prod.nginx.conf)
- 上线预检与探活脚本：[infra/scripts/prod-preflight.sh](../infra/scripts/prod-preflight.sh)
- 数据库自动备份脚本：[infra/scripts/prod-backup.sh](../infra/scripts/prod-backup.sh)

---

## 一、上线前资源清单

### 1. 服务器与网络要求
- **云服务器**：阿里云 ECS / 腾讯云 CVM（Ubuntu 22.04/24.04 LTS，建议 **2 核 4G、40GB SSD** 起步；高并发直播可升级 4 核 8G）
- **运行环境**：Docker Engine 26+ 与 Docker Compose v2（`docker compose version`）
- **公网端口放行（安全组 / 防火墙）**：
  - 必开：`80/tcp`（HTTP 自动跳转 HTTPS 与 Let's Encrypt 验证）、`443/tcp`、`443/udp`（HTTPS / HTTP3）
  - 可选：`1935/tcp`（仅当使用 `--profile self-hosted-live` 自建 MediaMTX 推流时开启；正式上线推荐使用阿里云/腾讯云直播 CDN，无需开放 1935）
  - **严禁公网暴露**：`5432`（PostgreSQL）、`6379`（Redis）、`8000`（FastAPI）——在 `compose.prod.yaml` 中已全部处于内部隔离网络 `data`

### 2. 域名与 DNS 解析（需完成 ICP 备案）
| 子域名 | 用途 | 暴露接口范围 |
| --- | --- | --- |
| `shop.your-domain.com` | 消费端 H5、微信小程序 API、微信支付/退款回调 | 仅公开消费端接口、直播 WebSocket、支付回调；**强拦截 `/api/v1/platform/*`、`/api/v1/merchant/*`、`/docs`** |
| `admin.your-domain.com` | 商家工作台 & 平台运营中心（Web 管理端） | 完整管理端与商家端 API；拦截 `/docs` 与 `/openapi.json` |
| `cdn.your-domain.com`（推荐） | 云对象存储（OSS / COS / R2）商品图与首页 Banner 加速域名 | 静态图片 HTTPS CDN |

请提前将 `shop.` 与 `admin.` 的 DNS `A` 记录指向云服务器公网 IP，确保 `ping shop.your-domain.com` 已生效再启动 Caddy 签发证书。

---

## 二、准备生产环境配置与密钥

```bash
# 1. 拉取代码到服务器
git clone <你的仓库地址> /opt/zironggonggeng
cd /opt/zironggonggeng

# 2. 复制并锁紧生产环境文件权限（严禁提交 Git）
cp infra/.env.prod.example infra/.env.prod
chmod 600 infra/.env.prod

# 3. 提前准备微信支付密钥目录（未启用支付前也建议建好空目录）
mkdir -p backend/.private/prod-keys
chmod 700 backend/.private/prod-keys
```

生成随机强密钥并写入 `infra/.env.prod`：

```bash
# 生成 PostgreSQL 强密码
openssl rand -hex 24

# 生成 JWT 签名密钥（至少 32 字符）
openssl rand -hex 32

# 生成直播推流鉴权 Webhook 密钥
openssl rand -hex 24
```

### 对照平台端「上线就绪自检」逐项补齐 6 项外部能力

登录平台端 `/platform-storefront` → **「生产上线就绪自检」** 可实时查看全站 8 项生产状态，下表对应 6 项外部生产凭据的配置方法：

| 自检项 | 必填环境变量 | 配置要点 |
| --- | --- | --- |
| **1. 云对象存储（OSS / COS / R2 + CDN）** | `MEDIA_STORAGE_BACKEND=s3`<br>`MEDIA_S3_ENDPOINT`<br>`MEDIA_S3_BUCKET`<br>`MEDIA_S3_REGION`<br>`MEDIA_S3_ACCESS_KEY`<br>`MEDIA_S3_SECRET_KEY`<br>`MEDIA_PUBLIC_BASE_URL` | 阿里云 OSS 示例：`MEDIA_S3_ENDPOINT=https://oss-cn-chengdu.aliyuncs.com`，腾讯云 COS 示例：`https://cos.ap-chengdu.myqcloud.com`。建议创建仅具备该 Bucket 读写权限的子账号 RAM/CAM 密钥，并绑定 HTTPS CDN 域名作为 `MEDIA_PUBLIC_BASE_URL`。 |
| **2. 微信小程序正式登录** | `WECHAT_APPID`<br>`WECHAT_APPSECRET` | 仅放服务端 `.env.prod`，严禁将 `AppSecret` 写进小程序前端。同时在微信公众平台 → 开发管理 → 服务器域名添加：<br>• `request` 合法域名：`https://shop.your-domain.com`<br>• `socket` 合法域名：`wss://shop.your-domain.com`<br>• `downloadFile` 合法域名：`https://cdn.your-domain.com`、`https://shop.your-domain.com` |
| **3. 微信支付 v3 + 退款回调** | `WECHAT_PAY_ENABLED=true`<br>`WECHAT_PAY_MCHID`<br>`WECHAT_PAY_MERCHANT_SERIAL`<br>`WECHAT_PAY_PUBLIC_KEY_ID`<br>`WECHAT_PAY_APIV3_KEY`（32字节）<br>`WECHAT_PAY_NOTIFY_URL`<br>`WECHAT_PAY_REFUND_NOTIFY_URL` | 将微信商户平台下载的 `apiclient_key.pem` 与 `wechatpay_public_key.pem` 上传到服务器 `backend/.private/prod-keys/` 并执行 `chmod 600 backend/.private/prod-keys/*.pem`（容器内自动只读挂载到 `/run/wechat-pay/`）。**未拿到正式直连商户号前保持 `WECHAT_PAY_ENABLED=false`**。 |
| **4. 短信验证码网关** | `CONSUMER_SMS_GATEWAY_URL`<br>`CONSUMER_SMS_GATEWAY_TOKEN` | 对接阿里云/腾讯云短信中转网关，接收 `POST JSON {phone, code, purpose, reference, expires_in}` 与 `Authorization: Bearer <token>`。 |
| **5. 全国冷链物流轨迹查询** | `CARRIER_TRACKING_URL`<br>`CARRIER_TRACKING_TOKEN` | 对接快递100/快递鸟等中转服务，接收 `POST JSON {carrier, tracking_number}`。未配置时自动降级为商家手工发货记录展示。 |
| **6. 双模式直播推拉流** | `LIVE_RTMP_PUBLISH_BASE`<br>`LIVE_HLS_PUBLIC_BASE`<br>`LIVE_MEDIA_WEBHOOK_SECRET` | **推荐云直播 CDN**：在阿里云/腾讯云直播配置推流域名与 HTTPS 播放域名后直接填入，无需改动任何业务代码。<br>**备选方案 A**：使用微信视频号直播（在商家后台直播场次填写视频号入口，详见 [docs/wechat-live.md](wechat-live.md)）。<br>**备选方案 B**：小规模私域自建推流，启动时追加 `--profile self-hosted-live` 并放行 `1935/tcp`。 |

---

## 三、执行离线预检并一键启动

```bash
# 1. 上线前强制配置核验（存在红线问题会自动阻断退出）
bash infra/scripts/prod-preflight.sh infra/.env.prod

# 2. 构建并启动完整生产栈（自动执行数据库 0071 迁移 + 签发 HTTPS 证书）
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml up -d --build

# 3. 查看所有容器健康状态
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml ps
```

> 如需启用自建 MediaMTX 直播或微信小店同步 Worker，在启动命令上按需追加：
> 若使用自建流媒体，启动时追加 `--profile self-hosted-live`。

---

## 四、首次初始化平台账号与私域创始邀请码

1. **创建生产平台管理员账号**（交互式输入邮箱和 12 位以上密码，不留命令行历史）：
   ```bash
   docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml \
     exec -it api python -m app.scripts.setup_platform_admin --apply
   ```
2. **执行幂等开服初始化**（自动预置默认商品分类、储值卡档位与首批私域创始邀请码，不含任何演示脏数据）：
   ```bash
   # 先预演确认变更
   docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml \
     exec api python -m app.scripts.bootstrap_production --founder-code ZRGG2026 --founder-quota 50
   # 确认无误后加 --apply 正式写入
   docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml \
     exec api python -m app.scripts.bootstrap_production --apply --founder-code ZRGG2026 --founder-quota 50
   ```
3. **登录平台运营中心**：浏览器访问 `https://admin.your-domain.com/platform-review`（或 `/platform-storefront`）。
3. **发放首批私域创始邀请码**：进入左侧 **「私域会员与邀请」**（`/platform-membership`），签发创始渠道邀请码（例如 `ZRGG2026`，配置可用次数、新人积分与无门槛礼券）。
4. **配置首页活动轮播与热搜词**：进入 **「首页运营与自检」**（`/platform-storefront`），上传首期应季农产 Banner 头图、配置热搜标签，并点击 **「生产上线就绪自检」** 确认关键项全部为绿色就绪。

---

## 五、微信小程序正式版构建与提审

在本地开发机执行：

1. 打开 `apps/miniapp/src/manifest.json`，将 `mp-weixin.appid` 替换为正式微信小程序 `AppID`。
2. 指向正式消费端 HTTPS 域名编译微信小程序产物（严禁开启 `VITE_STOREFRONT_PREVIEW` 与 `VITE_STOREFRONT_TEST_LOGIN`）：
   ```bash
   cd apps/miniapp
   VITE_API_BASE_URL=https://shop.your-domain.com \
   VITE_STOREFRONT_PREVIEW=0 \
   VITE_STOREFRONT_TEST_LOGIN=0 \
   npm run build:mp-weixin
   ```
3. 使用微信开发者工具打开 `apps/miniapp/dist/build/mp-weixin`，勾选「校验合法域名」，完成真机体验版验证后提交微信审核发布。

---

## 六、上线后验收、每日备份与版本升级

### 1. 一键线上探活与网关隔离验证
```bash
bash infra/scripts/prod-preflight.sh infra/.env.prod --live
```
脚本会自动验证：
- `https://shop.your-domain.com/health/dependencies`（PostgreSQL + Redis 健康）
- `https://shop.your-domain.com/api/v1/storefront/home-config`（首页 CMS 正常返回）
- `https://shop.your-domain.com/api/v1/platform/readiness`、`/api/v1/merchant/me`、`/docs` 严格返回 `HTTP 403`
- `https://admin.your-domain.com/platform-storefront` 返回 `HTTP 200`
- 如已开启支付，验证 `/api/v1/payments/wechat/notify` 路由可达（GET 返回 `405`）

### 2. 配置每日数据库自动备份（推荐必做）
```bash
# 先手动验证一次备份
bash infra/scripts/prod-backup.sh

# 写入每日凌晨 03:30 定时备份（默认保留 14 天）
(crontab -l 2>/dev/null; echo "30 3 * * * cd /opt/zironggonggeng && bash infra/scripts/prod-backup.sh >> /var/log/zironggonggeng-backup.log 2>&1") | crontab -
```

### 3. 日常版本滚动升级与回滚
```bash
# 升级前先备份一次数据库
bash infra/scripts/prod-backup.sh

# 拉取新版本代码并平滑重建（migrate 容器会自动执行新迁移）
git pull origin main
docker compose --env-file infra/.env.prod -f infra/compose.prod.yaml up -d --build

# 如需回滚代码，切回上一 Git Tag 后重新 up -d --build；如涉及数据库回退，请先从备份恢复
```
