"""OpenAI 官方开源应用授权与 ChatGPT 套餐推理协议。"""

import base64
import json
import secrets
from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPException
from time import monotonic, time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from digital_life.adapters.channels.ports import NoRedirects
from digital_life.adapters.models.providers import Reply, decode_reply
from digital_life.errors import ApplicationError

ISSUER = "https://auth.openai.com"
AUTH = ISSUER + "/api/accounts"
API = "https://api.openai.com/v1"
DYNAMIC_CLIENT = "dynamic_agent_client"
PLAN_SCOPES = {"chatgpt.tokens.use.direct", "resource.invoke"}
SCOPES = "openid profile email offline_access chatgpt.tokens.use.direct resource.invoke"
REQUEST_LIMIT = 2_000_000
PROVIDER_ERRORS = {
    "subscription_sharing_user_not_eligible": (403, "chatgpt_plan_ineligible"),
    "subscription_sharing_usage_limit_exceeded": (429, "chatgpt_plan_limit"),
    "subscription_sharing_unsupported_capability": (400, "chatgpt_plan_unsupported"),
    "chatpass_v2_scope_not_authorized": (403, "chatgpt_plan_permission"),
    "chatpass_v2_invalid_authorization_context": (403, "chatgpt_plan_permission"),
    "invalid_grant": (409, "chatgpt_plan_sign_in_required"),
}


@dataclass(frozen=True)
class SignIn:
    redirect: str
    client_id: str = DYNAMIC_CLIENT
    subject: str = ""
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    nonce: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(48), repr=False)
    deadline: float = field(default_factory=lambda: monotonic() + 600)

    def url(self, host_id: str) -> str:
        challenge = base64.urlsafe_b64encode(sha256(self.verifier.encode()).digest())
        parameters = {
            "client_id": self.client_id,
            "ext_agent_host_id": host_id,
            "redirect_uri": self.redirect,
            "response_type": "code",
            "scope": SCOPES,
            "resource": API,
            "state": self.state,
            "nonce": self.nonce,
            "code_challenge": challenge.decode().rstrip("="),
            "code_challenge_method": "S256",
        }
        if self.client_id == DYNAMIC_CLIENT:
            parameters["agent_name_hint"] = "Digital Life"
        return AUTH + "/authorize?" + urlencode(parameters)


def service_error(code: str, status: int = 502) -> ApplicationError:
    if code in PROVIDER_ERRORS:
        return ApplicationError(*PROVIDER_ERRORS[code])
    if status == 429:
        return ApplicationError(429, "chatgpt_plan_limit")
    if status == 401:
        return ApplicationError(409, "chatgpt_plan_sign_in_required")
    return ApplicationError(502, "chatgpt_plan_unavailable")


def _open(request: Request):
    # OAuth 凭证仅提交给官方固定地址，重定向时不会转发请求。
    try:
        return build_opener(NoRedirects()).open(request, timeout=20)
    except HTTPError as error:
        with error:
            try:
                value = json.loads(error.read(16_384))
                detail = value.get("error") if isinstance(value, dict) else None
                code = detail.get("code") if isinstance(detail, dict) else detail
            except (ValueError, OSError, HTTPException):
                code = None
        raise service_error(code if isinstance(code, str) else "", error.code) from None
    except (URLError, OSError, HTTPException):
        raise service_error("") from None


def _json(request: Request) -> dict:
    try:
        with _open(request) as response:
            data = response.read(REQUEST_LIMIT + 1)
            if not data:
                return {}
            value = json.loads(data)
            if not isinstance(value, dict) or len(data) > REQUEST_LIMIT:
                raise ValueError
            return value
    except (OSError, ValueError, HTTPException):
        raise service_error("") from None


