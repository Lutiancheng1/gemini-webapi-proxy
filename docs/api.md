# OpenAI 兼容 API

Base：`http://localhost:4982`（OpenAI 客户端通常配置 `http://localhost:4982/openai/v1` 或 `http://localhost:4982/openai`）

鉴权：默认不校验 `Authorization`；配置 `GOP_API_KEY` 后要求 `Authorization: Bearer <GOP_API_KEY>`。

## 端点

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 存活检查 |
| GET | `/ready` | 就绪检查（触发/验证 Gemini 客户端初始化） |
| GET | `/admin/ui` | 内置零 CDN Web 管理台与多模态 Playground（`/` 自动跳转） |
| GET | `/openai/v1/models` | 动态发现的 Gemini 4 模型 + 兼容出图别名 + 5 个虚拟工具模型 |
| POST | `/openai/v1/chat/completions` | 对话补全（SSE 流式/非流式、`reasoning_effort`、多模态文件附件、`chat_id` 续接、Search/Canvas/Deep Research） |
| POST | `/openai/v1/images/generations` | 文生图 / 参考图生图（`size`/`aspect_ratio`、`output_format="gif"`，强制返回 `b64_json`） |
| POST | `/openai/v1/images/edits` | 图生图 / 改图（支持 `multipart/form-data` 上传与 JSON `image` URL/data URL） |
| POST / GET / DELETE | `/openai/v1/videos` · `/{id}` · `/{id}/content` | Veo 文生视频 / 图生视频（`16:9`/`9:16`、`video`/`gif`，支持慢任务轮询恢复与 1053 切号） |
| POST / GET / DELETE | `/openai/v1/audio/music` · `/{id}` · `/{id}/content` | Lyria AI 音乐生成（别名 `POST /openai/v1/music/generations`，支持 `duration`/`vocals`/`genre`，输出 MP3/MP4） |
| POST / GET / DELETE | `/openai/v1/research` · `/{id}` · `/{id}/confirm` | Deep Research 深度研究（生成计划、确认执行、轮询获取带引用完整报告） |
| GET / DELETE | `/openai/v1/chats` · `/{cid}` | 列出、读取或删除 Gemini 服务端会话 |
| GET / POST / PATCH / DELETE | `/openai/v1/skills` · `/{skill_id}` | 管理自定义 Gemini Skills (Gems)，支持部分字段 `PATCH` 更新 |
| GET / POST / PATCH / DELETE | `/admin/accounts` · `/{id}` · `/{id}/probe` | 多账号 Cookie 池 CRUD、状态探测与熔断冷却重置 |
| POST | `/admin/cookies` | 无重启热更新完整 Cookie Header 与 `auth_user`（可选持久化到 `data/runtime.env`） |
| GET | `/admin/usage` | 查询账号状态、风控状态、额度信息、活跃模型与账号池摘要 |
| POST | `/admin/probe-models` | 重新探测并刷新模型注册表 |

## 对话示例（非流式）

```bash
curl -sS -X POST http://localhost:4982/openai/v1/chat/completions \
  -H "Authorization: Bearer test" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-hydrogen",
    "messages": [{"role": "user", "content": "Reply with exactly: pong"}],
    "stream": false
  }'
```

旧客户端继续传 `gemini-3-flash` / `gemini-3-pro` 也会自动路由到对应的 Gemini 4 后端（`gemini-hydrogen` / `gemini-neon`）。

## 流式对话示例（SSE）

```bash
curl -sS -N -X POST http://localhost:4982/openai/v1/chat/completions \
  -H "Authorization: Bearer test" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-neon",
    "reasoning_effort": "medium",
    "messages": [{"role": "user", "content": "Explain WebChannel in one sentence."}],
    "stream": true
  }'
```

当模型产生思考过程时，流式事件通过 `delta.reasoning_content` 输出，非流式通过 `message.reasoning_content` 输出。可通过 `extra_body.temporary=true` 启用无痕会话。

## 生图示例

```bash
curl -sS -m 300 -X POST http://localhost:4982/openai/v1/images/generations \
  -H "Authorization: Bearer test" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "gemini-2.5-flash-image",
    "prompt": "a simple red apple on white background",
    "n": 1,
    "size": "1792x1024"
  }'
```

