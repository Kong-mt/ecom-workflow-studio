# 电商图生成 · 可视化工作流编辑器 — 设计文档

- 日期：2026-06-11
- 状态：设计已确认，待写实现计划
- 上下文：在现有 `social-marketing` MVP（FastAPI + Streamlit + 模块化 packages）之上，新增"用户可视化编排 / 保存收藏 / 端到端运行"的图像生成工作流系统。

## 0. 已锁定的基础决策

| 决策 | 选择 | 影响 |
|---|---|---|
| 使用场景 | **个人本地工具** | 不引入账号/DB/云端/权限；沿用现有无重型基础设施取向 |
| 编排形态 | **自定义节点画布（n8n 式）** | 新增 React Flow 前端 + 后端 DAG 执行器 |
| 前端策略 | **React SPA 整体取代 Streamlit** | `apps/web/` 改为 Vite+React |
| 迁移节奏 | **增量迁移、先上工作流** | M1 只交付工作流相关页；旧 Streamlit 页过渡期并行，达 parity 后删 |
| 技术栈 | **Vite + React + TS + Tailwind + shadcn/ui** | TanStack Query 管请求，React Router，React Flow 画布 |
| 首期范围 | **引擎 + 示例 8 步端到端跑通** | 新 op（裁剪/放大/去水印）先接最简真实实现 / API |

## 1. 需求总结

两个叠合的系统：

**① 工作流编排与管理（真正的新框架）**
- 可视化把节点串成工作流；工作流可保存、收藏、命名、再运行
- 每个步骤的提示词可编辑；提示词可收藏 + 自定义命名复用
- 复用 `packages/shared/drafts.py`（按名字保存/收藏一组参数）承载工作流与提示词的持久化

**② 图像处理节点能力（示例 8 步 → 去重后 6 类节点）**

| 示例步骤 | 节点类型 | 现状 |
|---|---|---|
| 1 上传 ≤5 原图 | input | 新增（简单）|
| 2 智能裁剪聚焦服装 | crop | 新建：vision 出 bbox + PIL 裁剪 |
| 3 3D 透明人台 ×4 视角 | imagegen | 复用 `scene_gen`，换提示词 |
| 4 亚马逊展示图 ×5（可选模特脸）| imagegen | 同一节点 |
| 5 场景图 ×5（可选模特脸）| imagegen | 同一节点 |
| 6 放大 | upscale | 新建：可换 provider，默认 API，回退 Lanczos |
| 7 去水印 | watermark | 新建：可换 provider，默认 inpaint API，回退透传 |
| 8 存档 | archive | 新增：service 汇总落盘 |

**关键洞察**：第 3/4/5 步本质同一个 `imagegen` 节点（图 + 可编辑提示词 → N 图），区别只在收藏的提示词。这把"提示词收藏"与"生图能力"天然串起来。

## 2. 数据模型

工作流图（JSON，`drafts.py` 的 `kind="workflow"`，收藏=`favorite:true`）：

```jsonc
{
  "name": "亚马逊商品图", "favorite": true,
  "nodes": [
    { "id": "n1", "type": "input",    "position": {"x":0,"y":0}, "params": {} },
    { "id": "n2", "type": "crop",     "position": {}, "params": {"prompt":"聚焦服装主体","padding":0.05} },
    { "id": "n3", "type": "imagegen", "position": {},
      "params": {"prompts":["正面人台","反面人台","左侧人台","右侧人台"], "n_per_prompt":1} }
  ],
  "edges": [ {"source":"n1","sourcePort":"images","target":"n2","targetPort":"images"} ]
}
```

**YAGNI 简化**：边上只流动 `image[]` 一种类型；提示词/张数/模特脸/provider/model 全是节点 `params`，不连线。

**提示词库**：`drafts.py` 的 `kind="prompt"`，按 `node_type` 过滤；节点提示词输入框旁有「★收藏为命名提示词 / 从库载入」。

**运行产物**：`data/workflow_runs/<run_id>/<node_id>/img_*.png` + `run.json`；第 8 步存档汇总到 `…/<run_id>/archive/`。

## 3. 架构与目录

```
apps/
  web/                  React SPA（Vite+React+TS，取代 Streamlit；过渡期并行）
  api/main.py           仅新增 thin endpoints，委托 packages
packages/
  workflow/             新增核心模块
    graph.py            Workflow/Node/Edge + JSON 序列化 + DAG 校验(查环/端口匹配)
    nodes/
      base.py           NodeHandler 抽象基类（端口 + params_schema + run()）
      __init__.py       节点注册表/工厂 + NODE_TYPES 元数据（照搬 scene_gen/__init__.py）
      input/crop/imagegen/upscale/watermark/archive_node.py
    executor.py         拓扑排序执行，端口间传 PIL Image，on_event 进度
    service.py          内存后台任务 + 轮询（照搬 tryon/service.py），负责落盘
  shared/drafts.py      复用：kind="workflow" / kind="prompt"
  shared/storage.py     复用：产物落盘
data/
  workflows/            收藏的工作流图
  workflow_runs/<id>/   每次运行产物 + archive/
```

