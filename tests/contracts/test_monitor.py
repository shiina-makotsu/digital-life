import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from digital_life.api.monitor import mount_monitor


def test_monitor_assets_are_available_without_changing_api_schema():
    app = FastAPI()
    mount_monitor(app)

    async def check():
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://monitor.test"
        ) as client:
            page = await client.get("/monitor")
            assert page.status_code == 200
            assert page.headers["content-type"].startswith("text/html")
            assert 'id="access-token" type="password" maxlength="512"' in page.text
            assert page.headers["cache-control"] == "no-store"
            assert "connect-src 'self'" in page.headers["content-security-policy"]
            assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
            schema = await client.get("/openapi.json")
            assert "/monitor" not in schema.json()["paths"]
            assert (await client.get("/monitor/assets/index.html")).status_code == 404

            stylesheet = await client.get("/monitor/assets/monitor.css")
            assert stylesheet.headers["content-type"].startswith("text/css")
            assert "@media" in stylesheet.text
            script = await client.get("/monitor/assets/monitor.js")
            assert script.headers["content-type"].startswith("application/javascript")
            assert "Last-Event-ID" in script.text
            assert "localStorage" not in script.text
            assert "sessionStorage" not in script.text

    asyncio.run(check())
