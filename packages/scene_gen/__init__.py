"""Scene-generation provider factory.

Selects an implementation based on `settings.scene_gen_provider`. Add new providers
here AND register an env value in `Settings.scene_gen_provider`. Provider classes
must inherit `SceneGenProvider` and implement `.generate(...)` per `base.py`.
"""
from __future__ import annotations

from packages.scene_gen.base import SceneGenProvider
from packages.shared.config import settings


def build_scene_gen(
    provider: str | None = None,
    model: str | None = None,
) -> SceneGenProvider:
    """Build a provider. Args fall back to env defaults when omitted."""
    name = provider or settings.scene_gen_provider
    if name == "openai":
        from packages.scene_gen.openai_provider import OpenAISceneGen
        return OpenAISceneGen(model=model or None)
    if name == "gemini":
        from packages.scene_gen.gemini_provider import GeminiSceneGen
        return GeminiSceneGen(model=model or None)
    if name == "chatgpt2api":
        # Native first: a ChatGPT session/access token means we talk to chatgpt.com
        # directly — no relay process to deploy.
        if settings.chatgpt_session_token or settings.chatgpt_access_token:
            from packages.scene_gen.chatgpt_provider import ChatGPTWebSceneGen
            return ChatGPTWebSceneGen(model=model or None)
        # Fallback: the legacy OpenAI-compatible relay (basketikun/chatgpt2api).
        from packages.scene_gen.openai_provider import OpenAISceneGen
        return OpenAISceneGen(
            api_key=settings.chatgpt2api_key,
            model=settings.chatgpt2api_image_model,
            base_url=settings.chatgpt2api_base_url,
        )
    raise RuntimeError(f"Unknown SCENE_GEN_PROVIDER: {name!r}")


__all__ = ["SceneGenProvider", "build_scene_gen"]
