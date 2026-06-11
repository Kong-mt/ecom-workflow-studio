"""Streamlit UI — talks to the FastAPI backend on :8000.

Run:
    streamlit run apps/web/streamlit_app.py
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import time

import requests
import streamlit as st

API = os.environ.get("API_URL", "http://127.0.0.1:8000")

st.set_page_config(
    page_title="Social Studio · 社媒内容工作台",
    page_icon="🎨",
    layout="wide",
    initial_sidebar_state="expanded",
)

# --- Global look & feel -----------------------------------------------------
# One stylesheet drives the whole app's polish (typography, cards, buttons,
# tabs, inputs, metrics). Tokens live in :root so the palette is easy to retune;
# keep the accent in sync with .streamlit/config.toml.
_GLOBAL_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root{
  --brand:#7c3aed; --brand-2:#8b5cf6; --brand-strong:#6d28d9;
  --bg:#f5f6f8; --surface:#ffffff; --border:#e6e8ee; --border-strong:#d6dae3;
  --text:#101828; --muted:#667085;
  --radius:14px; --radius-sm:10px;
  --shadow-sm:0 1px 2px rgba(16,24,40,.05);
  --shadow:0 6px 18px rgba(16,24,40,.07);
}

html, body, .stApp, [data-testid="stAppViewContainer"]{
  font-family:'Inter',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
  color:var(--text);
}
.stApp{ background:var(--bg); }
[data-testid="stHeader"]{ background:transparent; }

/* roomier, centered content column */
.block-container{ padding-top:2rem; padding-bottom:3.5rem; max-width:1200px; }

/* typography */
h1,h2,h3,h4{ color:var(--text); letter-spacing:-0.02em; font-weight:700; }
h2{ font-size:1.4rem; } h3{ font-size:1.12rem; }

/* ---- hero header ---- */
.app-hero{ margin:.2rem 0 1.5rem; }
.app-hero__badge{
  display:inline-block; font-size:.7rem; font-weight:700; letter-spacing:.16em;
  color:var(--brand); background:rgba(124,58,237,.09); padding:5px 12px;
  border-radius:999px; margin-bottom:.7rem;
}
.app-hero__title{
  font-size:2.1rem; font-weight:800; letter-spacing:-.03em; margin:0; line-height:1.15;
  background:linear-gradient(115deg,#101828 30%,#7c3aed);
  -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent;
}
.app-hero__sub{ color:var(--muted); margin:.45rem 0 0; font-size:1rem; }

/* ---- buttons ---- */
.stButton>button, .stDownloadButton>button{
  border-radius:var(--radius-sm); font-weight:600; border:1px solid var(--border-strong);
  background:var(--surface); color:var(--text); transition:all .15s ease;
  box-shadow:var(--shadow-sm);
}
.stButton>button:hover, .stDownloadButton>button:hover{
  border-color:var(--brand); color:var(--brand); transform:translateY(-1px);
  box-shadow:var(--shadow);
}
.stButton>button[kind="primary"], [data-testid="stBaseButton-primary"]{
  background:linear-gradient(135deg,var(--brand),var(--brand-2)); border:none; color:#fff;
}
.stButton>button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover{
  filter:brightness(1.06); color:#fff;
}

/* ---- inputs ---- */
.stTextInput input, .stTextArea textarea, [data-baseweb="select"]>div,
[data-baseweb="input"]{ border-radius:var(--radius-sm) !important; }
.stTextInput input:focus, .stTextArea textarea:focus{
  border-color:var(--brand) !important; box-shadow:0 0 0 3px rgba(124,58,237,.12) !important;
}

/* ---- expanders as cards ---- */
[data-testid="stExpander"]{
  border:1px solid var(--border); border-radius:var(--radius); background:var(--surface);
  box-shadow:var(--shadow-sm); overflow:hidden; margin-bottom:.4rem;
}
[data-testid="stExpander"] summary{ font-weight:600; padding:.6rem .9rem; }
[data-testid="stExpander"] summary:hover{ color:var(--brand); }

/* ---- metrics as stat cards ---- */
[data-testid="stMetric"]{
  background:var(--surface); border:1px solid var(--border); border-radius:var(--radius);
  padding:14px 16px; box-shadow:var(--shadow-sm);
}
[data-testid="stMetricLabel"]{ color:var(--muted); }
[data-testid="stMetricValue"]{ font-weight:700; letter-spacing:-.01em; }

/* ---- tabs ---- */
.stTabs [data-baseweb="tab-list"]{ gap:4px; border-bottom:1px solid var(--border); }
.stTabs [data-baseweb="tab"]{
  font-weight:600; border-radius:10px 10px 0 0; padding:9px 18px; color:var(--muted);
}
.stTabs [data-baseweb="tab"]:hover{ color:var(--text); background:rgba(16,24,40,.03); }
.stTabs [aria-selected="true"]{ color:var(--brand); }
.stTabs [data-baseweb="tab-highlight"]{ background:var(--brand); height:3px; border-radius:3px; }

/* ---- images ---- */
[data-testid="stImage"] img{
  border-radius:var(--radius-sm); border:1px solid var(--border);
}

/* ---- sidebar ---- */
[data-testid="stSidebar"]{ background:var(--surface); border-right:1px solid var(--border); }
[data-testid="stSidebar"] h2{ font-size:1.05rem; }
.side-brand{
  display:flex; align-items:center; gap:9px; font-weight:800; font-size:1.05rem;
  letter-spacing:-.02em; margin:.2rem 0 .4rem;
}
.side-brand .dot{
  width:26px; height:26px; border-radius:8px; display:inline-flex; align-items:center;
  justify-content:center; color:#fff; font-size:14px;
  background:linear-gradient(135deg,var(--brand),var(--brand-2));
}
.side-brand .tag{
  font-size:.6rem; font-weight:700; letter-spacing:.12em; color:var(--brand);
  background:rgba(124,58,237,.1); padding:2px 7px; border-radius:999px;
}

/* ---- misc ---- */
.stProgress > div > div > div > div{
  background:linear-gradient(90deg,var(--brand),var(--brand-2));
}
hr{ border-color:var(--border) !important; }
[data-testid="stFileUploaderDropzone"]{
  border:1.5px dashed var(--border-strong); border-radius:var(--radius); background:var(--surface);
}
[data-testid="stAlert"]{ border-radius:var(--radius-sm); }
</style>
"""
st.markdown(_GLOBAL_CSS, unsafe_allow_html=True)

