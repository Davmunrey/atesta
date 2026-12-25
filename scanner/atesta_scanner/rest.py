"""Reads a product's API as its connector definition says (connector-definitions spec).

GET only, except the one POST that exchanges client credentials for a token at the vendor's own
fixed path. The credential travels in headers, to the definition's host and nowhere else:
redirects are refused, and a "next page" address is followed only under the same address. Errors
carry status codes, never a body, an address or a value (rule 2).
"""

import re
import time
import zlib
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from atesta_core.connectors.definition import TOKEN_ANSWER, Definition, Request
from atesta_core.connectors.evaluate import read_field

MAX_PAGES = 500
MAX_REQUESTS = 5000
MAX_BYTES = 50_000_000  # one answer
MAX_WAIT_SECONDS = 60
TRIES = 4
USER_AGENT = "atesta-connector/1"
_PLACEHOLDER = re.compile(r"\{([^{}]*)\}")


class RestTransientError(Exception):
    """429, 5xx, a network failure or an answer that is not what the vendor documents."""


class RestRevokedError(Exception):
    """401: the vendor no longer accepts the credential."""


class RestDeniedError(Exception):
    """Another 4xx: the credential may not read this, or the plan does not include it."""

    def __init__(self, status: int) -> None:
        super().__init__(f"the vendor answered {status}")
        self.status = status


