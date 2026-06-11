# 亚马逊服装换装图生成 — 架构与实现 Roadmap

> 状态：设计定稿，待实现。本文件是实现蓝图（架构 + 具体代码骨架 + 里程碑），
> 与 `.claude/skills/social-marketing/SKILL.md` 的项目铁律一致。

---

## 0. 目标

输入「服装棚拍图 + 模特图（+可选姿势参考图）」→ 把棚拍服装换装到模特身上、摆指定动作 →
多 Agent 验收 → 输出一张**通过验收**的亚马逊级商品图，并可复用现有 `/draft-caption` 写文案。

核心难点是把下列 7 类生成缺陷压下去（见 §2 映射），手段 =
**结构化真值约束 + 高保真生成参数 + best-of-N + 跨模型多维评审 + 缺陷驱动闭环重试**。

### 已确认决策
| 维度 | 选择 |
|---|---|
| 执行方式 | 内存 Job + 守护线程 + 轮询（实时进度）；不引入 Postgres/Celery/Docker |
| 验收方式 | OpenAI GPT-5.5 视觉评审：多维硬线验收、缺陷反馈闭环 |
| 动作控制 | 预设下拉 + 自由文本 + **可选**第 3 张姿势参考图 |
| 生成模型 | 默认 `gpt-image-2`（按需求）；UI 可切 `gpt-image-1`；chatgpt2api / gemini 备选 |

### 技术前提（已核实）
- `openai==2.36.0` 的 `images.edit` 支持 `input_fidelity` / `quality` / `size` / `n`
  —— `input_fidelity="high"` + `quality="high"` 是对抗「抹匀/细节丢失」最直接的杠杆。
- 依赖已齐全（openai / google-genai / pillow / fastapi），**无需新增 requirements**。

---

## 1. 问题 → 修复手段映射

| 缺陷 | 修复手段 |
|---|---|
| 抹匀 / 细节丢失 | `must_preserve` 不可变清单 · `input_fidelity=high` · `garment_fidelity` 维度(硬线) · 反抹匀负向词 · 闭环修正 |
| 颜色不一致 | GarmentSpec 带近似 hex · `color_consistency` 维度 · 反馈 |
| 衣服结构错误 | 结构件清单(领/袖/门襟/下摆/版型) · `garment_fidelity` 维度 · 反馈 |
| 纹理错误 | 面料/纹理字段 · `garment_fidelity` 维度 · 反馈 |
| 解剖错误 | `anatomy` 维度(硬线) · best-of-N · 反馈 |
| 动作不自然 | 预设+文本+姿势参考图 · `pose_naturalness` 维度 · 反馈 |
| 强 AI 油腻感 | 反塑料/反磨皮负向指令 · `realism_ai_artifacts` 维度(硬线) · best-of-N · 反馈 |

---

## 2. 总体架构

新增独立模块 `packages/tryon/`，遵守现有铁律：模块经 `base.py` 暴露接口；换 provider 只动 provider 文件 + 工厂；
provider 只收发 PIL/dict、**不落盘**；配置只走 `settings`；API 层只解析+调用、不写业务逻辑。

```
packages/tryon/
  base.py             接口 + dataclass（纯定义，无 IO）
  garment_analyst.py  OpenAIGarmentAnalyst：视觉 → 结构化 GarmentSpec（服装真值契约）
  openai_generator.py OpenAITryOnGenerator：gpt-image-2 images.edit；chatgpt2api 经 base_url 复用
  gemini_generator.py GeminiTryOnGenerator：parity/备选
  critic.py           OpenAICritic(GPT-5.5) / CriticPanel（聚合接口保留）
  prompts.py          生成 prompt 构建 + 反油腻负向指令 + POSE_PRESETS + 缺陷反馈构建
  pipeline.py         run_tryon(...)：纯编排（analyze→best-of-N→双评审→聚合→闭环重试），on_event 回调上报
  service.py          JobStore(内存) + start_tryon_job + get_job_state：守护线程跑 pipeline、候选落盘、事件序列化
  __init__.py         工厂 build_garment_analyst/build_tryon_generator/build_critics；re-export run_tryon + service
```

### 复用清单（不重造）
| 要复用的东西 | 来源 |
|---|---|
| 落盘 `save_pil` / `save_bytes` | `packages/shared/storage.py`（仅 service 调用） |
| OpenAI client + `_pil_to_png_buf` + base_url 复用 | `packages/scene_gen/openai_provider.py` |
| OpenAI 视觉调用 + JSON 解析 | `packages/tryon/garment_analyst.py` / `packages/tryon/critic.py` |
| Gemini `inline_data` 取图 | `packages/scene_gen/gemini_provider.py` |
| `*_REGISTRY` + provider/model 下拉 + key 面板 | `apps/api/main.py` / `apps/web/streamlit_app.py` |

