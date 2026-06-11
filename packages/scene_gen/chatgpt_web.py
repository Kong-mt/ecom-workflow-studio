"""Native ChatGPT-web client — the "chatgpt2api" path with no relay process.

Instead of pointing the OpenAI SDK at a self-hosted basketikun/chatgpt2api relay,
this talks to ``chatgpt.com/backend-api`` directly using a ChatGPT account session
token. It handles the pieces the relay used to handle for us:

  1. session cookie  -> access token   (GET /api/auth/session)
  2. sentinel chat-requirements        (POST /backend-api/sentinel/chat-requirements)
  3. proof-of-work    (SHA3-512 hashcash, openai-sentinel-proof-token header)
  4. image upload      (POST /backend-api/files  + Azure blob PUT + .../uploaded)
  5. conversation      (POST /backend-api/conversation, SSE stream)
  6. asset download    (GET /backend-api/files/{id}/download)

IMPORTANT CAVEATS (read before relying on this):
  * chatgpt.com sits behind Cloudflare. A plain Python client is frequently
    answered with HTTP 403 unless you also supply a matching ``cf_clearance``
    cookie AND the exact ``User-Agent`` it was issued to. Both are settings.
  * Some accounts/models additionally require an Arkose token, which this client
    does NOT solve. If you hit that, fall back to the relay (set CHATGPT2API_KEY +
    CHATGPT2API_BASE_URL) or switch provider.
  * This is reverse-engineered and unversioned — ChatGPT can change the protocol
    at any time. The asset extraction is deliberately tolerant (regex over the
    raw stream) so it survives minor SSE-shape changes.
"""
from __future__ import annotations

import base64
import hashlib
import json
import random
import re
import time
import uuid
from datetime import datetime
from io import BytesIO

import requests
from PIL import Image
from urllib.parse import urlparse

from packages.shared.config import settings

# ChatGPT image asset pointers look like file-service://file-XXXX or
# sediment://file_XXXX. Capture the file id from whichever scheme shows up.
_ASSET_RE = re.compile(r"(?:file-service|sediment)://(file[-_][A-Za-z0-9]+)")

_POW_CORES = [8, 12, 16, 24, 32]
_POW_SCREENS = [3000, 4000, 6000]


class ChatGPTWebError(RuntimeError):
    """Any failure talking to the ChatGPT backend (auth, cloudflare, no image)."""