st.markdown(
    """
    <div class="app-hero">
      <span class="app-hero__badge">SOCIAL STUDIO</span>
      <h1 class="app-hero__title">产品图 → 场景图 → 帖子草稿</h1>
      <p class="app-hero__sub">上传一张产品图，自动生成场景大片、服装换装与社媒文案草稿。</p>
    </div>
    """,
    unsafe_allow_html=True,
)

PROVIDERS = [
    ("openai", "OpenAI", "https://platform.openai.com/api-keys", "sk-..."),
    ("gemini", "Google AI Studio", "https://aistudio.google.com/apikey", "AIza..."),
]

KEY_LABELS = {
    "openai": "OpenAI",
    "gemini": "Gemini",
    "anthropic": "Anthropic",
    "chatgpt2api": "ChatGPT2API relay",
    "chatgpt_session": "ChatGPT sessionToken",
    "chatgpt_access": "ChatGPT accessToken",
    "claude_session": "Claude sessionKey",
}

TRYON_STEP_LABELS = [
    ("analyze", "服装分析"),
    ("generate", "生成候选"),
    ("critique", "视觉评审"),
    ("merge", "汇总评分"),
    ("done", "完成"),
]

TRYON_STAGE_LABELS = {
    "queued": "排队中",
    "analyze": "服装分析",
    "generate": "生成候选",
    "candidate": "候选已返回",
    "critique": "视觉评审",
    "merge": "汇总评分",
    "retry": "准备重试",
    "blocked": "安全拦截",
    "accept": "通过验收",
    "done": "完成",
    "error": "失败",
}

TRYON_STAGE_TO_STEP = {
    "queued": "analyze",
    "analyze": "analyze",
    "generate": "generate",
    "candidate": "generate",
    "critique": "critique",
    "merge": "merge",
    "retry": "merge",
    "blocked": "generate",
    "accept": "done",
    "done": "done",
    "error": "done",
}


def render_key_panel(api_url: str) -> None:
    st.header("🔑 API Keys")
    try:
        status = requests.get(f"{api_url}/admin/keys", timeout=3).json()
    except Exception as e:
        st.error(f"连不上 API：{e}")
        return

    for pid, label, url, placeholder in PROVIDERS:
        ok = status.get(pid, False)
        with st.expander(f"{'✅' if ok else '⚠️'} {label}", expanded=not ok):
            st.markdown(
                f'<a href="{url}" target="_blank" rel="noopener">'
                f'→ 打开 {label} 控制台获取 Key</a>',
                unsafe_allow_html=True,
            )
            new_key = st.text_input(
                "API Key",
                type="password",
                key=f"key-input-{pid}",
                placeholder=placeholder,
                label_visibility="collapsed",
            )
            if st.button("保存", key=f"key-save-{pid}", width="stretch"):
                k = (new_key or "").strip()
                if not k:
                    st.warning("Key 不能为空")
                else:
                    r = requests.post(
                        f"{api_url}/admin/save-key",
                        json={"provider": pid, "key": k},
                        timeout=10,
                    )
                    if r.status_code == 200:
                        st.success(f"{label} key 已保存")
                        st.rerun()
                    else:
                        st.error(r.text)

    render_chatgpt_panel(api_url, status)
    render_claude_panel(api_url, status)
    render_caption_provider_selector(api_url)


def render_chatgpt_panel(api_url: str, status: dict) -> None:
    """ChatGPT 网页直连：粘贴 sessionToken 或 accessToken 即可，无需部署 chatgpt2api relay。"""
    ok = status.get("chatgpt_session", False) or status.get("chatgpt_access", False)
    with st.expander(
        f"{'✅' if ok else '⚠️'} ChatGPT 网页直连 (sessionToken / accessToken)", expanded=not ok
    ):
        st.caption(
            "登录 chatgpt.com 后，从浏览器 Cookie 复制 __Secure-next-auth.session-token "
            "的值粘到这里——直连 chatgpt.com，无需单独部署 chatgpt2api 代理。"
        )
        st.markdown(
            '<a href="https://chatgpt.com/api/auth/session" target="_blank" '
            'rel="noopener">→ 打开 /api/auth/session 确认已登录</a>',
            unsafe_allow_html=True,
        )
        token = st.text_input(
            "session-token",
            type="password",
            key="cgpt-session",
            placeholder="__Secure-next-auth.session-token 的值",
        )
        st.caption(
            "如果 session-token 换不到 access token（被 Cloudflare 拦 /api/auth/session、"
            "或想直接用 token），把 /api/auth/session 返回的 accessToken（eyJ… 开头）粘到这里。"
            "二选一即可，accessToken 会直接使用、跳过换取步骤。"
        )
        access = st.text_input(
            "access-token（可选，二选一）",
            type="password",
            key="cgpt-access",
            placeholder="accessToken 的值（eyJ… 开头）",
        )
        with st.expander("高级 / 备用（被 Cloudflare 403 时填写）", expanded=False):
            cf = st.text_input(
                "cf_clearance cookie（可选）", type="password", key="cgpt-cf"
            )
            ua = st.text_input(
                "User-Agent（可选，与 cf_clearance 同源浏览器）", key="cgpt-ua"
            )
            st.caption("仍想用已部署的 chatgpt2api relay？填 relay key（.env 里设 CHATGPT2API_BASE_URL）。")
            relay = st.text_input("relay key（可选）", type="password", key="cgpt-relay")
        if st.button("保存 ChatGPT 直连", key="cgpt-save", width="stretch"):
            if not (token or "").strip() and not (access or "").strip() and not (relay or "").strip():
                st.warning("请至少填入 session-token 或 access-token（或备用 relay key）")
            else:
                payloads = []
                if (token or "").strip():
                    payloads.append(("chatgpt_session", token))
                if (access or "").strip():
                    payloads.append(("chatgpt_access", access))
                if (cf or "").strip():
                    payloads.append(("chatgpt_cf_clearance", cf))
                if (ua or "").strip():
                    payloads.append(("chatgpt_user_agent", ua))
                if (relay or "").strip():
                    payloads.append(("chatgpt2api", relay))
                err = None
                for pid, val in payloads:
                    r = requests.post(
                        f"{api_url}/admin/save-key",
                        json={"provider": pid, "key": val.strip()},
                        timeout=10,
                    )
                    if r.status_code != 200:
                        err = r.text
                        break
                if err:
                    st.error(err)
                else:
                    st.success("ChatGPT 直连已保存")
                    st.rerun()


