import base64
import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from time import time
from urllib.parse import parse_qs, urlsplit

from conftest import TOKENS, fixture_header, start_http
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from digital_life.adapters.models import chatgpt_oauth as oauth
from digital_life.adapters.models import chatgpt_portable
from digital_life.adapters.models.chatgpt_plan import ChatGPTPlan
from digital_life.adapters.models.chatgpt_portable import OWNER_SCOPE, ChatGPTStores
from digital_life.config import FIXTURE_CHARACTER, Settings
from digital_life.entrypoints.seed import seed_fixture
from digital_life.errors import ApplicationError

PLAN = "/console/api/chatgpt"
CLIENT = "oaiapp_simulated"


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def number(value: int) -> str:
    return b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))


def test_portable_session_import_preserves_scope_and_explicit_disconnect(tmp_path, monkeypatch):
    key = Fernet.generate_key()
    previous = ChatGPTPlan(tmp_path / "legacy", Fernet.generate_key())
    current = ChatGPTPlan(tmp_path / "portable", key)
    previous.activate(
        "owner",
        {
            "client_id": CLIENT,
            "subject": "example",
            "model": "fixture",
            "access_token": "fixture-access",
            "refresh_token": "fixture-refresh",
        },
    )
    host = previous.host_id()
    assert not current.import_legacy("different-role", previous)
    assert current.import_legacy("owner", previous)
    assert current.host_id() == host
    reinstalled = ChatGPTPlan(tmp_path / "portable", key)
    assert reinstalled.status("owner")["model"] == "fixture"
    monkeypatch.setattr(oauth, "revoke", lambda _: None)
    assert reinstalled.disconnect("owner", CLIENT)
    assert not current.import_legacy("owner", previous)
    assert not current.status("owner")["connected"]


def test_portable_boot_automatically_recovers_a_nearby_install(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "profile")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(chatgpt_portable, "uses_windows_vault", lambda _: True)
    vault_key = Fernet.generate_key()
    monkeypatch.setattr(chatgpt_portable, "portable_key", lambda _: vault_key)
    monkeypatch.setattr(oauth, "revoke", lambda _: None)

    homes = tmp_path / "installs"
    older = homes / "旧版"
    program = older / "app" / "0.12.9"
    program.mkdir(parents=True)
    (program / "payload.ready").write_text("0.12.9", encoding="ascii")
    (program / "portable_windows.py").touch()
    legacy_key = Fernet.generate_key()
    directory = older / "data"
    (directory / "postgres16").mkdir(parents=True)
    (directory / "postgres16" / "PG_VERSION").touch()
    (directory / "postgres-password").touch()
    (directory / ".env").write_bytes(b"DL_CURSOR_KEY=" + legacy_key + b"\n")
    old_plan = ChatGPTPlan(None, legacy_key)
    old_plan.activate(
        OWNER_SCOPE,
        {"client_id": CLIENT, "subject": "owner", "model": "fixture", "access_token": "saved"},
    )

    home = homes / "新版"
    (home / "data" / "console").mkdir(parents=True)
    settings = Settings(
        "postgresql+psycopg://unused/db",
        Fernet.generate_key(),
        TOKENS,
        local_console_dir=home / "data" / "console",
        portable_home=home,
    )
    stores = ChatGPTStores(settings)
    stores.recover_on_start()
    assert stores.active.status(OWNER_SCOPE)["model"] == "fixture"
    assert stores.active.disconnect(OWNER_SCOPE, CLIENT)
    relaunched = ChatGPTStores(settings)
    relaunched.recover_on_start()
    assert not relaunched.active.status(OWNER_SCOPE)["connected"]


