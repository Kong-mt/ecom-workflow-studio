from __future__ import annotations

from typing import Any

from openai import BadRequestError


def chat_completion_json(client: Any, **kwargs: Any) -> Any:
    """Request JSON mode when supported, then retry without it for compatible relays."""
    try:
        return client.chat.completions.create(
            **kwargs,
            response_format={"type": "json_object"},
        )
    except BadRequestError as exc:
        if "response_format" not in str(exc):
            raise
        return client.chat.completions.create(**kwargs)