class ChatGPTWebClient:
    """Stateful client for one ChatGPT account. Sync (used from worker threads)."""

    def __init__(
        self,
        session_token: str | None = None,
        access_token: str | None = None,
        cf_clearance: str | None = None,
        user_agent: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: int = 180,
    ):
        self.session_token = (session_token or settings.chatgpt_session_token or "").strip()
        self.access_token = (access_token or settings.chatgpt_access_token or "").strip()
        self.cf_clearance = (cf_clearance or settings.chatgpt_cf_clearance or "").strip()
        self.user_agent = (user_agent or settings.chatgpt_user_agent or "").strip()
        self.base_url = (base_url or settings.chatgpt_base_url).rstrip("/")
        self.model = model or settings.chatgpt_model
        self.timeout = timeout
        if not (self.session_token or self.access_token):
            raise ChatGPTWebError(
                "缺少 ChatGPT sessionToken / accessToken。请在密钥面板的「ChatGPT 网页直连」"
                "里粘贴 __Secure-next-auth.session-token。"
            )
        # These ride in latin-1 HTTP headers (cookie / Authorization); a stray
        # non-ASCII char from pasting the wrong thing would otherwise crash deep in
        # requests with an opaque "latin-1 codec" error. Fail early and clearly.
        _assert_token_value("sessionToken", self.session_token)
        _assert_token_value("accessToken", self.access_token)
        _assert_token_value("cf_clearance", self.cf_clearance)
        self._backend = f"{self.base_url}/backend-api"
        self._http = requests.Session()
        self._http.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept-Language": "en-US,en;q=0.9",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/",
                "oai-language": "en-US",
            }
        )

    # ----- cookies / auth -----

    def _cookies(self) -> dict:
        jar = {}
        if self.session_token:
            jar["__Secure-next-auth.session-token"] = self.session_token
        if self.cf_clearance:
            jar["cf_clearance"] = self.cf_clearance
        return jar

    def _ensure_access_token(self) -> None:
        if self.access_token:
            return
        try:
            resp = self._http.get(
                f"{self.base_url}/api/auth/session",
                cookies=self._cookies(),
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise ChatGPTWebError(f"连接 chatgpt.com 失败：{exc}") from exc
        if resp.status_code == 403:
            raise ChatGPTWebError(_cloudflare_hint(resp))
        if resp.status_code != 200:
            raise ChatGPTWebError(f"获取 access token 失败：HTTP {resp.status_code} {resp.text[:200]}")
        try:
            token = resp.json().get("accessToken", "")
        except ValueError:
            token = ""
        if not token:
            raise ChatGPTWebError(
                "session-token 无法换取 access token（可能已过期或未登录）。请重新复制 cookie。"
            )
        self.access_token = token

    def _auth_headers(self, extra: dict | None = None) -> dict:
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "oai-device-id": str(uuid.uuid4()),
        }
        if extra:
            headers.update(extra)
        return headers

    # ----- sentinel: chat-requirements + proof of work -----

    def _chat_requirements(self) -> tuple[str, str]:
        body = {"p": _requirements_token(self.user_agent)}
        resp = self._http.post(
            f"{self._backend}/sentinel/chat-requirements",
            headers=self._auth_headers({"Content-Type": "application/json"}),
            cookies=self._cookies(),
            json=body,
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise ChatGPTWebError(_cloudflare_hint(resp))
        if resp.status_code == 401:
            raise ChatGPTWebError("ChatGPT 鉴权失败（401）：access/session token 可能已失效。")
        if resp.status_code != 200:
            raise ChatGPTWebError(
                f"chat-requirements 失败：HTTP {resp.status_code} {resp.text[:200]}"
            )
        data = resp.json()
        req_token = data.get("token", "")
        pow_cfg = data.get("proofofwork") or {}
        if pow_cfg.get("required"):
            proof = _solve_proof_of_work(
                pow_cfg.get("seed", ""), pow_cfg.get("difficulty", ""), self.user_agent
            )
        else:
            proof = _requirements_token(self.user_agent)
        if not req_token:
            raise ChatGPTWebError("chat-requirements 未返回 token。")
        return req_token, proof

    # ----- image upload -----

    def _upload_image(self, img: Image.Image) -> dict:
        buf = BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        raw = buf.getvalue()
        file_name = f"{uuid.uuid4().hex}.png"
        create = self._http.post(
            f"{self._backend}/files",
            headers=self._auth_headers({"Content-Type": "application/json"}),
            cookies=self._cookies(),
            json={
                "file_name": file_name,
                "file_size": len(raw),
                "use_case": "multimodal",
                "timezone_offset_min": _timezone_offset_min(),
                "reset_rate_limits": False,
            },
            timeout=self.timeout,
        )
        if create.status_code != 200:
            raise ChatGPTWebError(
                f"上传图片(创建)失败：HTTP {create.status_code} {create.text[:200]}"
            )
        info = create.json()
        file_id = info.get("file_id")
        upload_url = info.get("upload_url")
        if not (file_id and upload_url):
            raise ChatGPTWebError("上传图片：未返回 file_id / upload_url。")
        put = self._http.put(
            upload_url,
            data=raw,
            headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "image/png"},
            timeout=self.timeout,
        )
        if put.status_code not in (200, 201):
            raise ChatGPTWebError(f"上传图片(PUT)失败：HTTP {put.status_code}")
        done = self._http.post(
            f"{self._backend}/files/{file_id}/uploaded",
            headers=self._auth_headers({"Content-Type": "application/json"}),
            cookies=self._cookies(),
            json={},
            timeout=self.timeout,
        )
        if done.status_code != 200:
            raise ChatGPTWebError(f"上传图片(确认)失败：HTTP {done.status_code}")
        width, height = img.size
        return {
            "file_id": file_id,
            "name": file_name,
            "size": len(raw),
            "width": width,
            "height": height,
        }

    # ----- conversation -----

    def generate(
        self,
        prompt: str,
        input_images: list[Image.Image] | None = None,
        n: int = 1,
    ) -> list[Image.Image]:
        """Run the prompt n times, returning the generated image(s).

        Empty result (no image in the reply, e.g. a content refusal) yields an
        empty list rather than an error, so callers can skip/retry gracefully.
        """
        self._ensure_access_token()
        outputs: list[Image.Image] = []
        for _ in range(max(1, n)):
            img = self._generate_once(prompt, input_images or [])
            if img is not None:
                outputs.append(img)
        return outputs

    def complete_text(
        self, prompt: str, input_images: list[Image.Image] | None = None
    ) -> str:
        """Run the prompt and return the assistant's *text* reply (not an image).

        Used by the try-on quality critic, which needs a JSON grade back rather
        than a generated image. Same upload + conversation path as generate().
        """
        self._ensure_access_token()
        resp = self._post_conversation(prompt, input_images or [])
        text = _extract_assistant_text(resp.iter_lines())
        if not text.strip():
            raise ChatGPTWebError(
                "ChatGPT 未返回文本（可能被内容策略拦截，或该模型需要 Arkose）。"
            )
        return text

    def _generate_once(self, prompt: str, input_images: list[Image.Image]) -> Image.Image | None:
        resp = self._post_conversation(prompt, input_images)
        file_id = _extract_asset_file_id(resp.iter_lines())
        if not file_id:
            return None
        return self._download_asset(file_id)

    def _post_conversation(
        self, prompt: str, input_images: list[Image.Image]
    ) -> requests.Response:
        """Upload any images, POST /conversation, and return the streaming response."""
        req_token, proof = self._chat_requirements()

        parts: list = []
        attachments: list[dict] = []
        for img in input_images:
            up = self._upload_image(img)
            parts.append(
                {
                    "content_type": "image_asset_pointer",
                    "asset_pointer": f"file-service://{up['file_id']}",
                    "size_bytes": up["size"],
                    "width": up["width"],
                    "height": up["height"],
                }
            )
            attachments.append(
                {
                    "id": up["file_id"],
                    "name": up["name"],
                    "mime_type": "image/png",
                    "width": up["width"],
                    "height": up["height"],
                }
            )
        parts.append(prompt)

        message = {
            "id": str(uuid.uuid4()),
            "author": {"role": "user"},
            "create_time": time.time(),
            "content": {
                "content_type": "multimodal_text" if input_images else "text",
                "parts": parts,
            },
            "metadata": {"attachments": attachments} if attachments else {},
        }
        body = {
            "action": "next",
            "messages": [message],
            "parent_message_id": str(uuid.uuid4()),
            "model": self.model,
            "timezone_offset_min": _timezone_offset_min(),
            "history_and_training_disabled": True,
            "conversation_mode": {"kind": "primary_assistant"},
            "force_paragen": False,
            "force_rate_limit": False,
            "websocket_request_id": str(uuid.uuid4()),
        }
        headers = self._auth_headers(
            {
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "openai-sentinel-chat-requirements-token": req_token,
                "openai-sentinel-proof-token": proof,
            }
        )
        resp = self._http.post(
            f"{self._backend}/conversation",
            headers=headers,
            cookies=self._cookies(),
            json=body,
            stream=True,
            timeout=self.timeout,
        )
        if resp.status_code == 403:
            raise ChatGPTWebError(_cloudflare_hint(resp))
        if resp.status_code != 200:
            raise ChatGPTWebError(
                f"conversation 失败：HTTP {resp.status_code} {resp.text[:300]}"
            )
        return resp

    def _download_asset(self, file_id: str) -> Image.Image:
        meta = self._http.get(
            f"{self._backend}/files/{file_id}/download",
            headers=self._auth_headers(),
            cookies=self._cookies(),
            timeout=self.timeout,
        )
        if meta.status_code != 200:
            raise ChatGPTWebError(f"获取图片下载链接失败：HTTP {meta.status_code}")
        download_url = meta.json().get("download_url")
        if not download_url:
            raise ChatGPTWebError("下载响应缺少 download_url。")
        # Newer ChatGPT hands back an auth-gated backend URL
        # (…/backend-api/estuary/content) rather than a pre-signed CDN link, and
        # returns {"detail":"File stream access denied."} (HTTP 403) if fetched
        # anonymously. Send the bearer token + cookies when the asset lives on our
        # own backend; truly external pre-signed URLs (older shape) are fetched
        # plain so we don't disturb their signature.
        same_host = urlparse(download_url).netloc == urlparse(self.base_url).netloc
        blob = self._http.get(
            download_url,
            headers=self._auth_headers() if same_host else None,
            cookies=self._cookies() if same_host else None,
            timeout=self.timeout,
        )
        if blob.status_code != 200:
            raise ChatGPTWebError(f"下载生成图失败：HTTP {blob.status_code}")
        return Image.open(BytesIO(blob.content)).convert("RGB")