### 数据流
```
Streamlit「🧥 服装换装」
  │ POST /tryon (multipart: garment, model, pose_ref?, pose_*, provider, model, critics, n, rounds, threshold)
  ▼
FastAPI  → 存上传图 → service.start_tryon_job() 起守护线程 → 立刻返回 {job_id}
  │                         │
  │                         ▼ 线程内 run_tryon(..., on_event)
  │             analyze → [round: 生成N张 → 每张双评审 → 聚合 → 接受/反馈] → 历史最佳
  │                         │ on_event：候选 PIL 落盘 data/tryon/，事件序列化进 JobStore
  ▼ 前端每 ~2s 轮询
GET /tryon/jobs/{id} → {status, stage, events[], spec, candidates[{url,scores}], final, error}
  ▼ 完成后
（可选）POST /draft-caption 复用现有文案能力
```

---

## 3. 核心数据结构（`base.py`）

```python
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Optional
from PIL import Image

# ---- 服装真值契约 ----
@dataclass
class GarmentSpec:
    category: str
    primary_colors: list[str]      # e.g. ["藏青 #1f2a44", "白 #f5f5f0"]
    fabric: str
    texture: str
    pattern: str
    structure: list[str]           # 领型/袖型/门襟/下摆/版型...
    logos_text: list[str]          # 内容 + 位置
    must_preserve: list[str]       # 不可变清单
    raw: dict = field(default_factory=dict)
    def to_dict(self) -> dict: ...

# ---- 评审结果 ----
@dataclass
class QCAxisScore:
    axis: str
    score: int                     # 0-100
    passed: bool
    defects: list[str]
    fixes: list[str]               # 可执行修正指令

@dataclass
class QCReport:
    critic: str                    # "openai" / "panel"
    axes: list[QCAxisScore]
    total: float                   # 加权
    accepted: bool                 # 全部硬线通过 且 total>=阈值
    summary: str
    disagreement: bool = False     # 跨模型分歧标记
    def to_dict(self) -> dict: ...

@dataclass
class Candidate:
    image: Image.Image             # 内存图，service 负责落盘，不进 JSON
    round: int
    index: int
    reports: list[QCReport]        # 每个 critic 一份
    merged: QCReport               # 聚合后
    def to_public_dict(self, url: str) -> dict: ...   # 用 url 替代 image

@dataclass
class TryOnResult:
    spec: GarmentSpec
    best: Candidate
    all_candidates: list[Candidate]
    rounds: int
    accepted: bool

@dataclass
class ProgressEvent:
    stage: str                     # analyze / generate / candidate / critique / merge / retry / accept / done / error
    message: str
    round: int = 0
    index: int = -1
    image: Optional[Image.Image] = None   # 仅 candidate 事件带图，供 service 落盘
    payload: dict = field(default_factory=dict)

OnEvent = Callable[[ProgressEvent], None]

# ---- 接口（铁律：换实现只动 provider 文件）----
class GarmentAnalyst(ABC):
    @abstractmethod
    def analyze(self, garment_image: Image.Image) -> GarmentSpec: ...

class TryOnGenerator(ABC):
    @abstractmethod
    def generate(self, garment_image, model_image, spec: GarmentSpec,
                 pose_directive: str, corrective_feedback: str = "",
                 pose_reference: Optional[Image.Image] = None,
                 n: int = 1) -> list[Image.Image]: ...

class QualityCritic(ABC):
    name: str
    @abstractmethod
    def review(self, candidate, garment_image, model_image,
               spec: GarmentSpec, pose_directive: str) -> QCReport: ...
```

---

## 4. 严格流水线（4 Stage）

**Stage 1 — 服装分析（锁真值）**：OpenAI GPT-5.5 视觉读棚拍图 → `GarmentSpec`，把可见真值变成可校验的文字约束。

**Stage 2 — 换装生成（best-of-N）**：用 §6 的 prompt 调 `gpt-image-2 images.edit`，
传 `[garment, model, (pose_ref)]`，`input_fidelity=high / quality=high / size=1024x1536`，每轮出 N 张。

