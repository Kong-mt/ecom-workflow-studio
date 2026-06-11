---
name: social-marketing
description: Project orientation for the social-marketing automation tool. Read before editing this repo. Covers the architecture, module boundaries, what is real vs stub, and the rules for extending each subsystem (asset library, scene generation, caption generation, publishing).
---

# social-marketing — 项目向导

一句话：**输入一张产品图 → 自动生成多张场景图 → 自动起 IG / Pinterest 帖子草稿 → 自动发布**。

当前阶段：**Week 1 MVP**（端到端跑通，半自动；发布模块尚未实现）。

---

## 1. 架构（保持稳定的模块边界）

```
apps/api          FastAPI HTTP 入口
apps/web          Streamlit UI
packages/
  shared/         配置、存储 helper
  asset_library/  ① 资料库检索（当前：类别随机；目标：CLIP 向量）
  scene_gen/      ② 场景图生成（当前：Gemini 2.5 Flash Image）
  caption_gen/    ③ 文案生成（当前：OpenAI）
  tryon/          ④ 服装换装生成 + 多模型验收
  publisher/      ⑤ IG / Pinterest 发布（Week 2 实现，目录暂未创建）
workers/scraper/  ⑤ 抓取 worker（Week 3 实现）
data/seed_scenes/ 手工资料库（按类别目录组织）
data/uploads/     用户上传产品图
data/generated/   模型生成的场景图
data/tryon/       换装候选图与最终图
scripts/          一次性脚本（seed manifest、dev runner）
```

**铁律**：每个 `packages/<module>` 通过抽象基类（`base.py`）对外暴露接口。换 provider 必须只动 provider 文件，不动调用方。

---

## 2. 当前实现与替换路线

| 模块 | 现在用什么 | 接口在哪 | 升级方向 |
|---|---|---|---|
| 资料库检索 | `retriever.pick_references` 类别 + 随机抽样 | `packages/asset_library/retriever.py` | Week 2：CLIP embedding + pgvector，**保持函数签名** |
| 场景生成 | `OpenAISceneGen` 调 `gpt-image-1`（默认）/ `GeminiSceneGen` / **chatgpt2api**（默认走原生 `ChatGPTWebSceneGen` 直连 chatgpt.com，仅需 sessionToken；无 token 时回退 relay） | `packages/scene_gen/base.py` + `packages/scene_gen/__init__.py`（factory） | 加 Flux Kontext / SDXL+IP-Adapter provider，在 `__init__.py` 工厂里注册即可 |
| 文案生成 | `OpenAICaptionGen` 调 GPT-5.5（vision） | `packages/caption_gen/base.py` | Claude provider 保留为可选；默认路径不依赖 Anthropic |
| 服装换装 | `OpenAITryOnGenerator` / `GeminiTryOnGenerator` 生成，`OpenAIGarmentAnalyst` + `OpenAICritic` 验收 | `packages/tryon/base.py` + `packages/tryon/__init__.py`（factory） | 加新生成 provider 只新增 provider 文件并注册工厂；pipeline/API/UI 不改业务逻辑 |
| 发布 | **未实现** | 计划 `packages/publisher/{instagram,pinterest}.py` | Week 2 接 IG Graph API + Pinterest API v5 |
| 资料抓取 | **未实现** | 计划 `workers/scraper/` | Week 3，独立部署，与主服务网络隔离 |

---

## 3. 数据流（一次完整请求）

```
Streamlit UI
   │ POST /generate-scenes (multipart: product image)
   ▼
FastAPI
   │ 1. save upload → data/uploads/
   │ 2. asset_library.pick_references(category, k=3)
   │ 3. scene_gen.generate(product, refs, n) → list[PIL.Image]
   │ 4. save → data/generated/
   ▼ 返回 scene_paths
Streamlit 显示生成图，用户点 "为图 N 写文案"
   │ POST /draft-caption (multipart: scene image)
   ▼
caption_gen.draft → {caption, hashtags, alt_text}
```

服装换装请求：

```
Streamlit「服装换装」
   │ POST /tryon (multipart: garment repeated 1+ times, model, pose_reference?)
   ▼
FastAPI
   │ 1. save upload → data/uploads/
   │ 2. packages.tryon.service.start_tryon_job() 启动内存后台线程
   ▼ 立即返回 {job_id}
Streamlit 轮询 GET /tryon/jobs/{job_id}
   ▼
tryon.pipeline.run_tryon:
   OpenAI analyze garment references → generate best-of-N → OpenAI GPT-5.5 critique → merge gates → retry or accept
   │ candidate images saved by service only → data/tryon/
```

---

## 4. 修改时的约束

