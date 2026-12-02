"""Keep other websites away from the API.

The API runs Python code, has no login and listens on this computer, where any page open in
the browser can send it requests. Two rules stop them:

- Requests must be addressed to localhost. A hostile domain can be made to point at this
  computer, but its own name would still be in the request.
- Requests that do something must carry a custom header. Browsers only let a page add one to
  requests to its own site.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

HEADER = "X-Tearsheet"
_HOSTS = ("localhost", "127.0.0.1")
_READ_ONLY = ("GET", "HEAD", "OPTIONS")


async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Reject requests that could come from another site."""
    if request.url.hostname not in _HOSTS:
        return JSONResponse({"detail": "Open Tearsheet through localhost"}, 403)
    if request.method not in _READ_ONLY and HEADER not in request.headers:
        return JSONResponse({"detail": f"The {HEADER} header is missing"}, 403)
    return await call_next(request)
