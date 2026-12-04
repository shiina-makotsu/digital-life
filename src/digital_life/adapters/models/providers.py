"""供应商目录、模型能力探针和公开响应的统一格式。"""

import base64
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from cryptography.fernet import Fernet

from digital_life.adapters.channels.ports import NoRedirects, service_endpoint
from digital_life.errors import ApplicationError


@dataclass(frozen=True)
class Preset:
    label: str
    base_url: str
    dialect: str


PRESETS = {
    "custom": Preset("自定义", "", "compatible"),
    "openai": Preset("OpenAI", "https://api.openai.com/v1", "openai"),
    "google": Preset("Google Gemini", "https://generativelanguage.googleapis.com/v1beta", "google"),
    "anthropic": Preset("Anthropic", "https://api.anthropic.com/v1", "anthropic"),
    "deepseek": Preset("DeepSeek", "https://api.deepseek.com/v1", "compatible"),
    "xai": Preset("xAI / Grok", "https://api.x.ai/v1", "compatible"),
    "openrouter": Preset("OpenRouter", "https://openrouter.ai/api/v1", "compatible"),
    "groq": Preset("Groq", "https://api.groq.com/openai/v1", "compatible"),
    "siliconflow": Preset("硅基流动", "https://api.siliconflow.cn/v1", "compatible"),
    "dashscope": Preset(
        "阿里云百炼", "https://dashscope.aliyuncs.com/compatible-mode/v1", "compatible"
    ),
}

ROLES = {
    "main": "主模型",
    "hand": "手部",
    "vision": "视觉",
    "video": "视频理解",
    "audio": "音频理解",
    "memory": "记忆整理",
}


def provider_cipher(encryption_material: bytes) -> Fernet:
    # 分域派生使 API Key 的存储密钥独立于 HTTP 游标的使用场景。
    key_material = sha256(b"digital-life/model-providers/v1\x00" + encryption_material).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def provider_endpoint(value: str) -> str:
    try:
        endpoint = service_endpoint(value.strip())
        parts = urlsplit(endpoint)
        _ = parts.port
        if any(ch.isspace() or ch in "\\?#" for ch in endpoint) or (
            parts.hostname or ""
        ).lower() in {
            "169.254.169.254",
            "metadata.google.internal",
        }:
            raise ValueError
        return endpoint
    except ValueError:
        raise ApplicationError(422, "invalid_provider_url") from None


def request_json(url: str, headers: dict, payload: dict | None = None) -> dict:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    request = Request(url, data=data, headers={"Content-Type": "application/json", **headers})
    try:
        with build_opener(ProxyHandler({}), NoRedirects()).open(request, timeout=12) as response:
            raw = response.read(2_000_001)
        result = json.loads(raw) if len(raw) <= 2_000_000 else None
        if not isinstance(result, dict):
            raise ValueError
        return result
    except HTTPError as error:
        error.close()
        codes = {
            401: "provider_auth_failed",
            403: "provider_auth_failed",
            429: "provider_rate_limited",
        }
        raise ApplicationError(502, codes.get(error.code, "provider_rejected")) from None
    except (OSError, URLError, ValueError):
        # 上游响应体、请求地址和凭证均不进入错误结果或应用日志。
        raise ApplicationError(502, "provider_unavailable") from None


def auth_headers(preset: str, key: str) -> dict:
    dialect = PRESETS[preset].dialect
    if dialect == "google":
        return {"x-goog-api-key": key}
    if dialect == "anthropic":
        return {"x-api-key": key, "anthropic-version": "2023-06-01"}
    return {"Authorization": f"Bearer {key}"}


def discover_models(preset: str, url: str, key: str) -> list[dict]:
    dialect = PRESETS[preset].dialect
    models = {}
    params: dict[str, str] = {}
    for _ in range(20):
        suffix = "?" + urlencode(params) if params else ""
        result = request_json(f"{url}/models{suffix}", auth_headers(preset, key))
        entries = result.get("models" if dialect == "google" else "data")
        if not isinstance(entries, list):
            raise ApplicationError(502, "invalid_model_catalog")
        for item in entries:
            if not isinstance(item, dict):
                continue
            identifier = item.get("name" if dialect == "google" else "id")
            if isinstance(identifier, str):
                if dialect == "google":
                    identifier = identifier.removeprefix("models/")
                if not identifier.strip() or len(identifier) > 256:
                    continue
                label = item.get("displayName") or item.get("display_name") or item.get("name")
                models[identifier] = {
                    "id": identifier,
                    "label": label[:180] if isinstance(label, str) else identifier,
                }
        cursor = (
            result.get("nextPageToken")
            if dialect == "google"
            else (
                result.get("last_id") if dialect == "anthropic" and result.get("has_more") else None
            )
        )
        if not isinstance(cursor, str) or not cursor:
            break
        next_params = {"pageToken" if dialect == "google" else "after_id": cursor}
        if next_params == params:
            break
        params = next_params
    return sorted(models.values(), key=lambda item: (item["label"].casefold(), item["id"]))


