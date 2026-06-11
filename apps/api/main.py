from __future__ import annotations

import json
import os
import re
from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from packages.asset_library.retriever import (
    list_categories,
    load_manifest,
    pick_references,
)
from packages.caption_gen.base import CaptionProvider
from packages.scene_gen import SceneGenProvider, build_scene_gen
from packages.shared.config import ROOT, settings
from packages.shared.drafts import delete_draft, load_drafts, save_draft
from packages.shared.storage import save_bytes, save_pil, upsert_env
from packages.tryon import build_critics, build_garment_analyst, build_tryon_generator
from packages.tryon.prompts import POSE_PRESETS, build_pose_directive
from packages.tryon.service import get_job_state, start_tryon_job
from packages.workflow.graph import GraphError, Workflow, validate
from packages.workflow.nodes import build_node_registry, node_types_meta, port_specs
from packages.workflow.service import get_run_state, start_workflow_run


app = FastAPI(title="Social Marketing MVP", version="0.1.0")
app.mount("/files", StaticFiles(directory=str(settings.data_dir)), name="files")

# Lazy singletons — instantiated on first use so missing keys don't crash boot.
_scene_gen: SceneGenProvider | None = None
_caption_gen: CaptionProvider | None = None


def get_scene_gen() -> SceneGenProvider:
    global _scene_gen
    if _scene_gen is None:
        _scene_gen = build_scene_gen()
    return _scene_gen


def get_caption_gen() -> CaptionProvider:
    global _caption_gen
    if _caption_gen is None:
        if settings.caption_provider == "openai":
            from packages.caption_gen.openai_provider import OpenAICaptionGen

            _caption_gen = OpenAICaptionGen()
        elif settings.caption_provider == "claude":
            from packages.caption_gen.claude_provider import ClaudeCaptionGen

            _caption_gen = ClaudeCaptionGen()
        elif settings.caption_provider == "claude_web":
            from packages.caption_gen.claude_web_provider import ClaudeWebCaptionGen

            _caption_gen = ClaudeWebCaptionGen()
        else:
            raise RuntimeError(f"Unknown CAPTION_PROVIDER: {settings.caption_provider!r}")
    return _caption_gen


class GenerateResponse(BaseModel):
    scene_paths: list[str]
    reference_paths: list[str]


class CaptionResponse(BaseModel):
    caption: str
    hashtags: list[str]
    alt_text: str


class TryOnJobResponse(BaseModel):
    job_id: str


class TryOnConfigResponse(BaseModel):
    generators: list[dict]
    critics: list[dict]
    pose_presets: list[dict]
    defaults: dict
    active_provider: str


@app.get("/health")
def health():
    return {"ok": True, "library_size": len(load_manifest())}


# ---------- Admin: API key management (localhost only — see API_HOST binding) ----------

ENV_VAR_MAP = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "chatgpt2api": "CHATGPT2API_KEY",
    # Native ChatGPT-web path (no relay): paste the account session cookie.
    "chatgpt_session": "CHATGPT_SESSION_TOKEN",
    # ...or a pre-resolved access token, which skips the session->access exchange
    # (and the Cloudflare-gated /api/auth/session call) entirely.
    "chatgpt_access": "CHATGPT_ACCESS_TOKEN",
    "chatgpt_cf_clearance": "CHATGPT_CF_CLEARANCE",
    "chatgpt_user_agent": "CHATGPT_USER_AGENT",
    # Native claude.ai-web path (no API key): paste the account session cookie.
    "claude_session": "CLAUDE_SESSION_KEY",
    "claude_cf_clearance": "CLAUDE_CF_CLEARANCE",
    "claude_user_agent": "CLAUDE_USER_AGENT",
}
SETTINGS_FIELD_MAP = {
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
    "gemini": "gemini_api_key",
    "chatgpt2api": "chatgpt2api_key",
    "chatgpt_session": "chatgpt_session_token",
    "chatgpt_access": "chatgpt_access_token",
    "chatgpt_cf_clearance": "chatgpt_cf_clearance",
    "chatgpt_user_agent": "chatgpt_user_agent",
    "claude_session": "claude_session_key",
    "claude_cf_clearance": "claude_cf_clearance",
    "claude_user_agent": "claude_user_agent",
}