def render_claude_panel(api_url: str, status: dict) -> None:
    """Anthropic 网页直连：粘贴 claude.ai 的 sessionKey 即可，无需 ANTHROPIC_API_KEY。"""
    ok = status.get("claude_session", False)
    with st.expander(
        f"{'✅' if ok else '⚠️'} Claude 网页直连 (sessionKey)", expanded=not ok
    ):
        st.caption(
            "登录 claude.ai 后，从浏览器 Cookie 复制 sessionKey（sk-ant-sid01-… 开头）"
            "的值粘到这里——直连 claude.ai 写文案，无需 Anthropic API key。"
        )
        st.markdown(
            '<a href="https://claude.ai/api/organizations" target="_blank" '
            'rel="noopener">→ 打开 /api/organizations 确认已登录</a>',
            unsafe_allow_html=True,
        )
        token = st.text_input(
            "sessionKey",
            type="password",
            key="claude-session",
            placeholder="sk-ant-sid01-… 的值",
        )
        with st.expander("高级 / 备用（被 Cloudflare 403 时填写）", expanded=False):
            cf = st.text_input(
                "cf_clearance cookie（可选）", type="password", key="claude-cf"
            )
            ua = st.text_input(
                "User-Agent（可选，与 cf_clearance 同源浏览器）", key="claude-ua"
            )
        if st.button("保存 Claude 直连", key="claude-save", width="stretch"):
            if not (token or "").strip():
                st.warning("请填入 sessionKey")
            else:
                payloads = [("claude_session", token)]
                if (cf or "").strip():
                    payloads.append(("claude_cf_clearance", cf))
                if (ua or "").strip():
                    payloads.append(("claude_user_agent", ua))
                err = None
                for pid, val in payloads:
                    r = requests.post(
                        f"{api_url}/admin/save-key",
                        json={"provider": pid, "key": val.strip()},
                        timeout=10,
                    )
                    if r.status_code != 200:
                        err = r.text
                        break
                if err:
                    st.error(err)
                else:
                    st.success(
                        "Claude 直连已保存。到下方「文案生成 provider」选 "
                        "Claude 网页直连 即可启用。"
                    )
                    st.rerun()


def render_caption_provider_selector(api_url: str) -> None:
    """Pick which engine writes captions (OpenAI / Claude API / Claude 网页直连)."""
    try:
        cfg = requests.get(f"{api_url}/admin/caption-provider", timeout=3).json()
    except Exception:
        return
    provs = cfg.get("providers", [])
    if not provs:
        return
    ids = [p["id"] for p in provs]
    labels = {p["id"]: p["label"] for p in provs}
    active = cfg.get("active", ids[0])
    with st.expander(f"📝 文案生成 provider（当前：{labels.get(active, active)}）"):
        sel = st.radio(
            "用哪个引擎写文案",
            ids,
            index=ids.index(active) if active in ids else 0,
            format_func=lambda x: labels[x],
            key="caption-provider-radio",
            label_visibility="collapsed",
        )
        if st.button("应用", key="caption-provider-apply", width="stretch"):
            if sel == active:
                st.info("已经是该 provider")
            else:
                r = requests.post(
                    f"{api_url}/admin/caption-provider",
                    json={"provider": sel},
                    timeout=10,
                )
                if r.status_code == 200:
                    st.success(f"文案 provider 已切换为 {labels[sel]}")
                    st.rerun()
                else:
                    st.error(r.text)


with st.sidebar:
    st.markdown(
        '<div class="side-brand"><span class="dot">🎨</span>Social Studio'
        '<span class="tag">MVP</span></div>',
        unsafe_allow_html=True,
    )
    st.divider()
    render_key_panel(API)
    st.divider()

    st.header("场景生成器")
    sel_provider = ""
    sel_model = ""
    try:
        models_resp = requests.get(f"{API}/models", timeout=3).json()
        providers = models_resp["providers"]
        active = models_resp.get("active_provider", providers[0]["id"])
    except Exception as e:
        providers = []
        st.error(f"无法获取模型列表：{e}")

    if providers:
        provider_ids = [p["id"] for p in providers]
        labels = {p["id"]: p["label"] for p in providers}
        sel_provider = st.selectbox(
            "Provider",
            provider_ids,
            index=provider_ids.index(active) if active in provider_ids else 0,
            format_func=lambda pid: labels[pid],
        )
        meta = next(p for p in providers if p["id"] == sel_provider)
        model_options = meta["models"]
        default_model = meta["default_model"]
        sel_model = st.selectbox(
            "模型",
            model_options,
            index=model_options.index(default_model)
            if default_model in model_options
            else 0,
        )

    st.divider()
    st.header("配置")
    try:
        cats = requests.get(f"{API}/categories", timeout=5).json()["categories"]
        health = requests.get(f"{API}/health", timeout=5).json()
        st.caption(f"资料库共 {health['library_size']} 张")
    except Exception as e:
        st.error(f"连不上 API：{e}")
        cats = []
    category = st.selectbox(
        "场景类别", [""] + cats, format_func=lambda c: c or "(随机)"
    )
    n = st.slider("生成张数", 1, 4, 2)
    prompt_hint = st.text_area("额外 prompt 提示", "")
    platform = st.selectbox("文案平台", ["instagram", "pinterest"])
    product_hint = st.text_input(
        "产品上下文（可选）", placeholder="例：手工陶瓷咖啡杯, 250ml"
    )

