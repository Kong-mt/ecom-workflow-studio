from __future__ import annotations

from packages.shared.config import settings
from packages.tryon.base import (
    Candidate,
    GarmentAnalyst,
    GarmentSpec,
    ProgressEvent,
    QCAxisScore,
    QCReport,
    QualityCritic,
    TryOnGenerator,
    TryOnResult,
)
from packages.tryon.pipeline import run_tryon


def build_garment_analyst(model: str | None = None) -> GarmentAnalyst:
    from packages.tryon.garment_analyst import OpenAIGarmentAnalyst

    return OpenAIGarmentAnalyst(model=model or settings.tryon_analyst_model)


def build_tryon_generator(
    provider: str | None = None,
    model: str | None = None,
) -> TryOnGenerator:
    name = provider or settings.tryon_generator_provider
    if name == "openai":
        from packages.tryon.openai_generator import OpenAITryOnGenerator

        return OpenAITryOnGenerator(model=model or settings.tryon_image_model)
    if name == "chatgpt2api":
        # Native first: a ChatGPT session/access token means no relay to deploy.
        if settings.chatgpt_session_token or settings.chatgpt_access_token:
            from packages.tryon.chatgpt_generator import ChatGPTWebTryOnGenerator

            return ChatGPTWebTryOnGenerator(model=model or None)
        # Fallback: the legacy OpenAI-compatible relay.
        from packages.tryon.openai_generator import OpenAITryOnGenerator

        return OpenAITryOnGenerator(
            api_key=settings.chatgpt2api_key,
            model=settings.tryon_image_model,
            base_url=settings.chatgpt2api_base_url,
        )
    if name == "gemini":
        from packages.tryon.gemini_generator import GeminiTryOnGenerator

        return GeminiTryOnGenerator(model=model or settings.gemini_image_model)
    raise RuntimeError(f"Unknown TRYON_GENERATOR_PROVIDER: {name!r}")


def build_critics(names: list[str] | str | None = None) -> list[QualityCritic]:
    selected = parse_critic_names(names)
    critics: list[QualityCritic] = []
    for name in selected:
        if name == "claude":
            raise RuntimeError(
                "Anthropic API critics are disabled; use 'claude_web' (claude.ai 直连) or 'openai'"
            )
        elif name == "openai":
            from packages.tryon.critic import OpenAICritic

            critics.append(OpenAICritic())
        elif name == "gpt_web":
            from packages.tryon.critic import ChatGPTWebCritic

            critics.append(ChatGPTWebCritic())
        elif name == "claude_web":
            from packages.tryon.critic import ClaudeWebCritic

            critics.append(ClaudeWebCritic())
        else:
            raise RuntimeError(f"Unknown try-on critic: {name!r}")
    if not critics:
        raise RuntimeError("At least one try-on critic must be selected")
    return critics


def parse_critic_names(names: list[str] | str | None = None) -> list[str]:
    raw: list[str]
    if names is None:
        raw = settings.tryon_critics.split(",")
    elif isinstance(names, str):
        raw = names.split(",")
    else:
        raw = names
    out: list[str] = []
    for item in raw:
        clean = item.strip().lower()
        if clean and clean not in out:
            out.append(clean)
    return out


__all__ = [
    "Candidate",
    "GarmentAnalyst",
    "GarmentSpec",
    "ProgressEvent",
    "QCAxisScore",
    "QCReport",
    "QualityCritic",
    "TryOnGenerator",
    "TryOnResult",
    "build_critics",
    "build_garment_analyst",
    "build_tryon_generator",
    "parse_critic_names",
    "run_tryon",
]