# Providers whose key feeds the cached scene-gen singleton.
_SCENE_GEN_KEY_PROVIDERS = {
    "openai",
    "gemini",
    "chatgpt2api",
    "chatgpt_session",
    "chatgpt_access",
    "chatgpt_cf_clearance",
    "chatgpt_user_agent",
}

# Providers whose key feeds the cached caption singleton.
_CAPTION_KEY_PROVIDERS = {
    "openai",
    "anthropic",
    "claude_session",
    "claude_cf_clearance",
    "claude_user_agent",
}


class SaveKeyRequest(BaseModel):
    provider: Literal[
        "openai",
        "anthropic",
        "gemini",
        "chatgpt2api",
        "chatgpt_session",
        "chatgpt_access",
        "chatgpt_cf_clearance",
        "chatgpt_user_agent",
        "claude_session",
        "claude_cf_clearance",
        "claude_user_agent",
    ]
    key: str


@app.get("/admin/keys")
def admin_keys_status():
    """Returns which keys are configured (booleans only — never the actual values)."""
    return {p: bool(getattr(settings, SETTINGS_FIELD_MAP[p])) for p in ENV_VAR_MAP}


@app.post("/admin/save-key")
def admin_save_key(req: SaveKeyRequest):
    key = req.key.strip()
    if not key:
        raise HTTPException(400, "Empty key")
    env_var = ENV_VAR_MAP[req.provider]
    field = SETTINGS_FIELD_MAP[req.provider]

    upsert_env(ROOT / ".env", env_var, key)
    os.environ[env_var] = key
    setattr(settings, field, key)

    # Drop singletons so the next request re-instantiates with the fresh key.
    global _scene_gen, _caption_gen
    if req.provider in _SCENE_GEN_KEY_PROVIDERS:
        _scene_gen = None
    if req.provider in _CAPTION_KEY_PROVIDERS:
        _caption_gen = None

    return {"ok": True, "provider": req.provider}


# ---------- Admin: caption provider selection ----------

# Which engine writes captions. claude_web is the native claude.ai-web path.
CAPTION_PROVIDERS = {
    "openai": "OpenAI GPT (API key)",
    "claude": "Claude (Anthropic API key)",
    "claude_web": "Claude 网页直连 (sessionKey)",
}


class CaptionProviderRequest(BaseModel):
    provider: Literal["openai", "claude", "claude_web"]


@app.get("/admin/caption-provider")
def admin_caption_provider_get():
    return {
        "active": settings.caption_provider,
        "providers": [{"id": k, "label": v} for k, v in CAPTION_PROVIDERS.items()],
    }


@app.post("/admin/caption-provider")
def admin_caption_provider_set(req: CaptionProviderRequest):
    upsert_env(ROOT / ".env", "CAPTION_PROVIDER", req.provider)
    os.environ["CAPTION_PROVIDER"] = req.provider
    settings.caption_provider = req.provider
    # Drop the singleton so the next caption uses the newly selected engine.
    global _caption_gen
    _caption_gen = None
    return {"ok": True, "active": req.provider}


# ---------- Drafts: save / reload page parameters ----------


class SaveDraftRequest(BaseModel):
    name: str
    params: dict


@app.get("/drafts/{kind}")
def drafts_list(kind: str):
    try:
        return {"drafts": load_drafts(kind)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/drafts/{kind}")
def drafts_save(kind: str, req: SaveDraftRequest):
    try:
        return {"ok": True, "draft": save_draft(kind, req.name, req.params)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/drafts/{kind}")
def drafts_delete(kind: str, name: str):
    try:
        return {"ok": delete_draft(kind, name)}
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/categories")
def categories():
    return {"categories": list_categories()}


# ---------- Library: browse + upload references ----------

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


@app.get("/library")
def library():
    items = load_manifest()
    return {
        "items": [
            {**i, "url": f"/files/seed_scenes/{i['path']}"} for i in items
        ],
        "categories": sorted({i["category"] for i in items}),
    }


@app.post("/library/upload")
async def library_upload(
    image: UploadFile = File(...),
    category: str = Form(...),
):
    cat = re.sub(r"[^a-z0-9_]", "", category.strip().lower())
    if not cat:
        raise HTTPException(400, "Category must contain a-z / 0-9 / _")
    suffix = Path(image.filename or "").suffix.lower() or ".jpg"
    if suffix not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            400, f"Unsupported format {suffix!r}. Use jpg / png / webp."
        )

    target_dir = settings.seed_scenes_dir / cat
    target_dir.mkdir(parents=True, exist_ok=True)
    saved = save_bytes(await image.read(), suffix, target_dir)
    rel = saved.relative_to(settings.seed_scenes_dir).as_posix()

    manifest = load_manifest()
    new_item = {"path": rel, "category": cat, "tags": [], "description": ""}
    manifest.append(new_item)
    settings.library_manifest.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False)
    )
    return {"ok": True, "item": new_item}