def fetch_library() -> dict:
    try:
        return requests.get(f"{API}/library", timeout=5).json()
    except Exception as e:
        st.error(f"加载资料库失败：{e}")
        return {"items": [], "categories": []}


def fetch_tryon_config() -> dict | None:
    try:
        resp = requests.get(f"{API}/tryon/config", timeout=5)
        if resp.status_code != 200:
            st.error(resp.text)
            return None
        return resp.json()
    except Exception as e:
        st.error(f"加载换装配置失败：{e}")
        return None


def fetch_tryon_drafts() -> list[dict]:
    try:
        resp = requests.get(f"{API}/drafts/tryon", timeout=5)
        if resp.status_code != 200:
            return []
        return resp.json().get("drafts", [])
    except Exception:
        return []


def apply_tryon_draft(params: dict) -> None:
    """Push a saved draft's values into the try-on widget keys. Must run before
    those widgets are instantiated this run, or Streamlit raises."""
    text_map = {
        "tryon_provider": "provider",
        "tryon_model": "model",
        "tryon_pose_preset": "pose_preset",
        "tryon_pose_prompt": "pose_prompt",
        "tryon-product-hint-input": "product_hint",
    }
    for skey, pkey in text_map.items():
        if params.get(pkey) is not None:
            st.session_state[skey] = params[pkey]
    if isinstance(params.get("critics"), list):
        st.session_state["tryon_critics"] = params["critics"]
    int_map = {
        "tryon_n_candidates": ("n_candidates", 1, 6),
        "tryon_max_rounds": ("max_rounds", 1, 5),
        "tryon_accept_threshold": ("accept_threshold", 1, 100),
    }
    for skey, (pkey, lo, hi) in int_map.items():
        if params.get(pkey) is not None:
            try:
                st.session_state[skey] = max(lo, min(hi, int(params[pkey])))
            except (TypeError, ValueError):
                pass


def tryon_files_from_stored(images: dict) -> list[tuple]:
    """Rebuild the multipart payload from image bytes cached at first submit, so a
    manual retry doesn't require re-uploading the model / garment photos."""
    files: list[tuple] = []
    for name, content, mime in images.get("garments", []):
        files.append(("garment", (name, content, mime)))
    model = images.get("model")
    if model:
        files.append(("model", (model[0], model[1], model[2])))
    pose = images.get("pose")
    if pose:
        files.append(("pose_reference", (pose[0], pose[1], pose[2])))
    return files


def post_tryon_job(files, data, platform_value, product_hint_value) -> None:
    with st.spinner("换装任务启动中..."):
        resp = requests.post(f"{API}/tryon", files=files, data=data, timeout=30)
    if resp.status_code != 200:
        st.error(resp.text)
        return
    st.session_state["tryon_job_id"] = resp.json()["job_id"]
    st.session_state["tryon_platform"] = platform_value
    st.session_state["tryon_product_hint"] = product_hint_value
    st.session_state["tryon_captions"] = {}
    st.rerun()


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def format_elapsed(seconds: float | int | None) -> str:
    if seconds is None:
        return "-"
    total = max(0, int(seconds))
    if total < 60:
        return f"{total} 秒"
    minutes, secs = divmod(total, 60)
    if minutes < 60:
        return f"{minutes} 分 {secs} 秒"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes} 分"


def tryon_current_event(state: dict) -> dict:
    events = state.get("events") or []
    if events:
        return events[-1]
    return {
        "stage": state.get("stage", "queued"),
        "message": "任务排队中",
        "round": 0,
        "index": -1,
        "payload": {},
    }


def tryon_step_index(stage: str) -> int:
    current_step = TRYON_STAGE_TO_STEP.get(stage, "analyze")
    step_ids = [step_id for step_id, _ in TRYON_STEP_LABELS]
    return step_ids.index(current_step) if current_step in step_ids else 0


