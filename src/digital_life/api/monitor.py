from importlib.resources import files

from fastapi import FastAPI, HTTPException, Response

_ASSETS = files(__package__).joinpath("monitor_assets")
_TYPES = {
    "monitor.css": "text/css",
    "monitor.js": "application/javascript",
    "settings.css": "text/css",
    "settings.js": "application/javascript",
}
_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": _POLICY,
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def mount_monitor(
    app: FastAPI, *, integrations: bool = True, presentation: bool = True, updates: bool = False
) -> None:
    if integrations:

        @app.get("/monitor", include_in_schema=False, name="monitor_home")
        def home() -> Response:
            return Response(
                _ASSETS.joinpath("index.html").read_bytes(),
                media_type="text/html",
                headers=_HEADERS,
            )

    settings_page = (
        _ASSETS.joinpath("settings.html")
        .read_text(encoding="utf-8")
        .replace(
            "<main>",
            f'<main data-integrations="{int(integrations)}" data-presentation="{int(presentation)}" '
            f'data-updates="{int(updates)}">',
        )
    )

    @app.get("/settings", include_in_schema=False, name="settings_home")
    def settings_home() -> Response:
        return Response(settings_page, media_type="text/html", headers=_HEADERS)

    @app.get("/monitor/assets/{asset}", include_in_schema=False, name="monitor_asset")
    def asset_file(asset: str) -> Response:
        if asset not in _TYPES:
            raise HTTPException(status_code=404)
        return Response(
            _ASSETS.joinpath(asset).read_bytes(), media_type=_TYPES[asset], headers=_HEADERS
        )