@dataclass(frozen=True)
class Reply:
    text: str
    reasoning: str = ""
    reasoning_kind: str = "reasoning"


def _text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(
            block["text"]
            for block in value
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return ""


def decode_reply(preset: str, data: dict) -> Reply:
    dialect = PRESETS[preset].dialect
    if dialect == "google":
        candidates = data.get("candidates") or []
        candidate = candidates[0] if candidates and isinstance(candidates[0], dict) else {}
        content = candidate.get("content") or {}
        parts = [part for part in content.get("parts", []) if isinstance(part, dict)]
        return Reply(
            _text([part for part in parts if not part.get("thought")]).strip(),
            _text([part for part in parts if part.get("thought")]).strip()[:16000],
            "summary",
        )
    if dialect == "anthropic":
        blocks = [block for block in data.get("content", []) if isinstance(block, dict)]
        thoughts = "\n".join(
            block["thinking"]
            for block in blocks
            if block.get("type") == "thinking" and isinstance(block.get("thinking"), str)
        )
        return Reply(
            _text([block for block in blocks if block.get("type") == "text"]).strip(),
            thoughts[:16000],
            "summary",
        )
    if isinstance(data.get("output"), list):
        blocks = [block for block in data["output"] if isinstance(block, dict)]
        return Reply(
            "\n".join(
                _text(block.get("content")) for block in blocks if block.get("type") == "message"
            ).strip(),
            "\n".join(
                _text(block.get("summary")) for block in blocks if block.get("type") == "reasoning"
            ).strip()[:16000],
            "summary",
        )
    choices = data.get("choices") or []
    choice = choices[0] if choices and isinstance(choices[0], dict) else {}
    message = choice.get("message") or {}
    content = _text(message.get("content")).strip()
    # 某些兼容网关用正文前缀承载思考。只剥离开头的完整块，正文引用标签时原样保留。
    tagged = re.match(
        r"<(think|thinking|reasoning)>(.*?)</\1>\s*", content, re.DOTALL | re.IGNORECASE
    )
    reasoning = _text(message.get("reasoning_content")) or _text(message.get("reasoning"))
    if tagged:
        reasoning = reasoning or tagged[2].strip()
        content = content[tagged.end() :]
    elif re.match(r"<(?:think|thinking|reasoning)>", content, re.IGNORECASE):
        # 供应商截断思考、还未返回正文时，不将思考碎片当成对话输出。
        return Reply("", reasoning[:16000])
    return Reply(content, reasoning.strip()[:16000])


MEDIA = {
    "image": ("png", "image/png", "ORBIT", "Read the word printed in the image."),
    "video": ("mp4", "video/mp4", "LANTERN", "Read the word printed in the video."),
    "audio": ("wav", "audio/wav", "CEDAR", "Transcribe the single spoken word in the clip."),
}


def probe_model(preset: str, url: str, key: str, model: str, medium: str) -> dict:
    dialect = PRESETS[preset].dialect
    if (dialect == "anthropic" and medium != "image") or (
        dialect == "openai" and medium == "video"
    ):
        return {"status": "unsupported_transport"}
    extension, mime, expected, task = MEDIA[medium]
    encoded = base64.b64encode(
        files(__package__).joinpath("samples", f"{medium}.{extension}").read_bytes()
    ).decode()
    prompt = task + " Respond with only that word."
    output_tokens = {"google": 128, "anthropic": 32}.get(dialect, 64)
    answer, _ = media_reply(preset, url, key, model, medium, mime, encoded, prompt, output_tokens)
    verified = re.fullmatch(rf"\W*{expected}\W*", answer.text, flags=re.IGNORECASE) is not None
    return {
        "status": "verified" if verified else "not_verified",
        "reasoning": answer.reasoning,
        "reasoning_kind": answer.reasoning_kind,
    }


def media_reply(
    preset: str,
    url: str,
    key: str,
    model: str,
    medium: str,
    mime: str,
    encoded: str,
    prompt: str,
    output_tokens: int,
):
    """能力测试和正式识图复用相同的媒体协议。"""
    dialect = PRESETS[preset].dialect
    if dialect == "google":
        route = f"/models/{quote(model, safe='')}:generateContent"
        body = {
            "contents": [
                {"parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": encoded}}]}
            ],
            "generationConfig": {"maxOutputTokens": output_tokens},
        }
    elif dialect == "anthropic":
        route = "/messages"
        body = {
            "model": model,
            "max_tokens": output_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": mime, "data": encoded},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        }
    elif dialect == "openai" and medium == "image":
        route = "/responses"
        body = {
            "model": model,
            "max_output_tokens": output_tokens,
            "store": False,
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": prompt},
                        {"type": "input_image", "image_url": f"data:{mime};base64,{encoded}"},
                    ],
                }
            ],
        }
    else:
        route = "/chat/completions"
        wire_type = {"image": "image_url", "video": "video_url", "audio": "input_audio"}[medium]
        value = (
            {"data": encoded, "format": "wav"}
            if medium == "audio"
            else {"url": f"data:{mime};base64,{encoded}"}
        )
        body = {
            "model": model,
            ("max_completion_tokens" if dialect == "openai" else "max_tokens"): output_tokens,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": wire_type, wire_type: value},
                    ],
                }
            ],
        }
    result = request_json(url + route, auth_headers(preset, key), body)
    return decode_reply(preset, result), response_usage(preset, result)


