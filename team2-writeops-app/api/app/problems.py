"""One error format for the whole API: RFC 9457 "problem details" (handbook §18).

    {"type": ".../errors/invalid-state", "title": "Invalid state transition", "status": 409,
     "detail": "Article article-001 is DRAFT_READY; cannot publish before approval.",
     "instance": "/api/v1/articles/article-001/publish"}

Raise Problem(...) anywhere in the code; the handlers below turn it into this JSON.
"""

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

ERRORS_BASE = "https://writeops.local/errors/"

# default type + title for each HTTP status
_DEFAULTS = {
    400: ("bad-request", "Bad request"),
    401: ("unauthorized", "Not authenticated"),
    403: ("forbidden", "Forbidden"),
    404: ("not-found", "Not found"),
    409: ("invalid-state", "Invalid state transition"),
    412: ("version-conflict", "Article was changed by someone else"),
    422: ("validation", "Invalid input"),
    428: ("precondition-required", "If-Match header required"),
    429: ("rate-limited", "Too many requests"),
    503: ("unavailable", "Service unavailable"),
}


class Problem(Exception):
    def __init__(self, status: int, detail: str, *, title: str | None = None,
                 slug: str | None = None):
        default_slug, default_title = _DEFAULTS.get(status, ("error", "Error"))
        self.status, self.detail = status, detail
        self.title, self.slug = title or default_title, slug or default_slug


def _response(request: Request, status: int, slug: str, title: str, detail,
              headers: dict | None = None, **extra) -> JSONResponse:
    body = {"type": ERRORS_BASE + slug, "title": title, "status": status,
            "detail": detail, "instance": request.url.path, **extra}
    return JSONResponse(body, status_code=status, headers=headers,
                        media_type="application/problem+json")


def install(app: FastAPI) -> None:
    @app.exception_handler(Problem)
    async def _problem(request: Request, exc: Problem):
        return _response(request, exc.status, exc.slug, exc.title, exc.detail)

    @app.exception_handler(HTTPException)
    async def _http(request: Request, exc: HTTPException):  # 401/403 from security.py etc.
        slug, title = _DEFAULTS.get(exc.status_code, ("error", "Error"))
        return _response(request, exc.status_code, slug, title, exc.detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]}
                  for e in exc.errors()]
        return _response(request, 422, "validation", "Invalid input",
                         "Some fields are invalid.", errors=errors)