# --------------------------------------------------------------------------- #
# Stream parsing
# --------------------------------------------------------------------------- #

def _extract_asset_file_id(lines) -> str | None:
    """Scan the SSE stream for the last image asset pointer.

    ChatGPT's stream shape shifts between full-message and delta/patch formats;
    rather than track it, we regex each ``data:`` line for an asset pointer and
    keep the last one seen (the final rendered image).
    """
    last: str | None = None
    for raw in lines:
        if not raw:
            continue
        line = raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else raw
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            continue
        match = _ASSET_RE.findall(line)
        if match:
            last = match[-1]
    return last


def _assistant_text_from_message(msg) -> str | None:
    """Pull the text of a full assistant message snapshot, or None if it isn't one."""
    if not isinstance(msg, dict):
        return None
    author = (msg.get("author") or {}).get("role")
    if author and author != "assistant":
        return None
    content = msg.get("content") or {}
    # Only plain text replies; skip tool/thoughts/image snapshots.
    if content.get("content_type") not in (None, "text"):
        return None
    parts = content.get("parts")
    if isinstance(parts, list):
        strs = [p for p in parts if isinstance(p, str)]
        if strs:
            return "".join(strs)
    return None


def _is_parts_path(p) -> bool:
    return p in (None, "") or "parts" in str(p)