**Stage 3 — 视觉评审**：`OpenAICritic` 看 `[棚拍, 模特, 候选]+spec`，
返回 6 维结构化 JSON；`CriticPanel` 保留聚合接口，便于后续重新加入多评审。

**Stage 4 — 编排闭环**：取本轮最高分；通过则接受返回；否则用其缺陷 `fixes` 构建「上一轮必须修正项」
拼进下一轮 prompt，重试到 `max_rounds`；**始终返回历史最佳**并附完整 QC 报告，绝不静默失败。

---

## 5. 组件实现细节

### 5.1 `garment_analyst.py`
- OpenAI GPT-5.5 vision，prompt 要求输出严格 JSON（category/colors[带 hex]/fabric/texture/pattern/structure[]/logos_text[]/must_preserve[]）。
- 解析 JSON 后组装成 `GarmentSpec(raw=原始 JSON)`。

### 5.2 `openai_generator.py`（复用 scene_gen openai 写法）
```python
resp = self.client.images.edit(
    model=self.model,                 # gpt-image-2
    image=[garment_buf, model_buf] + ([pose_buf] if pose_reference else []),
    prompt=build_generation_prompt(spec, pose_directive, corrective_feedback, has_pose_ref),
    size=settings.tryon_image_size,           # 1024x1536
    input_fidelity=settings.tryon_input_fidelity,  # high
    quality=settings.tryon_image_quality,          # high
    n=1,                              # 循环 n 次，每次重建 buffer（SDK 会消费流）
)
```
- **兜底**：若上游（如 chatgpt2api relay）不认 `input_fidelity`/`quality`，捕获 `BadRequestError` 后去掉这两个参数重试一次。
- chatgpt2api 经 `base_url` + relay key 复用本类（与 scene_gen 同款）。

### 5.3 `gemini_generator.py`
- 照搬 scene_gen gemini：`contents=[prompt, garment, model, (pose_ref)]`，从 `inline_data` 取图；同一套 prompt 构建器。

### 5.4 `critic.py`
- `OpenAICritic`：`client.chat.completions.create(model=gpt-5.5, messages=[{role:user, content:[text, {type:image_url,image_url:{url:data:image/jpeg;base64,...}} ×3]}])`。
- 两者把 JSON → `QCReport`（逐维 `QCAxisScore`，`passed` 依硬线阈值）。
- `CriticPanel.review`：跑全部 critic → `merge_reports`：
  - 逐维 `score = min(各家)`，`defects/fixes = 并集`，`passed = AND`；
  - `total = Σ(权重×维度分)`；硬线维度（garment_fidelity/anatomy/realism）任一不过 → `accepted=False`；
  - 某维 |分差| > 阈值 → `disagreement=True`。

评审 prompt（要点，英文以贴合模型）：
```
STRICT e-commerce QA. IMAGE1=garment studio shot, IMAGE2=target model, IMAGE3=generated result to grade. SPEC=ground truth.
Grade IMAGE3 0-100 per axis, be harsh, deduct for any visible flaw:
 garment_fidelity / color_consistency / anatomy(HARD) / pose_naturalness / realism_ai_artifacts(HARD) / identity
Each axis -> {score, defects[concrete], fixes[imperative, image-model-actionable]}. Plus 1-2 sentence summary.
Output STRICT JSON only: {"axes":{"<axis>":{"score":int,"defects":[],"fixes":[]},...},"summary":"..."}
```

### 5.5 `prompts.py`（修复 7 问题的核心）
- `POSE_PRESETS`：正面站姿 / 行走 / 侧身45° / 坐姿 / 手插口袋 / 自定义。
- `build_generation_prompt(spec, pose_directive, feedback, has_pose_ref)` 结构：
```
E-COMMERCE VIRTUAL TRY-ON.
 IMAGE1=GARMENT(studio). IMAGE2=MODEL(person). [IMAGE3=POSE REFERENCE — copy this body pose.]
TASK: Dress the PERSON(IMAGE2) in the EXACT garment(IMAGE1).

GARMENT FIDELITY CONTRACT — reproduce EXACTLY, do NOT redesign/recolor/simplify:
 • Category/Colors(hex)/Fabric/Texture/Pattern/Structure/Logos&text/MUST-PRESERVE  ← 来自 GarmentSpec

IDENTITY: keep IMAGE2 person's face/skin tone/hair/body unchanged.
POSE: {pose_directive}. Natural, relaxed, anatomically correct.
[CORRECTIONS YOU MUST FIX (from last attempt): 1)… 2)… ]   ← round>=2

PHOTOREALISM & ANTI-ARTIFACT (critical):
 • Natural skin w/ pores — NOT airbrushed/plastic/waxy/over-smoothed, no beauty filter.
 • Crisp fabric weave & stitching — NO blur/smear/melt of garment details.
 • Correct anatomy: exactly five fingers, natural joints & proportions.
 • Even realistic lighting; true-to-source colors; no oversaturation/HDR glow.
 • Full-body, clean studio background. No text/watermark beyond the garment's own.
```
- `build_corrective_feedback(merged_report)`：把未过/低分维度的 `fixes` 编号成「必须修正项」。

