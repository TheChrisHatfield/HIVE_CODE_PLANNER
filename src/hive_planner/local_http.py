"""HTTP requests that may target this computer."""

from __future__ import annotations

import urllib.request
from urllib.parse import urlparse

_LOOPBACK = frozenset({"127.0.0.1", "localhost", "::1"})


def open_url(request: str | urllib.request.Request, timeout: float):
    """`urlopen`, except a loopback address never goes through a system proxy.

    With `HTTP_PROXY` set and no `NO_PROXY`, urllib sends 127.0.0.1 to the proxy: a running local
    server then looks down, and the request's headers (bearer tokens included) leave the process.
    """
    url = request if isinstance(request, str) else request.full_url
    if (urlparse(url).hostname or "") in _LOOPBACK:
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)
