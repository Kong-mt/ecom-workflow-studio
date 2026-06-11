from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    # --- Provider selection ---
    # Switch the scene generator without code changes.
    scene_gen_provider: Literal["openai", "gemini", "chatgpt2api"] = "openai"
    # claude     = official api.anthropic.com (needs ANTHROPIC_API_KEY)
    # claude_web = native claude.ai web session (paste sessionKey, no API key)
    caption_provider: Literal["openai", "claude", "claude_web"] = "openai"
    tryon_generator_provider: Literal["openai", "gemini", "chatgpt2api"] = "openai"

    # --- API keys ---
    openai_api_key: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    # chatgpt2api is a self-hosted OpenAI-compatible relay (basketikun/chatgpt2api)
    # that proxies ChatGPT web sessions. The "key" here authenticates against the
    # relay, NOT against OpenAI directly. Kept as a fallback — the native path below
    # talks to ChatGPT directly and needs no relay.
    chatgpt2api_key: str = ""
    chatgpt2api_base_url: str = "http://127.0.0.1:8010/v1"

    # --- ChatGPT web (native chatgpt2api — no relay process needed) ---
    # Paste the ChatGPT account session cookie and we talk to chatgpt.com directly.
    # chatgpt_session_token = value of the `__Secure-next-auth.session-token` cookie.
    chatgpt_session_token: str = ""
    # Optional: a pre-resolved access token (skips the session->access exchange).
    chatgpt_access_token: str = ""
    # Cloudflare often gates chatgpt.com — paste the `cf_clearance` cookie and the
    # exact User-Agent of the browser it was issued to, or requests get a 403.
    chatgpt_cf_clearance: str = ""
    chatgpt_user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    chatgpt_base_url: str = "https://chatgpt.com"
    # Chat model that triggers the image tool; image gen has no separate model id.
    chatgpt_model: str = "auto"

    # --- Claude web (Anthropic 网页直连 — no API key needed) ---
    # Paste the claude.ai account session cookie and we talk to claude.ai directly.
    # claude_session_key = value of the `sessionKey` cookie (starts with sk-ant-sid01-).
    claude_session_key: str = ""
    # Optional: pin the organization uuid (otherwise resolved from /api/organizations).
    claude_org_id: str = ""
    # Cloudflare often gates claude.ai — paste the `cf_clearance` cookie and the exact
    # User-Agent of the browser it was issued to, or requests get a 403.
    claude_cf_clearance: str = ""
    claude_user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
    claude_base_url: str = "https://claude.ai"
    # Empty = let claude.ai use the account's default model.
    claude_web_model: str = ""

    # --- Model IDs (per-provider, overridable via env) ---
    openai_image_model: str = "gpt-image-1"
    gemini_image_model: str = "gemini-2.5-flash-image"
    chatgpt2api_image_model: str = "gpt-image-2"
    caption_model: str = "gpt-5.5"

    # --- Try-on pipeline ---
    tryon_image_model: str = "gpt-image-2"
    tryon_image_size: str = "1024x1536"
    tryon_input_fidelity: Literal["high", "low"] = "high"
    tryon_image_quality: Literal["high", "medium", "low", "auto"] = "high"
    tryon_analyst_model: str = "gpt-5.5"
    tryon_critics: str = "openai"
    tryon_claude_critic_model: str = "claude-sonnet-4-5"
    tryon_openai_critic_model: str = "gpt-5.5"
    tryon_candidates_per_round: int = 3
    tryon_max_rounds: int = 2
    tryon_accept_threshold: int = 85
    tryon_gate_garment_fidelity: int = 80
    tryon_gate_anatomy: int = 80
    tryon_gate_realism: int = 75

    # --- Server ---
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # --- Filesystem layout ---
    data_dir: Path = ROOT / "data"
    uploads_dir: Path = ROOT / "data" / "uploads"
    generated_dir: Path = ROOT / "data" / "generated"
    seed_scenes_dir: Path = ROOT / "data" / "seed_scenes"
    tryon_dir: Path = ROOT / "data" / "tryon"
    workflow_runs_dir: Path = ROOT / "data" / "workflow_runs"

    @property
    def library_manifest(self) -> Path:
        return self.seed_scenes_dir / "manifest.json"


settings = Settings()
for d in (
    settings.uploads_dir,
    settings.generated_dir,
    settings.seed_scenes_dir,
    settings.tryon_dir,
    settings.workflow_runs_dir,
):
    d.mkdir(parents=True, exist_ok=True)
