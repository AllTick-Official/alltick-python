"""HTTP transport and gateway error handling."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import Mapping
from decimal import Decimal
from typing import Any, cast

import httpx

from .credentials import SecretString, redact_text
from .errors import AllTickAPIError, AllTickTransportError
from .protocol import ERROR_ADVICE, USER_AGENT
from .rate_limit import RateLimiter


class HttpTransport:
    def __init__(
        self,
        api_key: SecretString,
        *,
        base_url: str,
        timeout: float,
        limiter: RateLimiter,
        max_retries: int,
        http_client: httpx.Client | None = None,
    ) -> None:
        # A caller-supplied transport is deliberately allowed to target a local
        # test server.  The default transport still has a strict HTTPS origin.
        self._external = http_client is not None
        if not self._external and not base_url.lower().startswith("https://"):
            raise ValueError("base_url must use https")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.limiter = limiter
        self.max_retries = max(0, max_retries)
        self.client = http_client or httpx.Client(
            follow_redirects=False, timeout=httpx.Timeout(timeout)
        )

    def close(self) -> None:
        if not self._external:
            self.client.close()

    def url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("Retry-After")
        if value is None:
            return None
        try:
            return max(0.0, min(float(value), 60.0))
        except ValueError:
            return None

    def _error(
        self,
        response: httpx.Response,
        payload: Mapping[str, Any] | None,
    ) -> AllTickAPIError:
        status = response.status_code
        raw_ret = payload.get("ret") if payload else None
        ret = raw_ret if isinstance(raw_ret, int) and not isinstance(raw_ret, bool) else None
        message = payload.get("msg", "") if payload else ""
        message = message if isinstance(message, str) else ""
        effective = ret if ret not in (None, 200) else status
        reason = "request"
        if effective in (600, 604):
            reason = "symbol"
        elif effective in (603,):
            reason = "plan_limit"
        elif effective in (401, 403):
            reason = "authentication"
        elif effective in (429, 605, 606):
            reason = "rate_limit"
        elif effective in (402, 601):
            reason = "request"
        advice = ERROR_ADVICE.get(str(effective), ERROR_ADVICE.get("400", "Check the request."))
        trace = payload.get("trace") if payload else None
        trace_id = trace if isinstance(trace, str) else None
        retryable = effective in (429, 500, 503, 605)
        text = message or f"AllTick API request failed ({effective})"
        return AllTickAPIError(
            redact_text(text, self.api_key),
            http_status=status,
            ret=ret,
            reason=reason,
            advice=advice,
            trace_id=redact_text(trace_id, self.api_key) if trace_id else None,
            retryable=retryable,
            secret=self.api_key,
        )

    @staticmethod
    def _read_payload(response: httpx.Response) -> dict[str, Any] | None:
        buffer = bytearray()
        for chunk in response.iter_bytes():
            if len(buffer) + len(chunk) > 10 * 1024 * 1024:
                raise AllTickTransportError("response body exceeds 10 MiB")
            buffer.extend(chunk)
        try:
            value = json.loads(buffer, parse_float=Decimal)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        return cast(dict[str, Any], value) if isinstance(value, dict) else None

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Mapping[str, Any] | None = None,
        query: str | None = None,
        halt: bool = False,
        wait_halt: bool = False,
    ) -> dict[str, Any]:
        params = {"query": query} if query is not None else None
        data = json.dumps(body, separators=(",", ":")) if body is not None else None
        attempts = 0
        while True:
            if halt:
                self.limiter.reserve_halts(self.api_key.get_secret_value(), wait=wait_halt)
            else:
                self.limiter.reserve(self.api_key.get_secret_value())
            retry_after = None
            try:
                with self.client.stream(
                    method,
                    self.url(path),
                    params=params,
                    content=data,
                    headers={
                        "X-API-Key": self.api_key.get_secret_value(),
                        "Content-Type": "application/json",
                        "User-Agent": USER_AGENT,
                    },
                    follow_redirects=False,
                ) as response:
                    payload = self._read_payload(response)
                    if payload is not None:
                        if halt:
                            success = payload.get("success") is True and isinstance(
                                payload.get("data"), list
                            )
                        else:
                            success = payload.get("ret") == 200 and isinstance(
                                payload.get("data"), dict
                            )
                        if success and response.is_success:
                            return payload
                    error = self._error(response, payload)
                    budget = 1 if error.reason == "rate_limit" else self.max_retries
                    if not error.retryable or attempts >= budget:
                        raise error from None
                    retry_after = self._retry_after(response)
            except (AllTickAPIError, AllTickTransportError):
                raise
            except httpx.HTTPError as exc:
                if attempts >= self.max_retries:
                    raise AllTickTransportError(str(exc), secret=self.api_key) from None
            except Exception as exc:
                raise AllTickTransportError(str(exc), secret=self.api_key) from None
            if not halt:
                if retry_after is None:
                    retry_after = min(2.0, 0.25 * 2**attempts) + secrets.randbelow(100) / 1000
                time.sleep(retry_after)
            attempts += 1