# Registry of scene-gen providers visible to the UI. To add a new model option,
# extend the "models" list. To add a new provider, also register it in
# packages/scene_gen/__init__.py:build_scene_gen.
SCENE_GEN_REGISTRY = {
    "openai": {
        "label": "OpenAI gpt-image (官方 API)",
        "models": ["gpt-image-1", "gpt-image-2"],
    },
    "gemini": {
        "label": "Gemini 2.5 Flash Image",
        "models": ["gemini-2.5-flash-image"],
    },
    "chatgpt2api": {
        "label": "ChatGPT2API (网页直连 sessionToken / 免部署)",
        "models": ["auto", "gpt-4o", "gpt-5"],
    },
}


TRYON_GENERATOR_REGISTRY = {
    "openai": {
        "label": "OpenAI gpt-image",
        "models": ["gpt-image-2", "gpt-image-1"],
    },
    "chatgpt2api": {
        "label": "ChatGPT2API (网页直连 sessionToken / 免部署)",
        "models": ["auto", "gpt-4o", "gpt-5"],
    },
    "gemini": {
        "label": "Gemini Flash Image",
        "models": ["gemini-2.5-flash-image"],
    },
}

TRYON_CRITIC_REGISTRY = {
    "openai": {"label": "OpenAI GPT-5.5 视觉评审 (API key)"},
    "gpt_web": {"label": "GPT 网页直连视觉评审 (sessionToken)"},
    "claude_web": {"label": "Claude 网页直连视觉评审 (sessionKey)"},
}


@app.get("/models")
def list_models():
    return {
        "providers": [
            {
                "id": pid,
                "label": meta["label"],
                "models": meta["models"],
                "default_model": getattr(settings, f"{pid}_image_model"),
            }
            for pid, meta in SCENE_GEN_REGISTRY.items()
        ],
        "active_provider": settings.scene_gen_provider,
    }


# ---------- Workflow engine ----------
# Persistence reuses the generic drafts endpoints:
#   workflows  -> /drafts/workflow   (params = graph dict)
#   prompts    -> /drafts/prompt     (params = {"text": ..., "node_type": ...})


@app.get("/node-types")
def node_types():
    """Palette + per-node param schema for the editor."""
    return {"node_types": node_types_meta()}


@app.post("/workflows/run")
async def workflows_run(
    graph: str = Form(...),
    images: list[UploadFile] = File(default=[]),
):
    try:
        wf = Workflow.from_dict(json.loads(graph))
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise HTTPException(400, f"Invalid workflow graph: {e}") from e
    try:
        validate(wf, port_specs())
    except GraphError as e:
        raise HTTPException(400, str(e)) from e

    input_nodes = [n.id for n in wf.nodes if n.type == "input"]
    if not input_nodes:
        raise HTTPException(400, "Workflow needs an input node")

    pil_images = [
        Image.open(BytesIO(await f.read())).convert("RGB") for f in images
    ]
    # M1: all uploads seed the first input node.
    source_images = {input_nodes[0]: pil_images}
    run_id = start_workflow_run(wf, source_images, build_node_registry())
    return {"run_id": run_id}


@app.get("/workflows/runs/{run_id}")
def workflows_run_state(run_id: str):
    try:
        return get_run_state(run_id)
    except KeyError as e:
        raise HTTPException(404, "run not found") from e