### 5.6 `pipeline.py`（纯编排，可单测）
```python
def run_tryon(garment, model, *, pose_directive, pose_reference,
              analyst, generator, critics, n_candidates, max_rounds,
              accept_threshold, weights, gates, on_event) -> TryOnResult:
    on_event(ProgressEvent("analyze", "分析服装…"))
    spec = analyst.analyze(garment)
    on_event(ProgressEvent("analyze", "服装真值已锁定", payload={"spec": spec.to_dict()}))

    best, feedback = None, ""
    all_c = []
    for r in range(max_rounds):
        on_event(ProgressEvent("generate", f"第{r+1}轮生成 {n_candidates} 张", round=r))
        imgs = generator.generate(garment, model, spec, pose_directive,
                                  corrective_feedback=feedback,
                                  pose_reference=pose_reference, n=n_candidates)
        for idx, img in enumerate(imgs):
            on_event(ProgressEvent("candidate", "候选生成", round=r, index=idx, image=img))
            reports = []
            for c in critics:
                on_event(ProgressEvent("critique", f"{c.name} 评审中", round=r, index=idx))
                reports.append(c.review(img, garment, model, spec, pose_directive))
            merged = CriticPanel.merge(reports, weights, gates, accept_threshold)
            cand = Candidate(img, r, idx, reports, merged)
            all_c.append(cand)
            on_event(ProgressEvent("merge", "评分完成", round=r, index=idx,
                                   payload={"report": merged.to_dict()}))
        round_best = max((c for c in all_c if c.round == r), key=lambda c: c.merged.total)
        best = max([b for b in (best, round_best) if b], key=lambda c: c.merged.total)
        if round_best.merged.accepted:
            on_event(ProgressEvent("accept", "通过验收", round=r))
            return TryOnResult(spec, round_best, all_c, r+1, True)
        feedback = build_corrective_feedback(round_best.merged)
        on_event(ProgressEvent("retry", "未达标，按缺陷重生成", round=r,
                               payload={"feedback": feedback}))
    on_event(ProgressEvent("done", "轮次耗尽，返回历史最佳"))
    return TryOnResult(spec, best, all_c, max_rounds, False)
```

### 5.7 `service.py`（内存 Job + 落盘 + 序列化）
- `JobStore`：`dict[str, dict]` + `threading.Lock`；`Job` 含 `status(running/done/error)`, `stage`, `events[]`, `spec`, `candidates[]`, `final`, `error`。
- `start_tryon_job(inputs) -> job_id`：建 job，起 `threading.Thread(daemon=True)` 跑 `run_tryon`，
  传入的 `on_event` 把 `candidate` 事件的 PIL 用 `save_pil(img, settings.tryon_dir)` 落盘、记 `url=/files/tryon/<name>`，
  其余事件序列化追加进 `events[]`；结束写 `final` / `error`。
- `get_job_state(job_id) -> dict`：返回可直接 JSON 化的快照（已无 PIL）。

---

## 6. 配置（`packages/shared/config.py` + `.env.example`）

```python
# --- Try-on（亚马逊换装）流水线 ---
tryon_generator_provider: Literal["openai","chatgpt2api","gemini"] = "openai"
tryon_image_model: str = "gpt-image-2"
tryon_image_size: str = "1024x1536"
tryon_input_fidelity: Literal["high","low"] = "high"
tryon_image_quality: Literal["high","medium","low","auto"] = "high"
tryon_analyst_model: str = "gpt-5.5"
tryon_critics: str = "openai"
tryon_openai_critic_model: str = "gpt-5.5"
tryon_candidates_per_round: int = 3
tryon_max_rounds: int = 2
tryon_accept_threshold: int = 85
tryon_gate_garment_fidelity: int = 80
tryon_gate_anatomy: int = 80
tryon_gate_realism: int = 75
tryon_dir: Path = ROOT / "data" / "tryon"     # 加入文件末尾 mkdir 循环；经现有 /files 挂载可访问
```
`.env.example` 同步加注释 + 键。`requirements.txt` 不变。