`size`（如 `1024x1024`、`1792x1024`、`1024x1792`、`1024x768`、`768x1024`）或显式 `aspect_ratio` 会自动映射为 Gemini 原生比例（`1:1`、`16:9`、`9:16`、`4:3`、`3:4`）。响应 `data[0].b64_json` 为 PNG/JPEG base64，`url` 字段不会下发。

## 改图（Image Edits）示例

```bash
curl -sS -m 300 -X POST http://localhost:4982/openai/v1/images/edits \
  -F "model=gemini-auto" \
  -F "prompt=Change the red apple to emerald green glass" \
  -F "image=@apple.png"
```

## Veo 视频生成示例

```bash
# 1. 提交异步任务（支持传 image 做图生视频，format 可选 video / gif）
curl -sS -X POST http://localhost:4982/openai/v1/videos \
  -H "Content-Type: application/json" \
  -d '{"prompt":"A slow cinematic pan over a Kyoto zen garden","aspect_ratio":"16:9","format":"video","wait":false}'

# 2. 轮询进度 & 下载 MP4
curl -sS http://localhost:4982/openai/v1/videos/<video_id>
curl -sS -o out.mp4 http://localhost:4982/openai/v1/videos/<video_id>/content
```

## Lyria 音乐生成示例

```bash
curl -sS -X POST http://localhost:4982/openai/v1/audio/music \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Calm lo-fi piano beat with warm vinyl crackle","duration":"short","vocals":"instrumental","wait":false}'

curl -sS -o out.mp3 http://localhost:4982/openai/v1/audio/music/<job_id>/content
```

## Deep Research 示例

```bash
# 方式 A：异步任务（先生成计划，再确认执行）
curl -sS -X POST http://localhost:4982/openai/v1/research \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Compare SQLite WAL mode vs DuckDB in 2026","auto_confirm":false,"wait":true}'

curl -sS -X POST http://localhost:4982/openai/v1/research/<job_id>/confirm \
  -H "Content-Type: application/json" -d '{"wait":false}'

# 方式 B：在任意 OpenAI 聊天客户端直接选择虚拟模型 gemini-deep-research
```

## 热更新 Cookie 示例

```bash
curl -sS -X POST http://localhost:4982/admin/cookies \
  -H "Authorization: Bearer test" \
  -H "Content-Type: application/json" \
  -d '{
    "cookies": "__Secure-1PSID=...; __Secure-1PSIDTS=...; SID=...; OSID=...",
    "auth_user": 0,
    "persist": true
  }'
```

接口会先使用新 Cookie 初始化并校验客户端，成功后再热切换线上连接，避免无效 Cookie 中断现有服务。

## 错误响应

所有错误均遵循 OpenAI 风格：

```json
{"error": {"message": "...", "type": "api_error"}}
```

| HTTP | 含义 | 触发条件 |
|------|------|----------|
| 400 | 客户端错误 | 无效模型名、缺少 `__Secure-1PSID`、或服务端显式禁用 `GOP_ENABLE_STREAM=false` |
| 401 | Cookie 失效 | 重新获取完整 Cookie Header 并通过 `POST /admin/cookies` 更新，或重启同步 |
| 403 | 上游拒绝 | Gemini Web 返回策略/地区/权限限制文案（如 "I cannot fulfill…"、"image creation may not be available in your location"） |
| 429 | 限流或额度耗尽 | 触发上游 `UsageLimitExceededError`（附带恢复时间）或 `TemporarilyBlockedError` |
| 500 | 内部错误 | 兜底异常 |
| 502 | 出图下载失败 | 所有图片下载通道全部失败 |
| 504 | 超时 | 默认 `GOP_CHAT_TIMEOUT=180s` / `GOP_IMAGE_TIMEOUT=300s` |

## 参考图

请求体可增加 OpenAI 扩展字段 `image`（字符串或字符串数组），值为 `data:image/png;base64,...` 或 http(s) URL。

## 出图流水线（内部）

```
POST /openai/v1/images/generations
  -> WebAPIClient.generate_content (tool="image", image_options, 可选参考图)
  -> 下载链：library-save (域名隔离 Cookie) -> httpx-rpc -> httpx-preview -> playwright-rpc -> playwright-preview
  -> b64_json 返回
```

媒体下载阶段会使用只读过滤副本剥离 `OSID` / `__Secure-OSID` / `COMPASS` 等 Gemini 域专用 Cookie，同时保持主客户端 RPC Cookie 完整不被破坏。