- **不要在 API 层做业务逻辑**。`apps/api/main.py` 只做参数解析、错误转 HTTP、调用 packages。
- **不要在 provider 里做存储**。Provider 只接收 PIL Image、返回 PIL Image / dict。落盘由 `packages/shared/storage.py` 负责。
- **配置只走 `packages/shared/config.py` 的 `settings`**。不要在业务代码里读 `os.environ`。
- **换装 pipeline 保持纯编排**。`packages/tryon/pipeline.py` 不读写文件、不读 env、不构造 HTTP response；只通过 `on_event` 上报进度。
- **新增 scene-gen provider**：① 在 `packages/scene_gen/` 新增 `xxx_provider.py` 实现 `SceneGenProvider`；② 在 `packages/scene_gen/__init__.py` 的 `build_scene_gen()` 注册分支；③ 在 `Settings.scene_gen_provider` 的 Literal 里加新值。**不要**改 `apps/api/main.py`。
- **切换 provider** 有两种方式：
  - 全局默认：改 `.env` 的 `SCENE_GEN_PROVIDER=openai|gemini`
  - 单次请求：`POST /generate-scenes` 带 `provider=` / `model=` 表单字段；前端 sidebar 已暴露下拉
- **新增模型选项**：在 `apps/api/main.py:SCENE_GEN_REGISTRY` 的 `models` 列表里加 ID 即可，前端自动渲染。
- **资料库 endpoints**：`GET /library` 列全表（含 url）；`POST /library/upload`（form: image, category）追加一张并更新 manifest。`POST /generate-scenes` 可传 `reference_paths=...&reference_paths=...` 指定具体参考图，**不传则按 category 随机抽 3 张**。
- **不要把 `data/seed_scenes/manifest.json` 提交到 git**（已在 `.gitignore`）；它由 `scripts/seed_library.py` 重建。
- **图像格式**：内部统一 PIL Image (RGB)。落盘默认 PNG，落 JPEG 时 quality=92。

---

## 5. 常用命令

```bash
# 一次性安装 + 跑起来（前端后端一起）
bash scripts/run_dev.sh

# 仅起后端
uvicorn apps.api.main:app --reload --port 8000

# 仅起前端
streamlit run apps/web/streamlit_app.py

# 重建资料库 manifest（修改 seed_scenes 后必跑）
python scripts/seed_library.py

# 健康检查
curl http://127.0.0.1:8000/health

# 换装离线 smoke（不耗 key）
python scripts/tryon_smoke.py
```

---

## 6. 未跑通时常见问题

- **"Asset library is empty"**：`data/seed_scenes/<category>/` 下没图，或没跑 `seed_library.py`。
- **`OPENAI_API_KEY is not set`** / **`GEMINI_API_KEY is not set`**：复制 `.env.example` 为 `.env` 并填对应 provider 的 key。
- **Streamlit 显示 "连不上 API"**：API 未启动；`run_dev.sh` 应该会拉起，单独启动时确认 `:8000` 在监听。
- **OpenAI 报 model not found**：`gpt-image-2` 可能未对你的账号开放；改 `.env` 的 `OPENAI_IMAGE_MODEL=gpt-image-1` 即可。
- **chatgpt2api 路径（现已内置直连，免部署）**：在 sidebar「ChatGPT 网页直连」面板粘贴 `__Secure-next-auth.session-token` 即可，本项目用 `packages/scene_gen/chatgpt_web.py:ChatGPTWebClient` 直接调 `chatgpt.com/backend-api`（session→access、sentinel PoW、图片上传、对话流解析、下载）。工厂规则：`provider=chatgpt2api` 且 settings 里有 `chatgpt_session_token`/`chatgpt_access_token` → 走原生 `ChatGPTWebSceneGen`/`ChatGPTWebTryOnGenerator`；否则回退到旧 relay（`OpenAISceneGen` + `base_url`）。注意：`chatgpt.com` 有 Cloudflare，必要时还要在面板补 `cf_clearance` + 同源 `User-Agent`；某些模型可能要 Arkose（本客户端不解），届时回退 relay 或换 provider。该路径无法离线验证，ChatGPT 改版可能失效。
- **Gemini 返回空图**：换 prompt 或检查模型名；`gemini-2.5-flash-image` 偶尔会输出纯文字回应。

---

## 7. 不要做的事

- 不要在 Week 1 阶段引入 Postgres / Celery / Docker — 当前 SQLite-less 设计是有意为之，便于快速 demo。
- 不要在 publisher 实现前接生产 IG/Pinterest 账号 — 先在沙盒环境过一遍 OAuth。
- 不要在主服务进程里做爬虫 — 当 Week 3 引入时必须放 `workers/`，独立账号，独立网络。
- 不要随意拓宽返回字段 — 任何新字段先加到 Pydantic response model 并在前端消费。
