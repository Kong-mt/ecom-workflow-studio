# Social Marketing Auto-Pilot

> 一张产品图 → 多张场景图 → 多平台帖子草稿 → 自动发布

面向独立站 / 小品牌的 Pinterest、Instagram 自动化营销工具。
当前版本：**Week 1 MVP** —— 端到端跑通，半自动（生成 + 人工审核）。

---

## ✨ 功能

- 上传一张产品图，自动从资料库取 K 张同类场景作为参考
- Gemini 2.5 Flash Image 完成 "产品 + 场景参考 → 真实场景图" 合成
- OpenAI 看图直接起 caption + hashtags + alt_text
- 多张服装棚拍参考图 + 模特图 → 多轮换装生成、OpenAI 验收、输出最佳商品图
- Streamlit 一页面预览、对比、生成多版本

正在做：自建抓取资料库、IG/Pinterest 直接发布、多账号矩阵、A/B、回流打分。

---

## 🚀 快速开始

需要：Python 3.10+、OpenAI API key；Gemini key 仅在切 Gemini 图像生成时需要。

```bash
# 1. 配置
cp .env.example .env
# 填入 OPENAI_API_KEY

# 2. 准备资料库（按类别放图）
mkdir -p data/seed_scenes/{kitchen,outdoor,minimal_desk,bedroom,cafe}
# ... 把参考图放进去，每类 ≥5 张 ...
python scripts/seed_library.py

# 3. 一键跑起来（API + UI）
bash scripts/run_dev.sh
# Streamlit: http://localhost:8501
# API:       http://localhost:8000/docs
```

或分开起：

```bash
uvicorn apps.api.main:app --reload --port 8000
streamlit run apps/web/streamlit_app.py
```

---

## 🧱 架构

```
                ┌─────────────────────┐
                │  Streamlit UI       │
                └──────────┬──────────┘
                           │ REST
                ┌──────────▼──────────┐
                │  FastAPI            │
                └──┬───┬───┬───┬──────┘
                   │   │   │   │
   ┌───────────────┘   │   │   └────────────────┐
   │                   │   │                    │
┌──▼──────┐    ┌──────▼┐ ┌▼──────┐      ┌──────▼──────┐
│ ① 资料库 │    │② 场景  │ │③ 文案  │      │④ 发布器       │
│  RAG    │    │ 生成器 │ │ 生成器 │      │ IG / Pinterest│
└──┬──────┘    └────────┘ └───────┘      └──────────────┘
   │ 离线
┌──▼──────────────┐
│ ⑤ 抓取 worker    │ Pinterest / IG → CLIP embedding → VLM 自动打标
└─────────────────┘
```

每个数字模块独立可替换。详见 `.claude/skills/social-marketing/SKILL.md`。

---

## 🗺️ 路线图

### ✅ Phase 0 / Week 1 — 端到端骨架（当前）
- [x] FastAPI + Streamlit
- [x] 手工 seed 资料库（按类别）
- [x] OpenAI gpt-image-1 场景合成（Gemini 2.5 Flash Image 可一键切换）
- [x] OpenAI 文案 + hashtag
- [x] 服装换装图生成（OpenAI / Gemini 生成，OpenAI GPT-5.5 评审）
- [ ] 用户填充 ≥5 个类目 ×5 张参考图
- [ ] 跑通至少 3 个真实产品的端到端 demo

### 🛠 Phase 1 / Week 2 — 持久化 + 真实发布
- [ ] Postgres + pgvector，CLIP embedding 替换类别检索
- [ ] Celery + Redis 异步队列（生成耗时 10–30s）
- [ ] Instagram Graph API：OAuth 绑定 + 单图 / 轮播发布
- [ ] Pinterest API v5：OAuth 绑定 + Pin 发布
- [ ] 草稿 / 待审 / 已发布状态管理

### 🕸 Phase 2 / Week 3 — 自建资料库
- [ ] Pinterest 抓取 worker（独立部署、独立账号）
- [ ] VLM（Qwen-VL / Claude）自动多维打标：场景类型 / 光线 / 色调 / 构图
- [ ] 增量抓取 + 图像去重
- [ ] 资料库管理 UI（标签编辑、删除、分组）

### 📈 Phase 3 / Week 4+ — 增长引擎
- [ ] 多账号矩阵 + 节奏调度
- [ ] A/B 多版本生成 + 自动择优
- [ ] 回流数据（赞 / 收藏 / CTR）→ 素材打分 → 反哺检索权重
- [ ] 用户私有风格预设
- [ ] 成本与速率限额管理（生成预算、API quota）

### 🔭 Phase 4+ — 可能方向
- [ ] 视频 / Reels 自动剪辑
- [ ] Shopify / WooCommerce 产品库直连
- [ ] LangFuse / Helicone 可观测性
- [ ] 出海多语言文案（按市场）

---

## 🧰 技术栈

| 层 | 当前 | 计划 |
|---|---|---|
| Web | Streamlit | Next.js（用户多了再换） |
| API | FastAPI | — |
| 队列 | 无（同步） | Celery + Redis |
| DB | 无（JSON manifest） | Postgres + pgvector |
| 存储 | 本地文件 | S3 / Cloudflare R2 |
| 图像生成 | **OpenAI gpt-image-1**（默认） · Gemini 2.5 Flash Image（备选） · 服装换装 `gpt-image-2` | + Flux Kontext / SDXL+IP-Adapter，provider 切换 |
| 文案 | OpenAI GPT-5.5 (vision) | + Gemini 文案 A/B |
| 发布 | — | IG Graph API · Pinterest API v5 |

---

## 📁 目录

```
social/
├── apps/
│   ├── api/            FastAPI 入口
│   └── web/            Streamlit UI
├── packages/
│   ├── shared/         配置 / 存储
│   ├── asset_library/  ① 资料库检索
│   ├── scene_gen/      ② 场景图生成
│   ├── caption_gen/    ③ 文案生成
│   └── tryon/          ④ 服装换装生成 + 多模型验收
├── workers/            ⑤ 抓取（Phase 2 起）
├── scripts/            seed_library.py / run_dev.sh
├── data/
│   ├── seed_scenes/    手工资料库（按类别）
│   ├── uploads/        用户上传
│   └── generated/      生成结果
└── .claude/skills/     给 LLM 协作者的项目向导
```

---

## 🧥 服装换装

Streamlit 的「服装换装」tab 接收一张或多张服装棚拍参考图、模特图和可选姿势参考图。后端会启动内存 job，执行 OpenAI 服装真值分析、best-of-N 换装生成、OpenAI GPT-5.5 多维评审和缺陷驱动重试；完成后返回通过验收的候选，或轮次耗尽时返回历史最佳。

离线验证不耗 key：

```bash
python scripts/tryon_smoke.py
```

---

## 🤝 二次开发

修改任何模块前先看：

- `.claude/skills/social-marketing/SKILL.md` — 模块边界 / 替换约束 / 常见问题
- 每个 `packages/<module>/base.py` — Provider 接口契约

---

## ⚠️ 合规

- Instagram Graph API 需 Business / Creator 账号 + 关联 Facebook Page，部分权限需 App Review。第一天就申请。
- Pinterest API v5 需 OAuth；商业用途阅读 Developer ToS。
- 抓取 worker（Phase 2）有 ToS 风险，必须使用独立账号、隔离部署，主业务不混用 IP / cookie。