---

## 7. API（`apps/api/main.py`，保持薄）

```
TRYON_GENERATOR_REGISTRY = {
  "openai":      {"label": "OpenAI gpt-image", "models": ["gpt-image-2","gpt-image-1"]},
  "chatgpt2api": {"label": "ChatGPT2API 代理",  "models": ["gpt-image-2","auto"]},
  "gemini":      {"label": "Gemini Flash Image","models": ["gemini-2.5-flash-image"]},
}
GET  /tryon/config        -> {generators[], critics[], pose_presets[], defaults{...}}   (Pydantic)
POST /tryon               -> multipart(garment, model, pose_preset, pose_prompt, pose_reference?,
                                       provider, model, critics, n_candidates, max_rounds, accept_threshold)
                          -> {job_id}      （缺 openai key → 400 明确报错）
GET  /tryon/jobs/{job_id} -> {status, stage, progress, events[], spec,
                              candidates[{url,round,index,total,accepted,axes,disagreement}],
                              final{url,accepted,report}, error}
```
endpoint 仅做解析 / 构建 provider / 调 `service`；新增 generator provider 只改 `TRYON_GENERATOR_REGISTRY` + 工厂。

---

## 8. UI（`apps/web/streamlit_app.py` 新增「🧥 服装换装」tab）
- 上传服装棚拍图、模特图、(可选)姿势参考图；预设动作下拉 + 自由文本；
  generator provider/model（取自 `/tryon/config`）、评审勾选、N/轮次/阈值滑条。
- 「开始换装」→ `POST /tryon` 存 `job_id` 入 `session_state`。
- 轮询：每次 rerun 拉 `/tryon/jobs/{id}`，渲染进度条 + 阶段事件日志 + 候选图网格（每张带各维度分 + 通过徽章 + 分歧标记）+
  GarmentSpec(可展开) + 最终通过图高亮；未结束则 `time.sleep(2); st.rerun()`（不引入新依赖）。
- 完成后复用 `/draft-caption` 提供「为这张图写文案」。缺 openai key 时 tab 顶部告警。

---

## 9. 实现里程碑（Roadmap）

- [ ] **M1 接口与骨架**：`base.py`（dataclass+ABC）+ `prompts.py`（POSE_PRESETS、prompt 构建器、负向指令、反馈构建）+ `config.py` 新字段 + `.env.example`。
- [ ] **M2 离线可测的编排**：`pipeline.py` + `critic.py::merge_reports` + Fake 生成器/评审 + `scripts/tryon_smoke.py`，**先把循环逻辑跑通**（不耗 key）。
- [ ] **M3 真实 provider**：`garment_analyst.py`、`openai_generator.py`（含参数兜底）、`gemini_generator.py`、`OpenAICritic` + `__init__.py` 工厂。
- [ ] **M4 服务化**：`service.py`（JobStore + 守护线程 + 落盘 + 序列化）+ `apps/api/main.py` 三个 endpoint + Pydantic model。
- [ ] **M5 前端**：Streamlit「服装换装」tab + 轮询渲染 + 文案串接。
- [ ] **M6 文档**：更新 `SKILL.md` 模块表 + 「换装」节；`README.md` 用法节。

---

## 10. 验证
1. **离线编排自测（不耗 key）**：`python scripts/tryon_smoke.py`，用 Fake provider 断言：best-of-N 选最高分、
   硬线否决、缺陷反馈拼接、未达标返回历史最佳、job 事件可 JSON 化。
2. **导入检查**：`python -c "import packages.tryon, apps.api.main"`。
3. **端到端（需 OPENAI_API_KEY + ANTHROPIC_API_KEY；gpt-image-2 不可用则切 gpt-image-1）**：
   `bash scripts/run_dev.sh` → 「服装换装」tab → 传服装+模特 → 选动作 → 开始 → 看实时进度 → 拿通过图 → 写文案。
   `curl :8000/tryon/config` 应返回 provider/预设/默认值。
4. **退出标准**：smoke 全绿、导入无误、UI 跑通一次完整换装并展示分维度评分与最终接受图。

---

## 11. 不在本次范围
- 不引入 Postgres / Celery / Docker（内存 Job + 守护线程）。
- 不改 `scene_gen` / `caption_gen` 现有行为，仅复用其写法。
- 模特库 / 姿势库持久化复用、视频、批量队列、训练微调 —— 后续迭代。
