"""Async HTTP client for the Philter REST API.

Targets the Philter 4.0.0 API, defined by the OpenAPI specification at
https://github.com/philterd/philter/blob/main/docs/docs/api_and_sdks/openapi.json
(the same contract the official ``philter-sdk-java`` client implements):

- POST /api/explain          filter text and return a detailed explanation
- GET  /api/policies         list policies, a page at a time
- GET  /api/policies/{name}  get a policy's JSON definition
- GET  /api/health           health of the Philter instance (Philter 4.0; unauthenticated)
- GET  /api/status           the same for Philter 3.x, which has no /api/health

Redaction goes through /api/explain (not /api/filter) so the tools can return a
report of what was redacted alongside the redacted text.
"""

from __future__ import annotations

import os
import ssl
from typing import Any, Optional, Union
from urllib.parse import quote

import httpx

# Philter 4.0 returns the id it recorded the document under in this header.
DOCUMENT_ID_HEADER = "X-Document-Id"
# The largest page GET /api/policies returns in Philter 4.0.
POLICIES_PAGE_SIZE = 100


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("false", "0", "no", "off")


class PhilterError(RuntimeError):
    """Raised when a request to the Philter instance fails.

    When Philter answered with its JSON error shape (``{"message", "reason", "field"}``),
    ``message``, ``reason`` (for example ``missing_scope``), and ``field`` carry its values,
    and ``status`` the HTTP status. They are ``None`` when the request never reached Philter
    or Philter's response was not in that shape.
    """

    def __init__(
        self,
        description: str,
        status: Optional[int] = None,
        message: Optional[str] = None,
        reason: Optional[str] = None,
        field: Optional[str] = None,
    ) -> None:
        super().__init__(description)
        self.status = status
        self.message = message
        self.reason = reason
        self.field = field

    def to_dict(self) -> dict[str, Any]:
        """The error as a tool result: ``error``, plus ``reason``, ``field``, and ``status`` when known."""
        out: dict[str, Any] = {"error": str(self)}
        if self.reason:
            out["reason"] = self.reason
        if self.field:
            out["field"] = self.field
        if self.status is not None:
            out["status"] = self.status
        return out


def _error_from_response(action: str, resp: httpx.Response) -> PhilterError:
    """Build a PhilterError from a failed response, preferring Philter's message and reason."""
    message = reason = field = None
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        message = body.get("message") if isinstance(body.get("message"), str) else None
        reason = body.get("reason") if isinstance(body.get("reason"), str) else None
        field = body.get("field") if isinstance(body.get("field"), str) else None
    detail = message or resp.reason_phrase or "request failed"
    suffix = f"{reason}, HTTP {resp.status_code}" if reason else f"HTTP {resp.status_code}"
    return PhilterError(
        f"Philter {action} failed: {detail} ({suffix})",
        status=resp.status_code,
        message=message,
        reason=reason,
        field=field,
    )


