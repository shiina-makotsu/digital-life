from http import HTTPStatus

from fastapi.responses import JSONResponse

from digital_life.errors import ApplicationError


def problem_response(error: ApplicationError) -> JSONResponse:
    payload = {
        "type": "about:blank",
        "title": HTTPStatus(error.status).phrase,
        "status": error.status,
        "code": error.code,
    }
    if error.detail:
        payload["detail"] = error.detail
    headers = {"Cache-Control": "no-store"}
    if error.status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if error.status == 503:
        headers["Retry-After"] = "1"
    return JSONResponse(
        payload, error.status, headers=headers, media_type="application/problem+json"
    )
