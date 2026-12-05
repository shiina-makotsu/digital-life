import json
import os
import subprocess
import sys
from dataclasses import replace

from conftest import START, fixture_header, start_http
from sqlalchemy import text

from digital_life.adapters.storage.repository import utc_text
from digital_life.config import FIXTURE_CHARACTER
from digital_life.entrypoints.seed import seed_fixture
from digital_life.plugins.contract import validate_manifest

PLUGIN = {
    "manifest_version": 1,
    "plugin_id": "example.independent-sensor",
    "name": "独立测试观察插件",
    "plugin_version": "1.0.0",
    "protocol": {"major": 1, "min_core_minor": 0},
    "capabilities": ["game.observe"],
    "permissions": ["observation.write"],
    "connection": {"mode": "core_api"},
}

PROCESS = """
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

first = Request(sys.argv[1], data=sys.stdin.buffer.read(), headers={
    "Authorization": "Bearer " + os.environ["FIXTURE_PLUGIN_BEARER"],
    "Content-Type": "application/json",
}, method="POST")
try:
    reply = build_opener(ProxyHandler({})).open(first, timeout=3)
except HTTPError as error:
    reply = error
with reply:
    print(json.dumps({"status": reply.status, "body": json.load(reply)}))
"""


def test_independent_plugin_posts_with_scoped_token_and_reconnects(database):
    _, engine, _, baseline = database
    validate_manifest(PLUGIN)
    with engine.begin() as connection:
        seed_fixture(connection, integrations=True)
    settings = replace(
        baseline,
        integrations_enabled=True,
        tokens=(*baseline.tokens, ("fixture-sensor", b"s" * 32)),
    )
    root = f"/v1/characters/{FIXTURE_CHARACTER}"

    def observe(client, *, revision=1, source="fixture-sensor", key="board-1"):
        process = subprocess.run(
            [sys.executable, "-I", "-c", PROCESS, str(client.base_url) + root + "/observations"],
            input=json.dumps(
                {
                    "source_id": source,
                    "source_event_id": key,
                    "observation_revision": revision,
                    "occurred_at": utc_text(START),
                    "kind": "structured",
                    "data": {"frame": revision},
                }
            ),
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
            env={**os.environ, "FIXTURE_PLUGIN_BEARER": "s" * 32},
        )
        return json.loads(process.stdout)

    with start_http(settings) as client:
        first = observe(client)
        assert first["status"] == 202 and not first["body"]["duplicate"], first
        # 外部进程退出后，核心仍可提供自己的读接口。
        assert client.get(root + "/state", headers=fixture_header(0)).status_code == 200
        assert observe(client, source="other-plugin")["status"] == 404
    with start_http(settings) as client:
        duplicate = observe(client)
        assert duplicate == {"status": 202, "body": {**first["body"], "duplicate": True}}
        assert observe(client, revision=2, key="board-2")["status"] == 202
        with engine.begin() as connection:
            connection.execute(
                text("""
                UPDATE actor_grants SET capabilities=ARRAY[]::text[], scope_revision=scope_revision+1
                WHERE subject_id='fixture-sensor'
            """)
            )
        assert observe(client, revision=3, key="board-3")["status"] == 403
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM observations")).scalar_one() == 2