def generate_reply(
    preset: str,
    url: str,
    key: str,
    model: str,
    message: str,
    output_tokens: int,
    *,
    persona: str = "",
    character_name: str = "Makotsu",
):
    system = (
        f"你是 {character_name}。根据用户本条消息简短自然地回复。"
        "尊重已有安排，只说你知道的事实，不宣称执行了没有回执的操作。"
        "描述故障时区分持续异常与恢复后再发。没有恢复证据时不要说又断了。"
    )
    if persona:
        system += "\n当前场景的人设：\n" + persona
    return request_text(preset, url, key, model, system, message, output_tokens)


def request_text(
    preset: str, url: str, key: str, model: str, system: str, message: str, output_tokens: int
):
    dialect = PRESETS[preset].dialect
    if dialect == "google":
        route = f"/models/{quote(model, safe='')}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"parts": [{"text": message}]}],
            "generationConfig": {"maxOutputTokens": output_tokens},
        }
    elif dialect == "anthropic":
        route = "/messages"
        body = {
            "model": model,
            "system": system,
            "max_tokens": output_tokens,
            "messages": [{"role": "user", "content": message}],
        }
    elif dialect == "openai":
        route = "/responses"
        body = {
            "model": model,
            "instructions": system,
            "input": message,
            "max_output_tokens": output_tokens,
            "store": False,
        }
    else:
        route = "/chat/completions"
        body = {
            "model": model,
            "max_tokens": output_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": message},
            ],
        }
    result = request_json(url + route, auth_headers(preset, key), body)
    return decode_reply(preset, result), response_usage(preset, result)


def response_usage(preset: str, data: dict) -> tuple[int, int, int] | None:
    dialect = PRESETS[preset].dialect
    usage = data.get("usageMetadata" if dialect == "google" else "usage")
    if not isinstance(usage, dict):
        return None
    if dialect == "google":
        fields = (
            usage.get("promptTokenCount"),
            usage.get("candidatesTokenCount"),
            usage.get("cachedContentTokenCount", 0),
        )
        thoughts = usage.get("thoughtsTokenCount", 0)
        if type(fields[1]) is int and type(thoughts) is int:
            fields = (fields[0], fields[1] + thoughts, fields[2])
    elif "prompt_tokens" in usage:
        details = usage.get("prompt_tokens_details") or {}
        fields = (
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
            details.get("cached_tokens", usage.get("prompt_cache_hit_tokens", 0)),
        )
    else:
        details = usage.get("input_tokens_details") or {}
        cached = details.get("cached_tokens", usage.get("cache_read_input_tokens", 0))
        inputs = usage.get("input_tokens")
        if dialect == "anthropic" and type(inputs) is int:
            inputs += sum(
                value
                for value in (cached, usage.get("cache_creation_input_tokens"))
                if type(value) is int
            )
        fields = (inputs, usage.get("output_tokens"), cached)
    if (
        all(type(value) is int and 0 <= value <= 1_000_000 for value in fields)
        and fields[2] <= fields[0]
    ):
        return fields
    return None