def _extract_assistant_text(lines) -> str:
    """Reconstruct the assistant's text reply from ChatGPT's SSE stream.

    The stream alternates between full-message snapshots and incremental patch
    ops, and the shape shifts between protocol versions. We tolerate both: a
    snapshot replaces the running text; a string ``v`` append (bare, or pathed at
    ``/message/content/parts/N``) extends it. Anything unrecognised is ignored.
    """
    text = ""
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
        # 1) a full message snapshot, either bare or wrapped under "v".
        snap = _assistant_text_from_message(obj.get("message"))
        if snap is None and isinstance(obj.get("v"), dict):
            snap = _assistant_text_from_message(obj["v"].get("message"))
        if snap is not None:
            text = snap
            continue
        v = obj.get("v")
        # 2) a string delta appended to the current text part.
        if isinstance(v, str):
            if obj.get("o") in (None, "append") and _is_parts_path(obj.get("p")):
                text += v
            continue
        # 3) a batch of patch ops.
        if isinstance(v, list):
            for op in v:
                if (
                    isinstance(op, dict)
                    and isinstance(op.get("v"), str)
                    and op.get("o") in (None, "append")
                    and _is_parts_path(op.get("p"))
                ):
                    text += op["v"]
    return text.strip()


# --------------------------------------------------------------------------- #
# Proof of work (SHA3-512 hashcash). The server only re-hashes seed + our base64
# blob and checks the difficulty prefix, so the config contents need only be
# well-formed JSON — we vary two indices until the hash clears the bar.
# --------------------------------------------------------------------------- #

def _pow_config(user_agent: str) -> list:
    parse_time = datetime.now().strftime("%a %b %d %Y %H:%M:%S GMT+0000 (Coordinated Universal Time)")
    return [
        random.choice(_POW_SCREENS) + random.choice(_POW_CORES),
        parse_time,
        None,
        0,
        user_agent,
        f"{settings.chatgpt_base_url}/",
        "",
        "en-US",
        "en-US,en",
        0,
        "plugins-[object PluginArray]",
        "[object Object]",
        random.random(),
        str(uuid.uuid4()),
        "",
        "Intel Inc.",
    ]


def _solve_proof_of_work(seed: str, difficulty: str, user_agent: str, max_iters: int = 500_000) -> str:
    config = _pow_config(user_agent)
    diff_len = len(difficulty) or 6
    for i in range(max_iters):
        config[3] = i
        config[9] = i >> 1
        encoded = base64.b64encode(json.dumps(config).encode()).decode()
        digest = hashlib.sha3_512((seed + encoded).encode()).hexdigest()
        if digest[:diff_len] <= difficulty:
            return "gAAAAAB" + encoded
    # Couldn't clear the bar in time — send a fallback the server will reject
    # rather than hang the worker forever.
    fallback = base64.b64encode(f'"{seed}"'.encode()).decode()
    return "gAAAAAB" + fallback


def _requirements_token(user_agent: str) -> str:
    """Local proof attached to the chat-requirements request (trivial difficulty)."""
    encoded = base64.b64encode(json.dumps(_pow_config(user_agent)).encode()).decode()
    return "gAAAAAC" + encoded


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _assert_token_value(label: str, value: str) -> None:
    """Reject a token/cookie value that can't go in an HTTP header (non-latin-1)."""
    if not value:
        return
    try:
        value.encode("latin-1")
    except UnicodeEncodeError:
        raise ChatGPTWebError(
            f"{label} 含有非 ASCII 字符，不是有效的值——你可能把别的内容"
            f"（如 /api/auth/session 的整段 JSON）粘进来了。"
            f"请只粘贴 {label} 本身的值。"
        ) from None


def _timezone_offset_min() -> int:
    return -int(round((time.altzone if time.daylight else time.timezone) / 60))


def _cloudflare_hint(resp: requests.Response) -> str:
    return (
        f"被 Cloudflare 拦截（HTTP {resp.status_code}）。请在密钥面板补一个有效的 "
        "cf_clearance cookie，并把 User-Agent 设成签发该 cookie 的同一浏览器；"
        "或改用已运行的 chatgpt2api relay。"
    )