@app.get("/tryon/config", response_model=TryOnConfigResponse)
def tryon_config():
    active_critics = {
        item.strip().lower()
        for item in settings.tryon_critics.split(",")
        if item.strip()
    }
    return {
        "generators": [
            {
                "id": pid,
                "label": meta["label"],
                "models": meta["models"],
                "default_model": _tryon_default_model(pid),
            }
            for pid, meta in TRYON_GENERATOR_REGISTRY.items()
        ],
        "critics": [
            {
                "id": pid,
                "label": meta["label"],
                "default": pid in active_critics,
            }
            for pid, meta in TRYON_CRITIC_REGISTRY.items()
        ],
        "pose_presets": POSE_PRESETS,
        "defaults": {
            "n_candidates": settings.tryon_candidates_per_round,
            "max_rounds": settings.tryon_max_rounds,
            "accept_threshold": settings.tryon_accept_threshold,
            "image_size": settings.tryon_image_size,
            "input_fidelity": settings.tryon_input_fidelity,
            "quality": settings.tryon_image_quality,
        },
        "active_provider": settings.tryon_generator_provider,
    }


@app.post("/tryon", response_model=TryOnJobResponse)
async def create_tryon_job(request: Request):
    form = await request.form()
    model_upload = form.get("model") or form.get("model_photo")
    pose_upload = form.get("pose_reference") or form.get("pose_ref")

    garment_imgs = await _read_image_uploads(
        [*form.getlist("garment"), *form.getlist("garments")],
        "garment",
    )
    model_img = await _read_image_upload(model_upload, "model")
    pose_img = (
        await _read_image_upload(pose_upload, "pose_reference")
        if _is_upload(pose_upload)
        else None
    )

    provider = _form_text(form, "provider")
    image_model = (
        _form_text(form, "image_model")
        or _form_text(form, "model_id")
        or _form_text(form, "tryon_model")
    )
    pose_directive = build_pose_directive(
        _form_text(form, "pose_preset") or "front_standing",
        _form_text(form, "pose_prompt"),
    )
    critic_names = _form_list(form, "critics")

    try:
        analyst = build_garment_analyst()
        generator = build_tryon_generator(
            provider=provider or None,
            model=image_model or None,
        )
        critics = build_critics(critic_names or None)
    except Exception as e:
        raise HTTPException(400, f"Try-on provider init failed: {e}") from e

    job_id = start_tryon_job(
        garment_images=garment_imgs,
        model_image=model_img,
        pose_reference=pose_img,
        pose_directive=pose_directive,
        analyst=analyst,
        generator=generator,
        critics=critics,
        n_candidates=_form_int(
            form,
            "n_candidates",
            settings.tryon_candidates_per_round,
            min_value=1,
            max_value=6,
        ),
        max_rounds=_form_int(
            form,
            "max_rounds",
            settings.tryon_max_rounds,
            min_value=1,
            max_value=5,
        ),
        accept_threshold=_form_int(
            form,
            "accept_threshold",
            settings.tryon_accept_threshold,
            min_value=1,
            max_value=100,
        ),
    )
    return TryOnJobResponse(job_id=job_id)


@app.get("/tryon/jobs/{job_id}")
def tryon_job(job_id: str):
    try:
        return get_job_state(job_id)
    except KeyError as e:
        raise HTTPException(404, "Try-on job not found") from e


def _tryon_default_model(provider_id: str) -> str:
    models = TRYON_GENERATOR_REGISTRY[provider_id]["models"]
    if provider_id == "gemini":
        return settings.gemini_image_model if settings.gemini_image_model in models else models[0]
    if settings.tryon_image_model in models:
        return settings.tryon_image_model
    if provider_id == "chatgpt2api" and settings.chatgpt2api_image_model in models:
        return settings.chatgpt2api_image_model
    return models[0]


def _is_upload(value) -> bool:
    return value is not None and hasattr(value, "read") and hasattr(value, "filename")