def _post(url: str, data: dict) -> dict:
    return _json(
        Request(
            url,
            data=urlencode(data).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    )


def _decode(value: str) -> bytes:
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def _identity(token: str, client_id: str, nonce: str) -> dict:
    try:
        header, payload, signature = token.split(".")
        fields = json.loads(_decode(header))
        if fields["alg"] != "RS256" or not isinstance(fields["kid"], str):
            raise ValueError
        keys = _json(Request(ISSUER + "/.well-known/jwks.json"))
        key = next(k for k in keys["keys"] if k["kid"] == fields["kid"] and k["kty"] == "RSA")
        public_key = rsa.RSAPublicNumbers(
            int.from_bytes(_decode(key["e"]), "big"), int.from_bytes(_decode(key["n"]), "big")
        ).public_key()
        public_key.verify(
            _decode(signature), f"{header}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256()
        )
        claims = json.loads(_decode(payload))
        audience = claims["aud"]
        matches = audience == client_id or (
            isinstance(audience, list)
            and client_id in audience
            and (len(audience) == 1 or claims.get("azp") == client_id)
        )
        if (
            not matches
            or claims.get("azp", client_id) != client_id
            or claims["iss"] != ISSUER
            or claims["nonce"] != nonce
            or claims["exp"] <= time()
            or claims.get("nbf", 0) > time()
            or not isinstance(claims["sub"], str)
            or not claims["sub"]
        ):
            raise ValueError
        return claims
    except (ValueError, TypeError, KeyError, AttributeError, StopIteration, InvalidSignature):
        raise ApplicationError(403, "chatgpt_plan_invalid_identity") from None


def _credentials(data: dict, previous: dict | None = None) -> dict:
    scopes = data.get("scope")
    granted = (previous or {}).get("scopes", []) if scopes is None else scopes
    if isinstance(granted, str):
        granted = granted.split()
    if (
        not isinstance(granted, list)
        or not all(isinstance(scope, str) for scope in granted)
        or not PLAN_SCOPES.issubset(granted)
    ):
        raise ApplicationError(403, "chatgpt_plan_permission")
    access, refresh, expiry = (data.get(k) for k in ("access_token", "refresh_token", "expires_in"))
    if (
        not isinstance(access, str)
        or not access
        or not isinstance(refresh, str)
        or not refresh
        or type(expiry) is not int
        or expiry <= 0
        or str(data.get("token_type", "")).lower() != "bearer"
    ):
        raise service_error("")
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_at": time() + expiry,
        "scopes": granted,
    }


def exchange(attempt: SignIn, issued_id: str, code: str) -> dict:
    data = _post(
        AUTH + "/oauth/token",
        {
            "grant_type": "authorization_code",
            "client_id": issued_id,
            "code": code,
            "redirect_uri": attempt.redirect,
            "code_verifier": attempt.verifier,
            "resource": API,
        },
    )
    identity = _identity(data.get("id_token", ""), issued_id, attempt.nonce)
    if attempt.subject and attempt.subject != identity["sub"]:
        raise ApplicationError(403, "chatgpt_plan_invalid_identity")
    email = identity.get("email") if identity.get("email_verified") else None
    return {
        "client_id": issued_id,
        "subject": identity["sub"],
        "email": email[:320] if isinstance(email, str) else "",
        **_credentials(data),
    }


def refresh(profile: dict) -> dict:
    data = _post(
        AUTH + "/oauth/token",
        {
            "grant_type": "refresh_token",
            "client_id": profile["client_id"],
            "refresh_token": profile["refresh_token"],
            "resource": API,
        },
    )
    return {**profile, **_credentials(data, profile)}


def revoke(profile: dict) -> None:
    _post(
        AUTH + "/oauth/revoke",
        {
            "token": profile["refresh_token"],
            "token_type_hint": "refresh_token",
            "client_id": profile["client_id"],
        },
    )


def catalog(token: str) -> list[dict]:
    value = _json(Request(API + "/models", headers={"Authorization": "Bearer " + token}))
    items = value.get("models")
    if not isinstance(items, list):
        raise service_error("")
    return [
        {"id": model["slug"], "label": model.get("display_name") or model["slug"]}
        for model in items
        if isinstance(model, dict)
        and model.get("visibility") == "list"
        and isinstance(model.get("slug"), str)
        and (not model.get("display_name") or isinstance(model["display_name"], str))
    ]


def respond(token: str, model: str, instructions: str, prompt: str) -> Reply:
    # 该授权只支持流式 Responses。收到完成事件后才把完整输出交给界面。
    request = Request(
        API + "/responses",
        data=json.dumps(
            {
                "model": model,
                "instructions": instructions,
                "input": [{"role": "user", "content": prompt}],
                "stream": True,
                "store": False,
            }
        ).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
    )
    try:
        size = 0
        deadline = monotonic() + 60
        with _open(request) as stream:
            while line := stream.readline(REQUEST_LIMIT + 1):
                size += len(line)
                if size > REQUEST_LIMIT or monotonic() > deadline:
                    break
                if not line.startswith(b"data:") or line.strip() == b"data: [DONE]":
                    continue
                event = json.loads(line[5:])
                if event.get("type") == "response.completed":
                    return decode_reply("openai", event["response"])
                if event.get("type") in {"error", "response.failed", "response.incomplete"}:
                    error = event.get("response", {}).get("error") or event
                    raise service_error(error.get("code", ""))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, HTTPException):
        raise service_error("") from None
    raise service_error("")