def _fill(template: str, values: Mapping[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda match: values[match.group(1)], template)


def _segment(value: object) -> str:
    """One path segment: never a separator, a query or a way up."""
    if isinstance(value, bool) or not isinstance(value, str | int) or str(value) in ("", ".", ".."):
        raise RestTransientError("a row has no usable id")
    return quote(str(value), safe="")


class RestPartialError(RestDeniedError):
    """A full page of a list whose next page the vendor does not document: not evaluated."""

    def __init__(self) -> None:
        super().__init__(200)


class Rest:
    def __init__(
        self,
        definition: Definition,
        account: Mapping[str, str],
        credential: Mapping[str, str],
        client: httpx.Client,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._definition, self._account = definition, dict(account)
        self._client, self._sleep = client, sleep
        self._root = _fill(definition.base_url, account)
        self._sent = 0
        self.token_answer: dict[str, Any] = {}
        self._headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",  # the one form `_once` unpacks
            "User-Agent": USER_AGENT,
        }
        self._headers.update({k: _fill(v, account) for k, v in definition.headers})
        self._basic: httpx.Auth | None = None
        self._authenticate({**account, **credential})

    def _authenticate(self, values: Mapping[str, str]) -> None:
        auth = self._definition.auth
        if auth.kind == "header":
            self._headers.update({name: _fill(value, values) for name, value in auth.headers})
        elif auth.kind in ("basic", "digest"):
            kind = httpx.BasicAuth if auth.kind == "basic" else httpx.DigestAuth
            self._basic = kind(_fill(auth.username, values), _fill(auth.password, values))
        elif auth.kind == "session":
            self._start_session(values)
        else:
            who = _fill(auth.client_id, values), _fill(auth.client_secret, values)
            form = {"grant_type": "client_credentials"}
            form.update({name: _fill(value, values) for name, value in auth.grant})
            if auth.basic:
                self._basic = httpx.BasicAuth(*who)
            else:
                form.update({"client_id": who[0], "client_secret": who[1]})
            if auth.audience:
                form["audience"] = _fill(auth.audience, values)
            # The token endpoint is under the host, not always under the API's own path.
            host = auth.token_host or urlsplit(self._root).netloc
            answer = self._send("POST", f"https://{host}{auth.token_path}", form=form)
            self._basic = None  # from here on, the token
            body = self._json(answer)
            token = body.get("access_token") if isinstance(body, dict) else None
            if not isinstance(token, str) or not token or not token.isprintable():
                raise RestTransientError("the vendor gave no token")
            self._headers["Authorization"] = f"Bearer {token}"
            self.token_answer = {k: v for k, v in body.items() if k != "access_token"}

    def _start_session(self, values: Mapping[str, str]) -> None:
        """A key exchanged for a token and the address where the account lives. The answer may
        change the first label of the definition's host and nothing else."""
        auth = self._definition.auth
        self._basic = httpx.BasicAuth(_fill(auth.username, values), _fill(auth.password, values))
        try:
            answer = self._send("GET", f"https://{auth.token_host}{auth.token_path}")
        except RestDeniedError:
            raise RestRevokedError("the vendor refused the credential") from None
        self._basic = None  # from here on, the token
        body = self._json(answer)
        token, url = read_field(body, auth.token_field), read_field(body, auth.url_field)
        if not isinstance(token, str) or not token or not token.isprintable():
            raise RestTransientError("the vendor gave no token")
        base = urlsplit(self._root)
        domain = re.escape(base.netloc.partition(".")[2])
        if not isinstance(url, str) or not re.fullmatch(rf"https://[a-z0-9-]+\.{domain}", url):
            raise RestTransientError("the vendor's address is not where it documents it")
        self._root = f"{url}{base.path}"
        self._headers["Authorization"] = token
        self.token_answer = {k: v for k, v in body.items() if k != auth.token_field}

    def _send(
        self,
        method: str,
        url: str,
        params: Mapping[str, str | list[str]] | None = None,
        form: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        for attempt in range(1, TRIES + 1):
            self._sent += 1
            if self._sent > MAX_REQUESTS:
                raise RestTransientError("too many requests in one run")
            wait = 2.0**attempt
            try:
                response = self._once(method, url, params, form)
            except httpx.HTTPError:
                if attempt == TRIES:
                    raise RestTransientError("the vendor is unreachable") from None
                self._sleep(wait)
                continue
            status = response.status_code
            if status == 429 or status >= 500:
                if attempt == TRIES:
                    raise RestTransientError(f"the vendor answered {status}")
                asked = response.headers.get("Retry-After", "")
                if asked.isdigit():
                    if int(asked) > MAX_WAIT_SECONDS:
                        raise RestTransientError(f"the vendor answered {status}")
                    wait = float(asked)
                self._sleep(wait)
                continue
            if status == 401 or (method == "POST" and status in (400, 403)):
                raise RestRevokedError("the vendor refused the credential")
            if 400 <= status < 500:
                raise RestDeniedError(status)
            if status != 200:  # a redirect would take the credential to an address nobody chose
                raise RestTransientError(f"the vendor answered {status}")
            return response
        raise RestTransientError("the vendor is unreachable")  # pragma: no cover

    def _once(
        self,
        method: str,
        url: str,
        params: Mapping[str, str | list[str]] | None,
        form: Mapping[str, str] | None,
    ) -> httpx.Response:
        request = self._client.build_request(
            method, url, params=params or None, data=form, headers=self._headers
        )
        auth = self._basic if self._basic is not None else httpx.USE_CLIENT_DEFAULT
        response = self._client.send(request, auth=auth, stream=True, follow_redirects=False)
        try:
            packed = response.headers.get("Content-Encoding", "identity").strip().lower()
            if packed not in ("identity", "gzip"):
                raise RestTransientError("the vendor packed its answer in a way nobody asked for")
            unpacker = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16) if packed == "gzip" else None
            body = bytearray()
            for chunk in response.iter_raw():
                # Unpacks up to the limit and no further: a small answer can hold gigabytes.
                room = MAX_BYTES + 1 - len(body)
                body += unpacker.decompress(chunk, room) if unpacker else chunk
                if len(body) > MAX_BYTES:
                    raise RestTransientError("an answer is over the size limit")
            if unpacker and body and not unpacker.eof:
                raise RestTransientError("the vendor's answer was cut short")
        except zlib.error:
            raise RestTransientError("the vendor's answer cannot be unpacked") from None
        finally:
            response.close()
        headers = {
            name: response.headers[name]
            for name in response.headers
            if name not in ("content-encoding", "content-length", "transfer-encoding")
        }
        return httpx.Response(response.status_code, headers=headers, content=bytes(body))

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        try:
            return response.json()
        except (ValueError, RecursionError):
            raise RestTransientError("the vendor's answer is not JSON") from None

    def _answer(self, response: httpx.Response) -> Any:
        """The body of a 200, unless the vendor says no inside it (Slack does)."""
        body = self._json(response)
        refusal = self._definition.refusal
        if refusal is None or read_field(body, refusal.field) is True:
            return body
        reason = read_field(body, refusal.error)
        if reason in refusal.revoked:
            raise RestRevokedError("the vendor refused the credential")
        if reason in refusal.transient:
            raise RestTransientError("the vendor could not answer")
        raise RestDeniedError(response.status_code)

    def _address(self, request: Request, item: object = None) -> str:
        def segment(match: re.Match[str]) -> str:
            name = match.group(1)
            if name.startswith("item."):
                return _segment(read_field(item, name.removeprefix("item.")))
            return _segment(self._account[name])

        return self._root + _PLACEHOLDER.sub(segment, request.path)

    def _query(self, request: Request) -> dict[str, str | list[str]]:
        def value(match: re.Match[str]) -> str:
            name = match.group(1)
            if not name.startswith(f"{TOKEN_ANSWER}."):
                return self._account[name]
            answered = read_field(self.token_answer, name.removeprefix(f"{TOKEN_ANSWER}."))
            if not isinstance(answered, str) or not answered:
                raise RestTransientError("the sign-in does not say what the request needs")
            return answered

        found: dict[str, list[str]] = {}
        for name, template in request.query:
            found.setdefault(name, []).append(_PLACEHOLDER.sub(value, template))
        return {name: v[0] if len(v) == 1 else v for name, v in found.items()}

    def first(self, request: Request) -> tuple[Any, httpx.Headers]:
        """The whole first answer of a request that repeats over nothing, and its headers."""
        response = self._send("GET", self._address(request), self._query(request))
        return self._answer(response), response.headers

    def one(self, request: Request) -> list[Any]:
        return [self.first(request)[0]]

    def rows(self, request: Request, item: object = None) -> list[Any]:
        """Every row of a list. A list that cannot be read whole raises: never a partial one."""
        page = request.pagination
        url, params = self._address(request, item), self._query(request)
        number = page.first if page.kind == "page" else 0
        if page.size_parameter:
            params[page.size_parameter] = str(page.size)
        if page.kind in ("page", "offset"):
            params[page.parameter] = str(number)
        found: list[Any] = []
        seen: set[str] = set()
        for _ in range(MAX_PAGES):
            response = self._send("GET", url, params)
            body = self._answer(response)
            rows = read_field(body, request.items) if request.items else body
            if not isinstance(rows, list):
                raise RestTransientError("the vendor's list is not where it documents it")
            found.extend(rows)
            if page.kind == "whole" and len(rows) >= page.size:
                raise RestPartialError
            if page.kind in ("none", "whole"):
                return found
            if page.kind == "link":
                following = self._next_link(response)
                if following is None:
                    return found
                url, params, mark = following, {}, following
            elif page.kind in ("named", "after") and len(rows) < page.size:
                return found
            elif page.kind in ("cursor", "named", "after"):
                last = rows[-1] if page.kind == "after" else body
                cursor = read_field(last, page.field)
                if cursor in (None, "", False):
                    return found
                if not isinstance(cursor, str | int):
                    raise RestTransientError("the next page is malformed")
                params[page.parameter] = str(cursor)
                # A named cursor is the same on every page: only the page limit stops it.
                mark = f"{len(found)}" if page.kind == "named" else str(cursor)
            else:
                if len(rows) < page.size:
                    return found
                number += 1 if page.kind == "page" else page.size
                params[page.parameter] = mark = str(number)
            if mark in seen:
                raise RestTransientError("the pages repeat")
            seen.add(mark)
        raise RestTransientError("too many pages")

    def _next_link(self, response: httpx.Response) -> str | None:
        """RFC 8288 `rel="next"`, only under the definition's own address."""
        link = response.links.get("next")
        if link is None or link.get("results") == "false":  # Sentry always sends one
            return None
        url = str(link.get("url", ""))
        if not url.startswith(self._root + "/"):
            raise RestTransientError("the next page is at another address")
        return url