async def _read_image_upload(value, field_name: str) -> Image.Image:
    if not _is_upload(value):
        raise HTTPException(400, f"Missing image field: {field_name}")
    filename = getattr(value, "filename", "") or f"{field_name}.jpg"
    suffix = Path(filename).suffix.lower() or ".jpg"
    if suffix not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            400, f"Unsupported {field_name} format {suffix!r}. Use jpg / png / webp."
        )
    img_bytes = await value.read()
    save_bytes(img_bytes, suffix, settings.uploads_dir)
    try:
        return Image.open(BytesIO(img_bytes)).convert("RGB")
    except Exception as e:
        raise HTTPException(400, f"Invalid image field: {field_name}") from e


async def _read_image_uploads(values: list, field_name: str) -> list[Image.Image]:
    uploads = [value for value in values if _is_upload(value)]
    if not uploads:
        raise HTTPException(400, f"Missing image field: {field_name}")
    return [await _read_image_upload(upload, field_name) for upload in uploads]


def _form_text(form, key: str) -> str:
    value = form.get(key)
    if value is None or _is_upload(value):
        return ""
    return str(value).strip()


def _form_list(form, key: str) -> list[str]:
    values = form.getlist(key)
    out: list[str] = []
    for value in values:
        if _is_upload(value):
            continue
        for item in str(value).split(","):
            clean = item.strip().lower()
            if clean and clean not in out:
                out.append(clean)
    return out


def _form_int(
    form,
    key: str,
    default: int,
    *,
    min_value: int,
    max_value: int,
) -> int:
    value = _form_text(form, key)
    if not value:
        return default
    try:
        parsed = int(value)
    except ValueError as e:
        raise HTTPException(400, f"{key} must be an integer") from e
    return max(min_value, min(max_value, parsed))


@app.post("/generate-scenes", response_model=GenerateResponse)
async def generate_scenes(
    product: UploadFile = File(...),
    category: str = Form(""),
    n: int = Form(2),
    prompt_hint: str = Form(""),
    provider: str = Form(""),
    model: str = Form(""),
    reference_paths: list[str] = Form(default=[]),
):
    img_bytes = await product.read()
    save_bytes(img_bytes, Path(product.filename or "upload").suffix or ".jpg", settings.uploads_dir)
    product_img = Image.open(BytesIO(img_bytes)).convert("RGB")

    if reference_paths:
        manifest = {m["path"]: m for m in load_manifest()}
        refs = []
        for p in reference_paths:
            if p not in manifest:
                raise HTTPException(400, f"Reference not in library: {p}")
            refs.append(manifest[p])
    else:
        refs = pick_references(category=category or None, k=3)
    if not refs:
        raise HTTPException(
            400,
            "Asset library is empty. Upload references in the 资料库 tab "
            "or drop files under data/seed_scenes/<category>/ and run "
            "`python scripts/seed_library.py`.",
        )
    ref_imgs = [
        Image.open(settings.seed_scenes_dir / r["path"]).convert("RGB") for r in refs
    ]

    # Per-request override: build a fresh provider; otherwise use the cached default.
    if provider or model:
        try:
            scene_gen = build_scene_gen(provider=provider or None, model=model or None)
        except Exception as e:
            raise HTTPException(400, f"Provider init failed: {e}") from e
    else:
        scene_gen = get_scene_gen()

    try:
        generated = scene_gen.generate(
            product_img, ref_imgs, prompt_hint=prompt_hint, n=n
        )
    except Exception as e:
        raise HTTPException(500, f"Scene generation failed: {e}") from e
    if not generated:
        raise HTTPException(500, "Scene generation returned no images.")

    scene_paths = [
        str(save_pil(img, settings.generated_dir).relative_to(settings.data_dir))
        for img in generated
    ]
    return GenerateResponse(
        scene_paths=scene_paths,
        reference_paths=[r["path"] for r in refs],
    )


@app.post("/draft-caption", response_model=CaptionResponse)
async def draft_caption(
    scene: UploadFile = File(...),
    product_hint: str = Form(""),
    platform: str = Form("instagram"),
):
    img = Image.open(BytesIO(await scene.read())).convert("RGB")
    try:
        draft = get_caption_gen().draft(
            img, product_hint=product_hint, platform=platform
        )
    except Exception as e:
        raise HTTPException(500, f"Caption generation failed: {e}") from e
    return CaptionResponse(**draft)
