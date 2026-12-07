"""角色所有者对 ChatGPT 套餐的显式授权和推理入口。"""

import json
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import Field

from digital_life.adapters.models import chatgpt_oauth as oauth
from digital_life.adapters.models.chatgpt_plan import ChatGPTPlan
from digital_life.adapters.models.persona_recognition import (
    parse_recognition,
    recognition_fields,
    recognition_instructions,
)
from digital_life.adapters.models.windows_vault import portable_key
from digital_life.adapters.storage.personas import effective_persona
from digital_life.api.console_auth import COOKIE, ConsoleSessions, digest
from digital_life.api.model_settings import Form
from digital_life.cognition.persona import Persona
from digital_life.cognition.persona_fields import DEFAULT_FIELDS, recognize_locally
from digital_life.errors import ApplicationError
from digital_life.portable_storage import PortableStorage, StorageError

PATH = "/console/api/chatgpt"
CALLBACK = "/auth/chatgpt/callback"
CLIENT_PATTERN = r"^oaiapp_[A-Za-z0-9_-]{1,160}$"


@dataclass
class Pending:
    sign_in: oauth.SignIn
    fingerprint: bytes
    exchanging: bool = False


class StartForm(Form):
    client_id: str | None = Field(default=None, pattern=CLIENT_PATTERN)


class AccountForm(Form):
    client_id: str = Field(pattern=CLIENT_PATTERN)


class ModelForm(AccountForm):
    model: str = Field(min_length=1, max_length=200)


class PromptForm(AccountForm):
    text: str = Field(min_length=1, max_length=2000)


class RecognitionForm(AccountForm):
    text: str = Field(min_length=1, max_length=12000)


class RecoveryForm(Form):
    directory: str = Field(min_length=1, max_length=2048)


def recovery_cursor(directory: str) -> bytes:
    path = Path(directory.strip().strip('"'))
    if not path.is_absolute() or str(path).startswith("\\\\"):
        raise ApplicationError(422, "chatgpt_plan_recovery_directory")
    try:
        data = path if (path / ".env").is_file() else PortableStorage(path).current()
        config = (data / ".env").resolve(strict=True)
        if str(config).startswith("\\\\") or config.stat().st_size > 65536:
            raise ValueError
        for line in config.read_text(encoding="utf-8-sig").splitlines():
            match = re.fullmatch(
                r"\s*DL_CURSOR_KEY\s*=\s*[\"']?([A-Za-z0-9_-]{43}=)[\"']?\s*", line
            )
            if match:
                return match[1].encode("ascii")
    except (OSError, StorageError, ValueError):
        pass
    raise ApplicationError(422, "chatgpt_plan_recovery_directory")


def loopback(request: Request) -> bool:
    return (
        request.url.scheme == "http"
        and request.url.hostname == "127.0.0.1"
        and request.client is not None
        and request.client.host == "127.0.0.1"
    )


def scope_for(session: dict) -> str:
    return json.dumps([session["subject_id"], session["character_id"]])