**新增 endpoints（全部 thin，业务在 packages）**
- `GET/POST/DELETE /workflows` — 列出/保存收藏/删除工作流图（复用 drafts）
- `POST /workflows/{name}/run` → `{run_id}`；`GET /workflows/runs/{run_id}` → 进度+各节点产物（轮询，同 tryon）
- `GET/POST/DELETE /prompts` — 收藏的命名提示词（复用 drafts）
- `GET /node-types` — 节点注册表（端口+params_schema），前端据此渲染面板与配置表单

**复用映射**：`scene_gen 工厂 → 节点工厂`、`tryon/service 任务 → 工作流运行`、`drafts.py → 工作流/提示词收藏`、`storage.py → 产物落盘`。新代码集中在 `packages/workflow/` 与 `apps/web/`，旧后端零改动。

## 4. 节点类型

`nodes/base.py` 抽象基类 + `nodes/__init__.py` 工厂。**handler 保持纯**：只收/返 PIL Image，不落盘、不读 env（与 `tryon/pipeline.py` 同规矩）。

```python
class NodeHandler(ABC):
    type: str
    inputs: list[Port]; outputs: list[Port]   # Port(name, "image[]")
    params_schema: dict                        # 供前端渲染表单
    def run(self, inputs, params, ctx) -> dict[str, list[Image]]: ...
```

- **input**：前端上传→临时文件，节点引用 → images
- **crop**：调现有 vision provider 出 bbox + PIL 裁剪；params: 可编辑提示词 + padding
- **imagegen**：调 `scene_gen.build_scene_gen()`；params: `prompts[]`(每条→一图，可从库载入)、`n_per_prompt`、可选模特脸 ref、provider/model。覆盖步骤 3/4/5
- **upscale**：可换 provider（base+工厂）；默认 API，**无 key 回退 PIL Lanczos**（离线可跑）；params: scale
- **watermark**：可换 provider；默认 inpaint API，**无 key 透传并标记**；后续可换本地 LaMa
- **archive**：handler 只把输入标记为"最终"，由 service 汇总落盘到 `archive/`

## 5. 执行引擎

- `graph.py`：校验 DAG（查环）+ 端口匹配；`executor.py`：拓扑排序 → 逐节点 `gather 上游输出 → handler.run() → on_event 进度`。
- `service.py`：照搬 `tryon/service.py`——`start_workflow_run()` 起后台线程返回 `run_id`，`get_run_state()` 供轮询；每节点跑完由 service 落盘到 `…/<node_id>/` 并回报路径/缩略图。
- **错误处理**：节点失败 → run 标 `error` + 节点 + 信息，**保留已完成节点产物**。
- **并发**：M1 按拓扑序**串行**（示例在③分叉，串行也能跑通）；并行 fan-out 留后续（YAGNI）。

## 6. 前端画布（Vite + React + TS）

```
apps/web/src/
  api/                 typed fetch + TanStack Query
  pages/WorkflowEditor.tsx    React Flow 画布（M1 重点）
  flow/
    NodePalette.tsx    从 GET /node-types 拉清单，拖入画布
    nodes/*            每类节点组件（端口 + 配置面板）
    RunPanel.tsx       ▶运行 → 轮询 → 按节点显示进度/缩略图/存档
  lib/promptLibrary.ts 提示词收藏·载入（/prompts）
  components/          shadcn/ui
```

**交互**：左栏拖节点入画布 → 连线（只允许 `image[]` 端口互连）→ 选中节点右栏出配置表单（按 params_schema 渲染，提示词字段带「★收藏 / 从库载入」）→ 顶栏「保存·收藏工作流 / 载入收藏 / ▶运行」。

**增量边界**：M1 React 应用只做 WorkflowEditor + 运行面板 + 提示词库 + 最小上传/Key 设置。其余旧页暂留 Streamlit，达 parity 后删。

## 7. 第一期范围（M1）与验证标准

**交付**：`packages/workflow/`（图+6节点+执行器+service）、新 API endpoints、React 画布应用、示例 8 步端到端跑出存档图。

**不在 M1**：迁移其余 Streamlit 旧页、节点并行执行、本地 Real-ESRGAN/LaMa、CLIP 资料库检索。

| 验证项 | 方式 | 通过标准 |
|---|---|---|
| 图校验 | `graph.py` 单测 | 查环、端口匹配、拓扑序正确 |
| 执行器 | stub 节点单测（免 key） | 线性图 + fan-out 图路由正确 |
| 离线冒烟 | `scripts/workflow_smoke.py`（照搬 `tryon_smoke.py`） | 全 stub/Lanczos 节点跑完，产物落盘，0 key 退出 0 |
| 各节点 | 小 PIL 图单测 | crop/upscale/archive 离线路径可跑 |
| 端到端 | 配 key 后 UI 跑真实 8 步 | `archive/` 出图 |
| 前端 | `vite build` | 构建通过 |

## 8. 约束（沿用项目铁律）

- API 层不做业务逻辑；provider/handler 不做存储；配置只走 `shared/config.settings`。
- 新节点 = 新增 `nodes/xxx_node.py` + 工厂注册，不改 `apps/api/main.py` 既有逻辑。
- handler 纯编排，落盘归 service。
