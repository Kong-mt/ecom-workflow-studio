"""Native claude.ai web client — the "claude_web" caption path (no API key).

Instead of calling ``api.anthropic.com`` with an ANTHROPIC_API_KEY, this talks to
``claude.ai/api`` directly using a claude.ai account session cookie (``sessionKey``).
It handles the pieces the official SDK would otherwise handle for us:

  1. session cookie  -> organization uuid   (GET /api/organizations)
  2. create a throw-away conversation        (POST /api/organizations/{org}/chat_conversations)
  3. optional image upload                   (POST /api/{org}/upload  -> file_uuid)
  4. completion (SSE stream of text deltas)  (POST .../{conv}/completion)
  5. cleanup: delete the conversation        (DELETE .../{conv})

This is the text/vision sibling of ``packages/scene_gen/chatgpt_web.py``.

IMPORTANT CAVEATS (read before relying on this):
  * claude.ai sits behind Cloudflare. A plain Python client is frequently answered
    with HTTP 403 unless you also supply a matching ``cf_clearance`` cookie AND the
    exact ``User-Agent`` it was issued to. Both are settings.
  * This is reverse-engineered and unversioned — claude.ai can change the protocol
    (especially the upload endpoint and the SSE event shape) at any time. The text
    extraction is deliberately tolerant so it survives minor stream-shape changes.
  * It cannot be verified offline. If it breaks, switch CAPTION_PROVIDER back to
    ``openai`` or ``claude`` (the official API).
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from io import BytesIO

import requests
from PIL import Image

from packages.shared.config import settings

# A fixed root parent id that claude.ai uses for the first message in a thread.
_ROOT_PARENT_UUID = "00000000-0000-4000-8000-000000000000"


class ClaudeWebError(RuntimeError):
    """Any failure talking to the claude.ai backend (auth, cloudflare, empty reply)."""


class ClaudeWebClient:
    """Stateful client for one claude.ai account. Sync (used from request handlers)."""

    def __init__(
        self,
        session_key: str | None = None,
        org_id: str | None = None,
        cf_clearance: str | None = None,
        user_agent: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int = 180,
    ):
        self.session_key = (session_key or settings.claude_session_key or "").strip()
        self.org_id = (org_id or settings.claude_org_id or "").strip()
        self.cf_clearance = (cf_clearance or settings.claude_cf_clearance or "").strip()
        self.user_agent = (user_agent or settings.claude_user_agent or "").strip()
        self.base_url = (base_url or settings.claude_base_url).rstrip("/")
        self.model = (model if model is not None else settings.claude_web_model) or ""
        self.timeout = timeout
        if not self.session_key:
            raise ClaudeWebError(
                "缺少 claude.ai sessionKey。请在密钥面板的「Claude 网页直连」里粘贴 "
                "sessionKey（sk-ant-sid01-… 开头的 cookie 值）。"
            )
        if not self.session_key.startswith("sk-ant-sid01-"):
            raise ClaudeWebError(
                "sessionKey 格式不对：claude.ai 的 sessionKey 以 sk-ant-sid01- 开头。"
                "你粘贴的可能是别的内容（例如 /api/organizations 的 JSON 响应或整段 cookie 导出）。"
                "请在浏览器 Cookie 里复制 sessionKey 的原始值。"
            )
        # Cookie values are sent in a latin-1 HTTP header; a stray non-ASCII char
        # (usually from pasting the wrong thing) would otherwise crash deep inside
        # requests with an opaque "latin-1 codec" error. Fail early and clearly.
        _assert_cookie_value("sessionKey", self.session_key)
        if self.cf_clearance:
            _assert_cookie_value("cf_clearance", self.cf_clearance)
        self._api = f"{self.base_url}/api"
        self._http = requests.Session()
        self._http.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Language": "en-US,en;q=0.9",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/",
                "anthropic-client-platform": "web_claude_ai",
            }
        )

    # ----- cookies -----

    def _cookies(self) -> dict:
        jar = {"sessionKey": self.session_key}
        if self.cf_clearance:
            jar["cf_clearance"] = self.cf_clearance
        return jar

    # ----- organization -----

    def _ensure_org(self) -> str:
        if self.org_id:
            return self.org_id
        try:
            resp = self._http.get(
                f"{self._api}/organizations",
                cookies=self._cookies(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ClaudeWebError(f"连接 claude.ai 失败：{exc}") from exc
        if resp.status_code == 403:
            raise ClaudeWebError(_cloudflare_hint(resp))
        if resp.status_code in (401, 419):
            raise ClaudeWebError(
                "sessionKey 鉴权失败（可能已过期或未登录）。请重新从浏览器复制 sessionKey。"
            )
        if resp.status_code != 200:
            raise ClaudeWebError(
                f"获取 organization 失败：HTTP {resp.status_code} {resp.text[:200]}"
            )
        try:
            orgs = resp.json()
        except ValueError:
            orgs = []
        if not isinstance(orgs, list) or not orgs:
            raise ClaudeWebError("claude.ai 未返回任何 organization（账号是否可用？）。")
        # Prefer an org that can actually chat; fall back to the first one.
        chat_org = next(
            (o for o in orgs if "chat" in (o.get("capabilities") or [])),
            orgs[0],
        )
        self.org_id = chat_org.get("uuid", "")
        if not self.org_id:
            raise ClaudeWebError("organization 响应缺少 uuid。")
        return self.org_id

    # ----- conversation lifecycle -----

    def _create_conversation(self, org: str) -> str:
        conv_uuid = str(uuid.uuid4())
        resp = self._http.post(
            f"{self._api}/organizations/{org}/chat_conversations",
            cookies=self._cookies(),
            headers={"Content-Type": "application/json"},
            json={"uuid": conv_uuid, "name": ""},
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise ClaudeWebError(_cloudflare_hint(resp))
        if resp.status_code not in (200, 201):
            raise ClaudeWebError(
                f"创建会话失败：HTTP {resp.status_code} {resp.text[:200]}"
            )
        try:
            return resp.json().get("uuid", conv_uuid)
        except ValueError:
            return conv_uuid

    def _delete_conversation(self, org: str, conv: str) -> None:
        # Best-effort cleanup so we don't litter the account with throw-away chats.
        try:
            self._http.delete(
                f"{self._api}/organizations/{org}/chat_conversations/{conv}",
                cookies=self._cookies(),
                timeout=self.timeout,
            )
        except requests.RequestException:
            pass

    # ----- image upload -----

    def _upload_image(self, org: str, img: Image.Image) -> str:
        """Upload an image and return its file_uuid for use in `files`.

        This endpoint is the most brittle part of the protocol; if claude.ai
        changed it, we surface a clear error rather than silently dropping the
        image (a vision caption with no image would be garbage).
        """
        buf = BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        files = {
            "file": (f"{uuid.uuid4().hex}.png", buf.getvalue(), "image/png"),
        }
        resp = self._http.post(
            f"{self._api}/{org}/upload",
            cookies=self._cookies(),
            data={"orgUuid": org},
            files=files,
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise ClaudeWebError(_cloudflare_hint(resp))
        if resp.status_code not in (200, 201):
            raise ClaudeWebError(
                f"上传图片失败：HTTP {resp.status_code} {resp.text[:200]}"
            )
        try:
            info = resp.json()
        except ValueError as exc:
            raise ClaudeWebError("上传图片：响应不是 JSON。") from exc
        file_uuid = info.get("file_uuid") or info.get("uuid") or ""
        if not file_uuid:
            raise ClaudeWebError("上传图片：响应缺少 file_uuid。")
        return file_uuid

    # ----- completion -----

    def complete(
        self,
        prompt: str,
        images: list[Image.Image] | None = None,
    ) -> str:
        """Send one prompt (+ optional images, in order) and return the text reply."""
        org = self._ensure_org()
        files: list[str] = [self._upload_image(org, img) for img in (images or [])]
        conv = self._create_conversation(org)
        try:
            return self._stream_completion(org, conv, prompt, files)
        finally:
            self._delete_conversation(org, conv)

    def _stream_completion(
        self, org: str, conv: str, prompt: str, files: list[str]
    ) -> str:
        body = {
            "prompt": prompt,
            "parent_message_uuid": _ROOT_PARENT_UUID,
            "timezone": _timezone(),
            "attachments": [],
            "files": files,
            "rendering_mode": "messages",
        }
        if self.model:
            body["model"] = self.model
        resp = self._http.post(
            f"{self._api}/organizations/{org}/chat_conversations/{conv}/completion",
            cookies=self._cookies(),
            headers={
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
            },
            json=body,
            stream=True,
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise ClaudeWebError(_cloudflare_hint(resp))
        if resp.status_code == 401:
            raise ClaudeWebError("claude.ai 鉴权失败（401）：sessionKey 可能已失效。")
        if resp.status_code != 200:
            raise ClaudeWebError(
                f"completion 失败：HTTP {resp.status_code} {resp.text[:300]}"
            )
        text = _extract_completion_text(resp.iter_lines())
        if not text.strip():
            raise ClaudeWebError(
                "claude.ai 没有返回文本（可能被内容策略拦截或模型不可用）。"
            )
        return text


# --------------------------------------------------------------------------- #
# Stream parsing
# --------------------------------------------------------------------------- #

def _extract_completion_text(lines) -> str:
    """Concatenate the assistant text from claude.ai's SSE stream.

    claude.ai's stream shape has shifted over time between a flat
    ``{"type":"completion","completion":" text"}`` event and the Anthropic
    ``content_block_delta`` shape. Rather than track which is live, we pull text
    from whichever field a ``data:`` line carries and concatenate in order.
    """
    chunks: list[str] = []
    for raw in lines:
        if not raw:
            continue
        line = raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else raw
        line = line.strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        if obj.get("type") == "error":
            detail = obj.get("error") or obj.get("message") or obj
            raise ClaudeWebError(f"claude.ai 返回错误：{detail}")
        piece = obj.get("completion")
        if not piece:
            delta = obj.get("delta")
            if isinstance(delta, dict):
                piece = delta.get("text")
        if piece:
            chunks.append(piece)
    return "".join(chunks)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _assert_cookie_value(label: str, value: str) -> None:
    """Reject a cookie value that can't go in an HTTP header (non-latin-1)."""
    try:
        value.encode("latin-1")
    except UnicodeEncodeError:
        raise ClaudeWebError(
            f"{label} 含有非 ASCII 字符，不是有效的 Cookie 值——你可能把别的内容"
            f"（如 JSON 响应或整段 cookie 导出）粘进来了。"
            f"请只粘贴浏览器 Cookie 里 {label} 的原始值。"
        ) from None


def _timezone() -> str:
    try:
        # zoneinfo-backed tzinfo exposes the IANA key; offset-only tzinfo does not.
        return datetime.now().astimezone().tzinfo.key  # type: ignore[attr-defined]
    except Exception:
        return "UTC"


def _cloudflare_hint(resp: requests.Response) -> str:
    return (
        f"被 Cloudflare 拦截（HTTP {resp.status_code}）。请在密钥面板补一个有效的 "
        "cf_clearance cookie，并把 User-Agent 设成签发该 cookie 的同一浏览器；"
        "或改用官方 API（CAPTION_PROVIDER=claude，填 ANTHROPIC_API_KEY）。"
    )