class SimulatedChatGPT:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.query = {}
        self.form_calls = []
        self.inference_count = 0
        self.inference_error = None
        self.granted = oauth.SCOPES
        self.nonce_override = None
        self.latest_token = "simulated-initial-access"

    def sign_identity(self):
        claims = {
            "aud": CLIENT,
            "iss": oauth.ISSUER,
            "nonce": self.nonce_override or self.query["nonce"][0],
            "sub": "simulated-user",
            "exp": int(time()) + 300,
            "email": "demo@example.test",
            "email_verified": True,
        }
        protected = b64(b'{"alg":"RS256","kid":"test"}')
        signed = f"{protected}.{b64(json.dumps(claims).encode())}"
        signature = self.key.sign(signed.encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{signed}.{b64(signature)}"

    def open(self, request):
        response = {}
        url = request.full_url
        if url == oauth.ISSUER + "/.well-known/jwks.json":
            public = self.key.public_key().public_numbers()
            response = {
                "keys": [
                    {"kid": "test", "kty": "RSA", "n": number(public.n), "e": number(public.e)}
                ]
            }
        elif url == oauth.AUTH + "/oauth/token":
            form = {key: value[0] for key, value in parse_qs(request.data.decode()).items()}
            self.form_calls.append(form)
            assert form["client_id"] == CLIENT
            assert form["resource"] == oauth.API
            initial = form["grant_type"] == "authorization_code"
            if initial:
                assert form["redirect_uri"] == self.query["redirect_uri"][0]
                assert (
                    b64(oauth.sha256(form["code_verifier"].encode()).digest())
                    == (self.query["code_challenge"][0])
                )
                self.latest_token = "simulated-initial-access"
            else:
                assert form["refresh_token"] == "simulated-initial-refresh"
                self.latest_token = "simulated-rotated-access"
            response = {
                "access_token": self.latest_token,
                "refresh_token": "simulated-initial-refresh"
                if initial
                else "simulated-new-refresh",
                "token_type": "Bearer",
                "expires_in": 1 if initial else 3600,
                "scope": self.granted,
            }
            if initial:
                response["id_token"] = self.sign_identity()
        elif url == oauth.AUTH + "/oauth/revoke":
            self.form_calls.append(parse_qs(request.data.decode()))
            return BytesIO()
        else:
            assert request.headers["Authorization"] == "Bearer " + self.latest_token
            if url == oauth.API + "/models":
                response = {
                    "models": [
                        {"slug": "mock-model", "display_name": "演示模型", "visibility": "list"},
                        {"slug": "hidden-model", "visibility": "hidden"},
                    ]
                }
            else:
                assert url == oauth.API + "/responses"
                self.inference_count += 1
                body = json.loads(request.data)
                assert body["model"] == "mock-model"
                assert body["stream"] and body["store"] is False
                assert set(body) == {"model", "stream", "store", "instructions", "input"}
                assert body["input"][0]["role"] == "user"
                if self.inference_error:
                    raise self.inference_error
                if "人设原文归类" in body["instructions"]:
                    phrase = body["input"][0]["content"].strip()
                    result = json.dumps({"history": phrase, "goals": "原文中没有这段内容"})
                else:
                    assert "Makotsu" in body["instructions"]
                    result = "我在，先等我把茶泡好。"
                event = {
                    "type": "response.completed",
                    "response": {
                        "output": [
                            {
                                "type": "message",
                                "content": [{"type": "output_text", "text": result}],
                            }
                        ],
                    },
                }
                return BytesIO(b"event: response.completed\ndata: " + json.dumps(event).encode())
        return BytesIO(json.dumps(response).encode())


def login(client):
    headers = {"Origin": str(client.base_url).rstrip("/")}
    response = client.post(
        "/console/api/session",
        headers=headers,
        json={"character_id": FIXTURE_CHARACTER, "token": TOKENS[0][1].decode()},
    )
    assert response.status_code == 200
    return headers


def begin(client, origin, mock, client_id=None):
    start = client.post(PLAN + "/start", headers=origin, json={"client_id": client_id})
    assert start.status_code == 200
    link = urlsplit(start.json()["authorization_url"])
    assert link.hostname == "auth.openai.com"
    mock.query = parse_qs(link.query)
    assert mock.query["client_id"] == [client_id or oauth.DYNAMIC_CLIENT]
    assert mock.query["code_challenge_method"] == ["S256"]
    assert mock.query["resource"] == [oauth.API]
    return mock.query["state"][0]


def complete(client, mock, state, *, new=True):
    path = urlsplit(mock.query["redirect_uri"][0]).path
    query = {"state": state, "code": "simulated-authorization-code"}
    if new:
        query["client_id"] = CLIENT
    # OpenAI 导航回来时，不依赖浏览器发送 SameSite=Strict 的控制台 Cookie。
    return client.get(path, params=query, headers={"Cookie": ""})


def test_provider_login_catalog_use_and_disconnect(database, tmp_path, monkeypatch):
    _, engine, _, settings = database
    settings = replace(settings, integrations_enabled=True, chatgpt_plan_dir=tmp_path)
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
    mock = SimulatedChatGPT()
    monkeypatch.setattr(oauth, "_open", mock.open)

    with start_http(settings) as client:
        assert client.get(PLAN, headers=fixture_header(0)).status_code == 401
        origin = login(client)
        assert (
            client.post(
                PLAN + "/start", headers={"Origin": "http://evil.invalid"}, json={}
            ).status_code
            == 403
        )
        assert client.get(PLAN).json()["connected"] is False
        state = begin(client, origin, mock)
        assert complete(client, mock, "unrelated-state").status_code == 400
        success = complete(client, mock, state)
        assert success.status_code == 303
        assert success.headers["location"].endswith("?chatgpt=welcome")
        assert complete(client, mock, state).status_code == 400
        assert client.get(PLAN).json()["connected"] is True
        assert (
            b"simulated-initial-refresh"
            not in ChatGPTPlan(tmp_path, settings.cursor_key).path.read_bytes()
        )
        models = client.get(PLAN + "/models").json()["models"]
        assert [model["id"] for model in models] == ["mock-model"]
        assert mock.form_calls[-1]["grant_type"] == "refresh_token"
        select = client.put(
            PLAN + "/model", headers=origin, json={"client_id": CLIENT, "model": "mock-model"}
        )
        assert select.status_code == 200
        preview = client.post(
            PLAN + "/reply-preview", headers=origin, json={"client_id": CLIENT, "text": "晚上好"}
        )
        assert preview.json() == {"text": "我在，先等我把茶泡好。"}
        source = "她在旧档案室度过了那个漫长的雨夜。"
        recognized = client.post(
            PLAN + "/recognize", headers=origin, json={"client_id": CLIENT, "text": source}
        )
        assert recognized.json()["fields"] == {"history": source}
        assert mock.inference_count == 2
        mock.inference_error = ApplicationError(429, "chatgpt_plan_limit")
        limited = client.post(
            PLAN + "/reply-preview",
            headers=origin,
            json={"client_id": CLIENT, "text": "还有额度吗"},
        )
        assert limited.status_code == 429
        assert mock.inference_count == 3
        assert client.get("/console/settings").text.count("ChatGPT 授权登录") == 1

    with start_http(settings) as client:
        origin = login(client)
        assert client.get(PLAN).json()["model"] == "mock-model"
        disconnected = client.post(PLAN + "/disconnect", headers=origin, json={"client_id": CLIENT})
        assert disconnected.json() == {"revocation_confirmed": True}
        assert mock.form_calls[-1]["token"] == ["simulated-new-refresh"]
        assert client.get(PLAN + "/models").status_code == 409
        assert client.get(PLAN).json()["accounts"][0]["connected"] is False
        expected_host = mock.query["ext_agent_host_id"]
        state = begin(client, origin, mock, CLIENT)
        assert mock.query["ext_agent_host_id"] == expected_host
        assert (
            complete(client, mock, state, new=False)
            .headers["location"]
            .endswith("?chatgpt=connected")
        )


def test_plan_scope_identity_and_console_session_are_checked(database, tmp_path, monkeypatch):
    _, engine, _, settings = database
    settings = replace(
        settings,
        integrations_enabled=True,
        chatgpt_plan_dir=tmp_path,
        console_origin="https://life.example.test",
    )
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
    mock = SimulatedChatGPT()
    monkeypatch.setattr(oauth, "_open", mock.open)

    with start_http(settings) as client:
        origin = login(client)
        mirror = client.get(PLAN, headers={"Host": "life.example.test"})
        assert mirror.json() == {"available": False}
        state = begin(client, origin, mock)
        mock.granted = "openid profile email"
        assert complete(client, mock, state).headers["location"].endswith("?chatgpt=permission")
        assert client.get(PLAN).json()["connected"] is False
        mock.granted = oauth.SCOPES
        mock.nonce_override = "a-different-login"
        state = begin(client, origin, mock)
        assert complete(client, mock, state).headers["location"].endswith("?chatgpt=failed")
        assert client.get(PLAN).json()["connected"] is False
        state = begin(client, origin, mock)
        before = len(mock.form_calls)
        assert client.delete("/console/api/session", headers=origin).status_code == 200
        assert complete(client, mock, state).headers["location"].endswith("?chatgpt=failed")
        assert len(mock.form_calls) == before