def mount_chatgpt_plan(app: FastAPI, sessions: ConsoleSessions, require_session) -> None:
    browser = Depends(require_session)
    settings = sessions.settings
    legacy = ChatGPTPlan(settings.chatgpt_plan_dir, settings.cursor_key)
    shared = (
        sys.platform == "win32"
        and settings.portable_home is not None
        and settings.local_console_dir is not None
        and settings.chatgpt_plan_dir is None
    )

    @lru_cache(maxsize=1)
    def local_plan() -> ChatGPTPlan:
        if not shared:
            return legacy
        directory = legacy.path.parent.parent / "windows-user"
        return ChatGPTPlan(directory, portable_key(directory))

    def plan_for(scope: str) -> ChatGPTPlan:
        plan = local_plan()
        if shared:
            plan.import_legacy(scope, legacy)
        return plan

    pending: dict[str, Pending] = {}
    lock = Lock()
    persona_path = sessions.settings.persona_path
    fallback = Persona.load(persona_path) if persona_path else Persona.from_fields(DEFAULT_FIELDS)

    def authorized_local(request: Request, session: dict = browser) -> str:
        if not loopback(request):
            raise ApplicationError(403, "chatgpt_plan_local_console_required")
        return scope_for(session)

    local = Depends(authorized_local)

    @app.get(PATH, include_in_schema=False)
    def status(request: Request, response: Response, session: dict = browser) -> dict:
        response.headers["Cache-Control"] = "no-store"
        if not loopback(request):
            return {"available": False}
        scope = scope_for(session)
        return {"available": True, "can_recover": shared, **plan_for(scope).status(scope)}

    @app.post(PATH + "/recover", include_in_schema=False)
    def recover(form: RecoveryForm, response: Response, scope: str = local) -> dict:
        response.headers["Cache-Control"] = "no-store"
        if not shared:
            raise ApplicationError(404, "not_found")
        source = ChatGPTPlan(None, recovery_cursor(form.directory))
        if not plan_for(scope).import_legacy(scope, source):
            raise ApplicationError(409, "chatgpt_plan_recovery_missing")
        return {"recovered": True}

    @app.post(PATH + "/start", include_in_schema=False)
    def start(request: Request, response: Response, form: StartForm, scope: str = local) -> dict:
        response.headers["Cache-Control"] = "no-store"
        redirect = f"http://{request.url.netloc}{CALLBACK}"
        plan = plan_for(scope)
        attempt = plan.sign_in(scope, form.client_id, redirect)
        url = attempt.url(plan.host_id())
        with lock:
            for key, item in tuple(pending.items()):
                if item.sign_in.deadline < monotonic():
                    pending.pop(key)
            pending[scope] = Pending(attempt, digest(request.cookies[COOKIE].encode()))
        return {"authorization_url": url}

    @app.get(CALLBACK, include_in_schema=False)
    def callback(request: Request) -> Response:
        query = request.query_params
        # 访问日志和跳转位置不应包含授权码。
        request.scope["query_string"] = b""
        if not loopback(request):
            raise ApplicationError(403, "chatgpt_plan_local_console_required")
        state = query.get("state")
        with lock:
            match = next(
                ((key, item) for key, item in pending.items() if item.sign_in.state == state), None
            )
            if match is None or match[1].exchanging or match[1].sign_in.deadline < monotonic():
                raise ApplicationError(400, "chatgpt_plan_state_invalid")
            scope, item = match
            item.exchanging = True
        attempt = item.sign_in
        result = "failed"
        try:
            if query.get("error"):
                result = "declined"
            else:
                code = query.get("code", "")
                issued = query.get("client_id") or attempt.client_id
                session = sessions.session_by_digest(item.fingerprint)
                if (
                    not session
                    or scope_for(session) != scope
                    or attempt.redirect != f"http://{request.url.netloc}{CALLBACK}"
                    or not 0 < len(code) <= 4096
                    or not re.fullmatch(CLIENT_PATTERN, issued)
                    or attempt.client_id not in {oauth.DYNAMIC_CLIENT, issued}
                ):
                    raise ApplicationError(403, "chatgpt_plan_state_invalid")
                account = oauth.exchange(attempt, issued, code)
                with lock:
                    if pending.get(scope) is item and sessions.session_by_digest(item.fingerprint):
                        result = (
                            "welcome" if plan_for(scope).activate(scope, account) else "connected"
                        )
        except ApplicationError as error:
            if error.code == "chatgpt_plan_permission":
                result = "permission"
        finally:
            with lock:
                if pending.get(scope) is item:
                    pending.pop(scope)
        return RedirectResponse(
            "/console/settings?chatgpt=" + result,
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    @app.post(PATH + "/disconnect", include_in_schema=False)
    def disconnect(form: AccountForm, scope: str = local) -> dict:
        with lock:
            pending.pop(scope, None)
        return {"revocation_confirmed": plan_for(scope).disconnect(scope, form.client_id)}

    @app.get(PATH + "/models", include_in_schema=False)
    def models(scope: str = local) -> dict:
        return {"models": plan_for(scope).models(scope)}

    @app.put(PATH + "/model", include_in_schema=False)
    def select_model(form: ModelForm, scope: str = local) -> dict:
        plan_for(scope).select_model(scope, form.client_id, form.model)
        return {"model": form.model}

    @app.post(PATH + "/reply-preview", include_in_schema=False)
    def preview(form: PromptForm, session: dict = browser, scope: str = local) -> dict:
        if not form.text.strip():
            raise ApplicationError(422, "invalid_request")
        with sessions.repository.read() as connection:
            _, persona = effective_persona(connection, session["character_id"], fallback)
        instructions = (
            f"用角色 {persona.name} 的口吻回复所有者。"
            "这是对话预览，不能操作应用或声称已经执行外部操作。请简短回答。\n"
            + persona.chat_context("private", 2400)
        )
        reply = plan_for(scope).respond(scope, instructions, form.text, form.client_id)
        if not reply.text:
            raise ApplicationError(502, "chatgpt_plan_empty_reply")
        return {"text": reply.text}

    @app.post(PATH + "/recognize", include_in_schema=False)
    def recognize(form: RecognitionForm, scope: str = local) -> dict:
        if not form.text.strip() or "\x00" in form.text:
            raise ApplicationError(422, "invalid_persona_text")
        fields, unmatched = recognize_locally(form.text)
        allowed = recognition_fields(fields)
        status = "skipped"
        if unmatched and len(unmatched.encode()) > 9000:
            status = "too_long"
        elif unmatched and allowed:
            reply = plan_for(scope).respond(
                scope, recognition_instructions(allowed), unmatched, form.client_id
            )
            try:
                suggestions = parse_recognition(reply.text, unmatched, allowed)
            except ValueError:
                status = "failed"
            else:
                status = "used"
                fields.update(suggestions)
                for excerpt in suggestions.values():
                    unmatched = unmatched.replace(excerpt, "", 1)
        return {"fields": fields, "unmatched": unmatched.strip(), "model_status": status}