class PhilterClient:
    """Thin async wrapper around the Philter REST API.

    Configuration is read from the environment unless overridden:

    - ``PHILTER_BASE_URL``       base URL of the Philter instance (default ``https://localhost:8080``)
    - ``PHILTER_API_KEY``        Philter API key, sent as ``Authorization: Bearer <key>``
    - ``PHILTER_DEFAULT_POLICY`` policy name used when a call omits ``policy``
    - ``PHILTER_CA_CERT``        path to a PEM CA bundle or certificate to trust, such as
      Philter's self-signed certificate
    - ``PHILTER_VERIFY_SSL``     verify TLS certificates (default ``true``); ``false`` turns
      verification off entirely and overrides ``PHILTER_CA_CERT``
    """

    DEFAULT_BASE_URL = "https://localhost:8080"

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        verify_ssl: Optional[bool] = None,
        default_policy: Optional[str] = None,
        ca_cert: Optional[str] = None,
        timeout: float = 30.0,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self.base_url = (
            base_url or os.environ.get("PHILTER_BASE_URL") or self.DEFAULT_BASE_URL
        ).rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("PHILTER_API_KEY")
        self.verify_ssl = verify_ssl if verify_ssl is not None else _env_bool("PHILTER_VERIFY_SSL", True)
        self.ca_cert = (ca_cert if ca_cert is not None else os.environ.get("PHILTER_CA_CERT")) or None
        self.default_policy = (
            default_policy if default_policy is not None else os.environ.get("PHILTER_DEFAULT_POLICY")
        )
        self.timeout = timeout
        self._transport = transport

    def _headers(self, content_type: Optional[str] = None) -> dict[str, str]:
        headers: dict[str, str] = {}
        if content_type:
            headers["Content-Type"] = content_type
        if self.api_key:
            # Philter 4.0 reads the key from "Authorization: Bearer <key>". A key
            # configured with the scheme already on it is sent as is.
            key = self.api_key.strip()
            if not key.lower().startswith("bearer "):
                key = f"Bearer {key}"
            headers["Authorization"] = key
        return headers

    def _verify(self) -> Union[bool, ssl.SSLContext]:
        """TLS verification for httpx: off, the system trust store, or PHILTER_CA_CERT."""
        if not self.verify_ssl:
            return False
        if self.ca_cert:
            path = os.path.expanduser(self.ca_cert)
            try:
                return ssl.create_default_context(cafile=path)
            except (OSError, ssl.SSLError) as exc:
                raise PhilterError(f"Cannot load PHILTER_CA_CERT {path}: {exc}") from exc
        return True

    def _client(self) -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {
            "base_url": self.base_url,
            "timeout": self.timeout,
            "verify": self._verify(),
        }
        if self._transport is not None:
            # Used in tests; httpx ignores `verify` when a transport is supplied.
            kwargs["transport"] = self._transport
            kwargs.pop("verify", None)
        return httpx.AsyncClient(**kwargs)

    def resolve_policy(self, policy: Optional[str]) -> Optional[str]:
        return policy or self.default_policy

    async def _request(self, action: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Send a request and return the response, raising PhilterError on any failure."""
        async with self._client() as client:
            try:
                resp = await client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                raise PhilterError(f"Philter {action} failed: {exc}") from exc
        if resp.is_error:
            raise _error_from_response(action, resp)
        return resp

    @staticmethod
    def _json(action: str, resp: httpx.Response) -> Any:
        try:
            return resp.json()
        except ValueError as exc:
            raise PhilterError(
                f"Philter {action} failed: the response was not JSON", status=resp.status_code
            ) from exc

    async def explain(
        self,
        text: str,
        policy: Optional[str] = None,
        context: Optional[str] = None,
        filename: Optional[str] = None,
    ) -> dict[str, Any]:
        """Filter ``text`` and return Philter's explanation JSON.

        The Philter 4.0.0 ``/api/explain`` endpoint takes ``c`` (context),
        ``p`` (policy), and ``filename``. The document id is assigned by Philter
        and sent in the ``X-Document-Id`` response header, not in the body, so it
        is added to the returned JSON as ``documentId`` (``None`` when absent).
        A context must already exist in Philter; Philter refuses one that does not.
        """
        params: dict[str, str] = {}
        resolved = self.resolve_policy(policy)
        if resolved:
            params["p"] = resolved
        if context:
            params["c"] = context
        if filename:
            params["filename"] = filename
        action = "explain request"
        resp = await self._request(
            action,
            "POST",
            "/api/explain",
            params=params,
            content=text.encode("utf-8"),
            headers=self._headers("text/plain"),
        )
        data = self._json(action, resp)
        data["documentId"] = resp.headers.get(DOCUMENT_ID_HEADER)
        return data

    async def policies(self) -> list[str]:
        """Return the names of all policies available on the Philter instance.

        Philter 4.0 returns ``{"policies": [{"name": ...}, ...], "total": N}`` a page
        at a time, so this requests pages until ``total`` names are read. Philter 3.x
        returns a plain list of names, which is returned as is.
        """
        action = "policies request"
        names: list[str] = []
        while True:
            resp = await self._request(
                action,
                "GET",
                "/api/policies",
                params={"offset": len(names), "limit": POLICIES_PAGE_SIZE},
                headers=self._headers(),
            )
            data = self._json(action, resp)
            if isinstance(data, list):
                return data
            page = data.get("policies") or []
            names.extend(policy["name"] for policy in page)
            if not page or len(names) >= data.get("total", 0):
                return names

    async def policy(self, name: str) -> Any:
        """Return a single policy's JSON definition."""
        action = f"policy request for '{name}'"
        # Encode every reserved character, "/" included, so the name stays one path segment.
        path = f"/api/policies/{quote(name, safe='')}"
        resp = await self._request(action, "GET", path, headers=self._headers())
        return self._json(action, resp)

    async def status(self) -> Any:
        """Return Philter's health response as is (JSON when available, else text).

        Calls ``GET /api/health`` (Philter 4.0, ``{"status": "UP", ...}``). When Philter
        answers that with an error, tries ``GET /api/status`` (Philter 3.x, the text
        ``healthy: <version>``); 3.4.2 answers an unknown path with a 500, not a 404.
        If both fail, the ``/api/health`` error is raised. Both endpoints are
        unauthenticated, so no API key is sent and the key is not checked.
        """
        action = "status request"
        try:
            resp = await self._request(action, "GET", "/api/health")
        except PhilterError as health_error:
            if health_error.status is None:
                # Philter was not reached; /api/status would not be either.
                raise
            try:
                resp = await self._request(action, "GET", "/api/status")
            except PhilterError:
                raise health_error from None
        try:
            return resp.json()
        except ValueError:
            return {"status": resp.text.strip()}
