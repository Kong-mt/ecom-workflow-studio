from __future__ import annotations

import base64
from io import BytesIO
from typing import Callable

from openai import BadRequestError, OpenAI
from PIL import Image

from packages.scene_gen.openai_provider import _pil_to_png_buf
from packages.shared.config import settings
from packages.tryon.base import GarmentSpec, ModerationBlockedError, TryOnGenerator
from packages.tryon.prompts import build_generation_prompt, build_safety_retry_prompt

# Re-exported for back-compat: callers historically imported it from here.
__all__ = ["ModerationBlockedError", "OpenAITryOnGenerator"]


class OpenAITryOnGenerator(TryOnGenerator):
    """OpenAI-compatible image edit provider for virtual try-on."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        size: str | None = None,
        base_url: str | None = None,
    ):
        key = api_key or settings.openai_api_key
        if not key:
            raise RuntimeError("API key is not set for the OpenAI-compatible client")
        client_kwargs: dict = {"api_key": key}
        if base_url:
            client_kwargs["base_url"] = base_url
        self.client = OpenAI(**client_kwargs)
        self.model = model or settings.tryon_image_model
        self.size = size or settings.tryon_image_size

    def generate(
        self,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        spec: GarmentSpec,
        pose_directive: str,
        corrective_feedback: str = "",
        pose_reference: Image.Image | None = None,
        n: int = 1,
    ) -> list[Image.Image]:
        prompt = build_generation_prompt(
            spec,
            pose_directive,
            corrective_feedback=corrective_feedback,
            has_pose_ref=pose_reference is not None,
            garment_count=len(garment_images),
        )
        outputs: list[Image.Image] = []
        for _ in range(max(1, n)):
            resp = self._edit_once(garment_images, model_image, pose_reference, prompt)
            for item in resp.data:
                if item.b64_json:
                    outputs.append(Image.open(BytesIO(base64.b64decode(item.b64_json))))
                elif getattr(item, "url", None):
                    raise RuntimeError("Image edit returned a URL instead of b64_json")
        return outputs

    def _edit_once(
        self,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        pose_reference: Image.Image | None,
        prompt: str,
    ):
        if not garment_images:
            raise ValueError("At least one garment reference image is required")
        try:
            return self._call_edit_with_compat(
                self._edit_kwargs(garment_images, model_image, pose_reference, prompt),
                lambda: self._edit_kwargs(
                    garment_images,
                    model_image,
                    pose_reference,
                    prompt,
                ),
            )
        except BadRequestError as exc:
            if not _is_moderation_block(exc):
                raise
            safe_prompt = build_safety_retry_prompt(prompt)
            try:
                return self._call_edit_with_compat(
                    self._edit_kwargs(
                        garment_images,
                        model_image,
                        pose_reference,
                        safe_prompt,
                    ),
                    lambda: self._edit_kwargs(
                        garment_images,
                        model_image,
                        pose_reference,
                        safe_prompt,
                    ),
                )
            except BadRequestError as retry_exc:
                if _is_moderation_block(retry_exc):
                    raise ModerationBlockedError(
                        _moderation_message(retry_exc)
                    ) from retry_exc
                raise

    def _edit_kwargs(
        self,
        garment_images: list[Image.Image],
        model_image: Image.Image,
        pose_reference: Image.Image | None,
        prompt: str,
    ) -> dict:
        files = [
            _pil_to_png_buf(img, f"garment_{idx + 1}.png")
            for idx, img in enumerate(garment_images)
        ]
        files.append(_pil_to_png_buf(model_image, "model.png"))
        if pose_reference is not None:
            files.append(_pil_to_png_buf(pose_reference, "pose_reference.png"))
        kwargs = {
            "model": self.model,
            "image": files,
            "prompt": prompt,
            "size": self.size,
            "input_fidelity": settings.tryon_input_fidelity,
            "quality": settings.tryon_image_quality,
            "response_format": "b64_json",
            "n": 1,
        }
        return kwargs

    def _call_edit_with_compat(
        self,
        kwargs: dict,
        fresh_kwargs: Callable[[], dict],
    ):
        try:
            return self.client.images.edit(**kwargs)
        except BadRequestError as exc:
            if _is_moderation_block(exc):
                raise
            fallback = fresh_kwargs()
            fallback.pop("input_fidelity", None)
            fallback.pop("quality", None)
            fallback.pop("response_format", None)
            return self.client.images.edit(**fallback)


def _is_moderation_block(exc: BadRequestError) -> bool:
    text = _bad_request_text(exc).lower()
    return (
        "moderation_blocked" in text
        or "safety system" in text
        or "safety_violations" in text
    )


def _bad_request_text(exc: BadRequestError) -> str:
    body = getattr(exc, "body", None)
    return f"{exc} {body or ''}"


def _moderation_message(exc: BadRequestError) -> str:
    request_id = _request_id(exc)
    suffix = f" Request ID: {request_id}" if request_id else ""
    return (
        "OpenAI 图片安全系统拒绝了这次换装请求；已使用更保守的商品目录提示词自动重试，"
        "但仍被拦截。请换用更明确的成人全着装模特图和服装参考图，避免透明/高露肤服装、"
        "贴身内衣或泳装、挑逗姿势、裁切过近的身体局部，以及让模型年龄显得不明确的照片。"
        f"{suffix}"
    )


def _request_id(exc: BadRequestError) -> str:
    request_id = getattr(exc, "request_id", "") or ""
    body = getattr(exc, "body", None)
    if not request_id and isinstance(body, dict):
        request_id = str(body.get("request_id") or "")
    response = getattr(exc, "response", None)
    if not request_id and response is not None:
        request_id = response.headers.get("x-request-id", "")
    return request_id
