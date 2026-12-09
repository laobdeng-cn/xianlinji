# 双模式直播架构与本地联调指南

鲜邻集直播系统采用**视频源与业务层解耦**的双模式设计：

- **业务层统一**：场次生命周期（草稿 / 预告 / 开播 / 结束）、挂载商品排序、实时「正在讲解」商品卡、直播间专享优惠券推送、实时弹幕/公告/删评/禁言、点赞与在线人数、以及 `&live=<session_id>` 订单归因和报表完全共用一套数据库与 API。
- **视频源按需切换**（场次字段 `stream_mode`）：
  1. `self_hosted`（本地 / 演示 / H5 默认）：本地 Docker 运行 **MediaMTX**，支持 OBS RTMP、浏览器 WebRTC WHIP 摄像头开播、FFmpeg 模拟流推流，观众端通过同源低延迟 HLS（`/live-hls/live/<stream_key>/index.m3u8`）播放。
  2. `cloud_cdn`（正式上线自建/云直播）：直接填写腾讯云直播 CSS / 阿里云直播等标准 CDN 拉流地址（`playback_hls_url` / `playback_flv_url`），前端沉浸式直播间与全部实时互动**零代码改动**。
  3. `wechat_channels`（微信小程序合规上线）：填写视频号 ID（`sph...`），小程序端无缝拉起 `wx.openChannelsLive` / `openChannelsLiveNoticeInfo` 与微信小店 `<store-product>` 商品卡。

---

## 架构与数据流

1. **推流鉴权与状态同步**：
   - 商家后台请求 `GET /api/v1/merchant/live/sessions/{id}/stream-config` 获取 `stream_key` 与 HMAC-SHA256 签名的 `publish_token`；
   - OBS / FFmpeg / 浏览器 WHIP 推流到 MediaMTX 时携带 `?token=<publish_token>`；
   - MediaMTX 调用 `POST /api/v1/internal/live/media-auth` 校验签名与场次状态（已结束或伪造密钥直接返回 `401`）；
   - 流上线/下线触发 `runOnAvailable` / `runOnUnavailable` 回调 `POST /api/v1/internal/live/media-event`，自动更新 `LiveSession.stream_online` 并通过 WebSocket 广播 `stream_state` 给所有观众与商家中控台。
2. **实时互动通道（WebSocket）**：
   - 入口：`WS /api/v1/live/sessions/{session_id}/ws`
   - 服务端广播事件类型：
     - `init`：连接首帧下发完整房间快照（在线人数、点赞数、近期 50 条弹幕、置顶公告、正在讲解商品、当前推送优惠券、推流状态与播放地址）；
     - `viewer_count`：实时在线人数变化；
     - `comment` / `comment_deleted`：消费者弹幕、主播回复/置顶公告及删评；
     - `like`：批量点赞实时增量同步；
     - `featured_product`：主播切换「正在讲解」商品；
     - `coupon_pushed`：主播推送或撤回直播间优惠券浮层；
     - `stream_state` / `session_ended`：推流上下线与场次结束通知。

---

## 本地联调步骤

### 1. 启动含 MediaMTX 的隔离预发布栈

```bash
cd infra
PILOT_PORT=18083 docker compose -f compose.wechat-shop-preprod.yaml up -d --build
```

MediaMTX 默认监听（仅绑定 `127.0.0.1`）：
- RTMP 推流：`rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>`
- 低延迟 HLS 拉流（经 Nginx 反代）：`/live-hls/live/<stream_key>/index.m3u8`
- 浏览器 WebRTC WHIP 推流（经 Nginx 反代）：`/live-rtc/live/<stream_key>/whip?token=<token>`

### 2. 开播与推流（任选一种）

登录商家中心 `http://127.0.0.1:18083/live`，创建或选中场次并点击「开始场次」：

- **方式 A：浏览器摄像头一键开播**
  在中控台点击「浏览器摄像头开播」（基于 WebRTC WHIP，无需安装 OBS）。
- **方式 B：OBS Studio 推流**
  复制中控台的「RTMP 服务器」和「OBS 串流密钥」填入 OBS 推流设置并开始推流。
- **方式 C：FFmpeg 本地模拟流（无人出镜随时验收）**
  ```bash
  # 1) 默认 9:16 彩色动态测试画面 + 提示音
  ./infra/scripts/push-demo-live-stream.sh 'rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>'

  # 2) 循环推本地商品图片或 MP4 视频
  ./infra/scripts/push-demo-live-stream.sh 'rtmp://127.0.0.1:1935/live/<stream_key>?token=<token>' /path/to/demo.mp4
  ```

### 3. 双端联动验收清单

1. 观众端打开 `/pages/live/detail?id=<session_id>`，确认自动进入 9:16 沉浸式直播间并播放低延迟视频流；
2. 商家中控台点击某商品「设为讲解」，确认观众端左下角「正在讲解」浮卡实时切换；
3. 商家中控台选择优惠券点击「推送」，确认观众端弹出专享券浮条且可一键领取；
4. 消费者发弹幕、连点点赞，确认商家中控台实时收到；商家可回复、置顶公告、删除弹幕或禁言观众（被禁言后发弹幕返回 `403`）；
5. 观众从「正在讲解」浮卡或小黄车下单，确认订单正确归因到本场直播。

---

## 正式上线切换方式

- **切换云直播 CDN**：在商家中心将该场次 `推拉流模式` 切换为 `云直播 CDN（正式上线）`，填入云厂商签发的 HTTPS `.m3u8`（可选 `.flv`）地址即可；若希望全站默认指向云直播域名，可在后端环境变量配置 `LIVE_HLS_PUBLIC_BASE`、`LIVE_RTMP_PUBLISH_BASE` 与 `LIVE_MEDIA_WEBHOOK_SECRET`。
- **切换微信视频号**：在商家中心将 `推拉流模式` 切换为 `微信视频号（小程序跳转）`，填入 `sph` 开头的视频号 ID，详见 [docs/wechat-live.md](wechat-live.md)。
- **小程序包体保护**：消费者端 `hls.js` 仅通过 `#ifdef H5` 动态导入，`npm run build:mp-weixin` 不会向微信小程序主包引入任何 HLS 依赖。