def render_tryon_stepper(stage: str, status: str) -> None:
    current_idx = tryon_step_index(stage)
    cols = st.columns(len(TRYON_STEP_LABELS))
    for idx, (step_id, label) in enumerate(TRYON_STEP_LABELS):
        if status == "blocked" and idx == current_idx:
            state_text = "已拦截"
            color = "#b54708"
            bg = "#fffaeb"
            border = "#fedf89"
        elif status == "error" and idx == current_idx:
            state_text = "失败"
            color = "#b42318"
            bg = "#fff1f0"
            border = "#fecdca"
        elif idx < current_idx or status == "done":
            state_text = "完成"
            color = "#067647"
            bg = "#ecfdf3"
            border = "#abefc6"
        elif idx == current_idx:
            state_text = "进行中"
            color = "#175cd3"
            bg = "#eff8ff"
            border = "#b2ddff"
        else:
            state_text = "等待"
            color = "#475467"
            bg = "#f9fafb"
            border = "#eaecf0"
        with cols[idx]:
            st.markdown(
                f"""
                <div style="border:1px solid {border};background:{bg};border-radius:10px;padding:12px 14px;min-height:74px;box-shadow:0 1px 2px rgba(16,24,40,.04)">
                    <div style="font-size:13px;color:{color};font-weight:700">{label}</div>
                    <div style="font-size:12px;color:#667085;margin-top:8px">{state_text}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def event_meta_text(event: dict) -> str:
    stage = event.get("stage", "")
    if stage in {"analyze", "queued", "done", "error"}:
        return ""
    round_no = int(event.get("round", 0)) + 1
    idx = int(event.get("index", -1))
    meta = f"第 {round_no} 轮"
    if idx >= 0:
        meta += f" / 候选 {idx + 1}"
    return meta


@st.cache_data(show_spinner=False, ttl=3600, max_entries=128)
def fetch_image_bytes(url: str) -> bytes:
    """Fetch image bytes once per URL, memoized so polling reruns don't refetch."""
    return requests.get(url, timeout=20).content


@st.dialog("图片预览", width="large")
def show_image_dialog(url: str, caption: str = "") -> None:
    """Modal that enlarges a candidate image to a wide overlay."""
    st.image(url, width="stretch")
    if caption:
        st.caption(caption)


def render_tryon_job(state: dict) -> None:
    job_id = state.get("id", "current")
    status = state.get("status", "running")
    stage = state.get("stage", "queued")
    progress = float(state.get("progress", 0.0))
    current = tryon_current_event(state)
    current_payload = current.get("payload") or {}
    stage_label = TRYON_STAGE_LABELS.get(stage, stage)
    current_stage_label = TRYON_STAGE_LABELS.get(current.get("stage", stage), stage_label)

    now = datetime.now(timezone.utc)
    created_at = parse_iso(state.get("created_at"))
    updated_at = parse_iso(state.get("updated_at"))
    elapsed = (now - created_at).total_seconds() if created_at else None
    idle = (now - updated_at).total_seconds() if updated_at else None

    candidates = state.get("candidates", [])
    generated_count = len([cand for cand in candidates if cand.get("url")])
    scored_count = len([cand for cand in candidates if cand.get("total") is not None])
    candidate_total = current_payload.get("candidate_total")
    round_current = current_payload.get("round_current")
    round_total = current_payload.get("round_total")

    progress_text = f"{int(progress * 100)}% · {current_stage_label} · {current.get('message', '')}"
    st.progress(progress, text=progress_text)
    render_tryon_stepper(stage, status)

    status_text = {
        "running": "运行中",
        "done": "完成",
        "blocked": "安全拦截",
        "error": "失败",
    }.get(status, "失败")
    stat_cols = st.columns(5)
    stat_cols[0].metric("任务状态", status_text)
    stat_cols[1].metric("当前阶段", stage_label)
    stat_cols[2].metric(
        "轮次",
        f"{round_current}/{round_total}" if round_current and round_total else "-",
    )
    stat_cols[3].metric(
        "候选图",
        f"{generated_count}/{candidate_total}" if candidate_total else str(generated_count),
        delta=f"{scored_count} 已评分" if scored_count else None,
    )
    stat_cols[4].metric("已耗时", format_elapsed(elapsed))

    if idle is not None:
        st.caption(f"最近状态更新：{format_elapsed(idle)} 前")
    if status == "running" and stage == "generate":
        st.info(
            "正在等待图片模型返回候选图。该步骤通常最慢，单张图可能需要几十秒到数分钟；"
            "候选图返回后会立即进入评审。"
        )
    elif status == "running" and idle is not None and idle > 180:
        st.warning("后台任务超过 3 分钟没有新事件；可能是外部模型调用仍在等待或接口超时。")

    events = state.get("events", [])
    if events:
        with st.expander("详细进度日志", expanded=False):
            for event in events[-12:]:
                created = parse_iso(event.get("created_at"))
                time_text = created.astimezone().strftime("%H:%M:%S") if created else "--:--:--"
                meta = event_meta_text(event)
                suffix = f" · {meta}" if meta else ""
                label = TRYON_STAGE_LABELS.get(event.get("stage"), event.get("stage"))
                st.caption(f"{time_text} · {label} · {event.get('message')}{suffix}")

    if state.get("spec"):
        with st.expander("服装真值", expanded=False):
            st.json(state["spec"])

    if candidates:
        st.subheader("候选图")
        cols = st.columns(min(3, len(candidates)))
        for idx, cand in enumerate(candidates):
            with cols[idx % len(cols)]:
                url = cand.get("url")
                round_no = cand.get("round", 0) + 1
                cand_no = cand.get("index", 0) + 1
                cap_text = f"第 {round_no} 轮 / 候选 {cand_no}"
                ckey = f"{job_id}-{cand.get('round', 0)}-{cand.get('index', 0)}"
                if url:
                    full_url = f"{API}{url}"
                    # Thumbnail (smaller than before) + zoom / download actions.
                    st.image(full_url, width=220)
                    zoom_col, dl_col = st.columns(2)
                    with zoom_col:
                        if st.button("⛶ 放大", key=f"zoom-{ckey}", width="stretch"):
                            show_image_dialog(full_url, cap_text)
                    with dl_col:
                        try:
                            st.download_button(
                                "⬇ 下载",
                                data=fetch_image_bytes(full_url),
                                file_name=f"candidate_r{round_no}_c{cand_no}.png",
                                mime="image/png",
                                key=f"dl-{ckey}",
                                width="stretch",
                            )
                        except Exception:
                            st.link_button("⬇ 下载", full_url, width="stretch")
                total = cand.get("total")
                accepted = cand.get("accepted")
                badge = "通过" if accepted else "未通过" if accepted is False else "评分中"
                st.caption(cap_text)
                if total is not None:
                    st.markdown(
                        f"**{badge}** · 总分 {total}"
                        + (" · 有分歧" if cand.get("disagreement") else "")
                    )
                axes = cand.get("axes") or []
                if axes:
                    st.dataframe(
                        [
                            {
                                "维度": axis["axis"],
                                "分数": axis["score"],
                                "通过": axis["passed"],
                            }
                            for axis in axes
                        ],
                        hide_index=True,
                        width="stretch",
                    )

    final = state.get("final")
    if final:
        st.subheader("最终图")
        final_url = f"{API}{final['url']}"
        st.image(final_url, width="stretch")
        st.markdown(
            f"**{'通过验收' if final.get('accepted') else '返回历史最佳'}**"
            f" · 总分 {final.get('total')}"
        )
        captions = st.session_state.setdefault("tryon_captions", {})
        if st.button("为最终图写文案", key=f"tryon-cap-btn-{job_id}"):
            img_bytes = requests.get(final_url, timeout=30).content
            files = {"scene": ("tryon_final.png", img_bytes, "image/png")}
            data = {
                "product_hint": st.session_state.get("tryon_product_hint", ""),
                "platform": st.session_state.get("tryon_platform", "instagram"),
            }
            with st.spinner("OpenAI 写作中..."):
                cr = requests.post(
                    f"{API}/draft-caption",
                    files=files,
                    data=data,
                    timeout=120,
                )
            if cr.status_code == 200:
                captions[job_id] = cr.json()
            else:
                st.error(cr.text)
        if job_id in captions:
            c = captions[job_id]
            st.markdown(f"**Caption**\n\n{c['caption']}")
            st.markdown("**Hashtags** " + " ".join(f"#{h}" for h in c["hashtags"]))
            st.caption(f"Alt: {c['alt_text']}")

    if status == "error":
        st.error(state.get("error") or "换装任务失败")
    elif status == "blocked":
        st.warning(
            "🚫 "
            + (state.get("blocked_reason") or "图片安全系统拒绝了这次换装请求。")
        )
        st.info(
            "任务已安全停止（不会再消耗额度）。可在上方调整模特图 / 服装图 / 姿势，"
            "或把「换装生成器」切到 Gemini 规避 OpenAI 安全策略，然后点击下方「🔁 手动重试」。"
        )
    elif status == "running":
        time.sleep(2)
        st.rerun()


tab_gen, tab_tryon, tab_lib = st.tabs(["✨ 生成", "🧥 服装换装", "📚 资料库"])

# ---------------- Generate tab ----------------
with tab_gen:
    uploaded = st.file_uploader(
        "上传产品图", type=["jpg", "jpeg", "png", "webp"]
    )

    selected_refs: list[str] = []
    with st.expander(
        "📌 手动挑选参考图（不勾选则按 sidebar 类别随机抽 3 张）", expanded=False
    ):
        lib = fetch_library()
        if not lib["items"]:
            st.info("资料库为空。去 「📚 资料库」 标签页上传几张参考图。")
        else:
            for cat in lib["categories"]:
                items = [i for i in lib["items"] if i["category"] == cat]
                st.markdown(f"**{cat}** · {len(items)} 张")
                cols = st.columns(4)
                for idx, item in enumerate(items):
                    with cols[idx % 4]:
                        st.image(
                            f"{API}{item['url']}", width="stretch"
                        )
                        if st.checkbox(
                            "选用",
                            key=f"ref-{item['path']}",
                            label_visibility="collapsed",
                        ):
                            selected_refs.append(item["path"])
            if selected_refs:
                st.caption(f"已选 {len(selected_refs)} 张")

    if uploaded and st.button("生成场景图", type="primary"):
        with st.spinner("生成中（10–30s）..."):
            files = {"product": (uploaded.name, uploaded.getvalue(), uploaded.type)}
            data: list[tuple[str, str | int]] = [
                ("category", category),
                ("n", n),
                ("prompt_hint", prompt_hint),
                ("provider", sel_provider),
                ("model", sel_model),
            ]
            for p in selected_refs:
                data.append(("reference_paths", p))
            resp = requests.post(
                f"{API}/generate-scenes", files=files, data=data, timeout=300
            )
        if resp.status_code != 200:
            st.error(resp.text)
        else:
            payload = resp.json()
            st.session_state["scenes"] = payload["scene_paths"]
            st.session_state["refs"] = payload["reference_paths"]
            st.session_state["platform"] = platform
            st.session_state["product_hint"] = product_hint
            st.session_state["captions"] = {}

    if "scenes" in st.session_state:
        st.subheader("场景参考")
        refs = st.session_state["refs"]
        if refs:
            cols = st.columns(len(refs))
            for col, p in zip(cols, refs):
                col.image(
                    f"{API}/files/seed_scenes/{p}", width="stretch"
                )

        st.subheader("生成结果")
        captions = st.session_state.setdefault("captions", {})
        for i, p in enumerate(st.session_state["scenes"]):
            col_img, col_cap = st.columns([1, 1])
            url = f"{API}/files/{p}"
            col_img.image(url, width="stretch")
            with col_cap:
                if st.button(f"为图 {i+1} 写文案", key=f"cap-btn-{i}"):
                    img_bytes = requests.get(url, timeout=30).content
                    files = {"scene": (f"scene_{i}.png", img_bytes, "image/png")}
                    data = {
                        "product_hint": st.session_state.get("product_hint", ""),
                        "platform": st.session_state["platform"],
                    }
                    with st.spinner("OpenAI 写作中..."):
                        cr = requests.post(
                            f"{API}/draft-caption",
                            files=files,
                            data=data,
                            timeout=120,
                        )
                    if cr.status_code == 200:
                        captions[i] = cr.json()
                    else:
                        st.error(cr.text)
                if i in captions:
                    c = captions[i]
                    st.markdown(f"**Caption**\n\n{c['caption']}")
                    st.markdown(
                        "**Hashtags** " + " ".join(f"#{h}" for h in c["hashtags"])
                    )
                    st.caption(f"Alt: {c['alt_text']}")


# ---------------- Try-on tab ----------------
with tab_tryon:
    cfg = fetch_tryon_config()
    if cfg:
        # Apply a pending draft load before any widget exists this run — Streamlit
        # forbids writing a widget's session_state key after the widget is built.
        pending_draft = st.session_state.pop("_tryon_apply_draft", None)
        if pending_draft:
            apply_tryon_draft(pending_draft)

        garment_files = st.file_uploader(
            "服装棚拍图（可多张）",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="tryon-garment",
        )
        model_file = st.file_uploader(
            "模特图",
            type=["jpg", "jpeg", "png", "webp"],
            key="tryon-model",
        )
        pose_ref_file = st.file_uploader(
            "姿势参考图（可选）",
            type=["jpg", "jpeg", "png", "webp"],
            key="tryon-pose-ref",
        )

        provider_ids = [p["id"] for p in cfg["generators"]]
        provider_labels = {p["id"]: p["label"] for p in cfg["generators"]}
        active_provider = cfg.get("active_provider", provider_ids[0])
        if st.session_state.get("tryon_provider") not in provider_ids:
            st.session_state["tryon_provider"] = (
                active_provider if active_provider in provider_ids else provider_ids[0]
            )
        col_provider, col_model = st.columns(2)
        with col_provider:
            tryon_provider = st.selectbox(
                "换装生成器",
                provider_ids,
                key="tryon_provider",
                format_func=lambda pid: provider_labels[pid],
            )
        provider_meta = next(p for p in cfg["generators"] if p["id"] == tryon_provider)
        with col_model:
            model_options = provider_meta["models"]
            default_model = provider_meta["default_model"]
            # Keep the model valid for the chosen provider (also covers draft loads
            # that carry a model from a different provider).
            if st.session_state.get("tryon_model") not in model_options:
                st.session_state["tryon_model"] = (
                    default_model if default_model in model_options else model_options[0]
                )
            tryon_model = st.selectbox("换装模型", model_options, key="tryon_model")

        pose_options = [p["id"] for p in cfg["pose_presets"]]
        pose_labels = {p["id"]: p["label"] for p in cfg["pose_presets"]}
        if st.session_state.get("tryon_pose_preset") not in pose_options:
            st.session_state["tryon_pose_preset"] = pose_options[0]
        pose_preset = st.selectbox(
            "动作预设",
            pose_options,
            key="tryon_pose_preset",
            format_func=lambda pid: pose_labels[pid],
        )
        pose_prompt = st.text_area("动作补充（可选）", key="tryon_pose_prompt")

        critic_options = [c["id"] for c in cfg["critics"]]
        critic_labels = {c["id"]: c["label"] for c in cfg["critics"]}
        default_critics = [c["id"] for c in cfg["critics"] if c.get("default")]
        stored_critics = st.session_state.get("tryon_critics")
        if stored_critics is None:
            st.session_state["tryon_critics"] = default_critics or critic_options
        else:
            valid = [c for c in stored_critics if c in critic_options]
            st.session_state["tryon_critics"] = valid or (default_critics or critic_options)
        selected_critics = st.multiselect(
            "评审模型",
            critic_options,
            key="tryon_critics",
            format_func=lambda pid: critic_labels[pid],
        )

        defaults = cfg["defaults"]
        st.session_state.setdefault("tryon_n_candidates", int(defaults.get("n_candidates", 3)))
        st.session_state.setdefault("tryon_max_rounds", int(defaults.get("max_rounds", 2)))
        st.session_state.setdefault(
            "tryon_accept_threshold", int(defaults.get("accept_threshold", 85))
        )
        col_n, col_rounds, col_threshold = st.columns(3)
        with col_n:
            n_candidates = st.slider("每轮候选", 1, 6, key="tryon_n_candidates")
        with col_rounds:
            max_rounds = st.slider("最多轮次", 1, 5, key="tryon_max_rounds")
        with col_threshold:
            accept_threshold = st.slider("通过阈值", 1, 100, key="tryon_accept_threshold")

        tryon_product_hint = st.text_input(
            "文案产品上下文（可选）",
            placeholder="例：女士通勤衬衫，亚马逊主图",
            key="tryon-product-hint-input",
        )

        # ----- Save / reload the current parameters as a draft -----
        with st.expander("💾 参数草稿", expanded=False):
            drafts = fetch_tryon_drafts()
            col_save_name, col_save_btn = st.columns([3, 1])
            with col_save_name:
                draft_name = st.text_input(
                    "草稿名称",
                    key="tryon_draft_name",
                    placeholder="例：女装通勤-保守预设",
                    label_visibility="collapsed",
                )
            with col_save_btn:
                if st.button("保存草稿", width="stretch"):
                    name = (draft_name or "").strip()
                    if not name:
                        st.warning("请先填写草稿名称")
                    else:
                        params = {
                            "provider": tryon_provider,
                            "model": tryon_model,
                            "pose_preset": pose_preset,
                            "pose_prompt": pose_prompt,
                            "critics": selected_critics,
                            "n_candidates": n_candidates,
                            "max_rounds": max_rounds,
                            "accept_threshold": accept_threshold,
                            "product_hint": tryon_product_hint,
                        }
                        r = requests.post(
                            f"{API}/drafts/tryon",
                            json={"name": name, "params": params},
                            timeout=10,
                        )
                        if r.status_code == 200:
                            st.success(f"已保存草稿「{name}」")
                            st.rerun()
                        else:
                            st.error(r.text)

            if drafts:
                draft_names = [d["name"] for d in drafts]
                col_pick, col_load, col_del = st.columns([3, 1, 1])
                with col_pick:
                    picked = st.selectbox(
                        "已保存草稿",
                        draft_names,
                        key="tryon_draft_pick",
                        label_visibility="collapsed",
                    )
                with col_load:
                    if st.button("加载", width="stretch"):
                        chosen = next((d for d in drafts if d["name"] == picked), None)
                        if chosen:
                            st.session_state["_tryon_apply_draft"] = chosen.get("params", {})
                            st.rerun()
                with col_del:
                    if st.button("删除", width="stretch"):
                        requests.delete(
                            f"{API}/drafts/tryon", params={"name": picked}, timeout=10
                        )
                        st.rerun()
            else:
                st.caption("还没有草稿。填好参数后点「保存草稿」即可下次一键复用。")

        try:
            key_status = requests.get(f"{API}/admin/keys", timeout=3).json()
        except Exception:
            key_status = {}
        # The garment analyst always runs on OpenAI; generator + critics add theirs.
        required_keys: set[str] = {"openai"}
        if tryon_provider == "gemini":
            required_keys.add("gemini")
        elif tryon_provider == "chatgpt2api":
            # Native path needs a session OR access token; relay path needs the relay key.
            if not (
                key_status.get("chatgpt_session")
                or key_status.get("chatgpt_access")
                or key_status.get("chatgpt2api")
            ):
                required_keys.add("chatgpt_session")
        # Web direct-connect critics reuse the same session cookies.
        if "gpt_web" in selected_critics and not (
            key_status.get("chatgpt_session") or key_status.get("chatgpt_access")
        ):
            required_keys.add("chatgpt_session")
        if "claude_web" in selected_critics and not key_status.get("claude_session"):
            required_keys.add("claude_session")
        missing = sorted(k for k in required_keys if not key_status.get(k))
        if missing:
            st.warning("缺少 Key：" + ", ".join(KEY_LABELS.get(k, k) for k in missing))

        def current_tryon_data() -> list[tuple[str, str | int]]:
            payload: list[tuple[str, str | int]] = [
                ("provider", tryon_provider),
                ("image_model", tryon_model),
                ("pose_preset", pose_preset),
                ("pose_prompt", pose_prompt),
                ("n_candidates", n_candidates),
                ("max_rounds", max_rounds),
                ("accept_threshold", accept_threshold),
            ]
            for critic in selected_critics:
                payload.append(("critics", critic))
            return payload

        can_start = bool(garment_files and model_file and selected_critics)
        start_clicked = st.button("开始换装", type="primary", disabled=not can_start)
        if start_clicked and can_start:
            images = {
                "garments": [
                    (g.name, g.getvalue(), g.type or "image/png") for g in garment_files
                ],
                "model": (
                    model_file.name,
                    model_file.getvalue(),
                    model_file.type or "image/png",
                ),
                "pose": (
                    (
                        pose_ref_file.name,
                        pose_ref_file.getvalue(),
                        pose_ref_file.type or "image/png",
                    )
                    if pose_ref_file
                    else None
                ),
            }
            # Cache the bytes so a manual retry after a safety block needn't re-upload.
            st.session_state["tryon_images"] = images
            post_tryon_job(
                tryon_files_from_stored(images),
                current_tryon_data(),
                platform,
                tryon_product_hint,
            )

        if st.session_state.get("tryon_job_id"):
            col_status, col_reset = st.columns([3, 1])
            with col_status:
                st.subheader("换装进度")
            with col_reset:
                if st.button("清除任务", width="stretch"):
                    st.session_state.pop("tryon_job_id", None)
                    st.rerun()
            job_state = None
            try:
                state_resp = requests.get(
                    f"{API}/tryon/jobs/{st.session_state['tryon_job_id']}",
                    timeout=10,
                )
                if state_resp.status_code == 200:
                    job_state = state_resp.json()
                    render_tryon_job(job_state)
                else:
                    st.error(state_resp.text)
            except Exception as e:
                st.error(f"读取换装任务失败：{e}")

            # Manual recovery: a safety-blocked job stops cleanly and waits for a
            # human to retry (optionally after switching provider/model above).
            if job_state and job_state.get("status") == "blocked":
                stored_images = st.session_state.get("tryon_images")
                if stored_images is None:
                    st.caption("原始图片缓存已丢失，请在上方重新上传后用「开始换装」。")
                if st.button(
                    "🔁 手动重试",
                    type="primary",
                    disabled=stored_images is None,
                ):
                    post_tryon_job(
                        tryon_files_from_stored(stored_images),
                        current_tryon_data(),
                        platform,
                        tryon_product_hint,
                    )


# ---------------- Library tab ----------------
with tab_lib:
    st.subheader("上传参考图")
    lib_now = fetch_library()
    existing_cats = lib_now["categories"]

    col_files, col_cat = st.columns([2, 1])
    with col_files:
        up_files = st.file_uploader(
            "选择图片（可多选）",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="lib-up-files",
        )
    with col_cat:
        cat_choice = st.selectbox(
            "类别",
            options=existing_cats + ["+ 新建"],
            index=0 if existing_cats else 0,
            key="lib-up-cat-sel",
        )
        if cat_choice == "+ 新建" or not existing_cats:
            new_cat = st.text_input(
                "新类别（a-z / 0-9 / _）", key="lib-up-cat-new"
            )
            up_category = new_cat
        else:
            up_category = cat_choice

    if st.button(
        "上传到资料库",
        type="primary",
        disabled=not (up_files and up_category),
    ):
        ok_count = 0
        for f in up_files:
            files = {"image": (f.name, f.getvalue(), f.type)}
            r = requests.post(
                f"{API}/library/upload",
                files=files,
                data={"category": up_category},
                timeout=30,
            )
            if r.status_code == 200:
                ok_count += 1
            else:
                st.error(f"{f.name}: {r.text}")
        if ok_count:
            st.success(f"成功上传 {ok_count} / {len(up_files)} 张")
            st.rerun()

    st.divider()
    st.subheader(f"当前资料库（共 {len(lib_now['items'])} 张）")
    if not lib_now["items"]:
        st.caption("空。请先上传。")
    else:
        for cat in lib_now["categories"]:
            items = [i for i in lib_now["items"] if i["category"] == cat]
            with st.expander(f"{cat} · {len(items)} 张", expanded=True):
                cols = st.columns(5)
                for idx, item in enumerate(items):
                    cols[idx % 5].image(
                        f"{API}{item['url']}", width="stretch"
                    )
