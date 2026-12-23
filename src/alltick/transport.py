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
        allow_insecure: bool = False,
    ) -> None:
        # A caller-supplied transport is deliberately allowed to target a local
        # test server.  The default transport still has a strict HTTPS origin.
        self._external = http_client is not None
        if (
            not allow_insecure
            and not self._external
            and not base_url.lower().startswith("https://")
        ):
            raise ValueError("base_url must use https")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.limiter = limiter
        self.max_retries = max(0, max_retries)
        self.client = http_client or httpx.Client(
            follow_redirects=False, timeout=httpx.Timeout(timeout)
        )

    def close(self) -> None:
        if not self._external:
            self.client.close()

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
        response: httpx.Response | None,
        payload: Mapping[str, Any] | None,
        *,
        network_message: str | None = None,
    ) -> AllTickAPIError:
        status = response.status_code if response is not None else None
        raw_ret = payload.get("ret") if payload else None
        ret = raw_ret if isinstance(raw_ret, int) and not isinstance(raw_ret, bool) else None
        message = payload.get("msg", "") if payload else ""
        message = message if isinstance(message, str) else ""
        effective = ret if ret is not None and (status == 400 or status in (None, 200)) else status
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
        text = network_message or message or f"AllTick API request failed ({effective})"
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

    def request(
        self,
        method: str,
        path: str,
        *,
        body: Mapping[str, Any] | None = None,
        query: str | None = None,
        halt: bool = False,
        wait_halt: bool = False,
    ) -> tuple[dict[str, Any], int]:
        key = self.api_key.get_secret_value()
        self.limiter.reserve_halts(key, wait=wait_halt) if halt else self.limiter.reserve(key)
        url = f"{self.base_url}{path}"
        params = {"query": query} if query is not None else None
        data = json.dumps(body, separators=(",", ":")) if body is not None else None
        headers = {"X-API-Key": key, "Content-Type": "application/json", "User-Agent": USER_AGENT}
        attempts = 0
        while True:
            try:
                response = self.client.request(
                    method, url, params=params, content=data, headers=headers
                )
                text = response.text
                if len(text.encode("utf-8")) > 10 * 1024 * 1024:
                    raise AllTickTransportError("response body exceeds 10 MiB") from None
                try:
                    payload_value = json.loads(text, parse_float=Decimal)
                except json.JSONDecodeError:
                    payload_value = None
                payload = (
                    cast(dict[str, Any], payload_value) if isinstance(payload_value, dict) else None
                )
                ret = payload.get("ret") if payload else None
                if halt:
                    success = (
                        payload is not None
                        and payload.get("success") is True
                        and isinstance(payload.get("data"), list)
                    )
                    if success and response.is_success and payload is not None:
                        return payload, response.status_code
                else:
                    success = payload is not None and ret == 200
                    rows = payload.get("data") if payload else None
                    if success and isinstance(rows, dict) and payload is not None:
                        return payload, response.status_code
                error = self._error(response, payload)
                # Gateway throttles have a separate one-retry budget.  A
                # caller's max_retries applies to transient 500/503 only.
                retry_budget = 1 if error.ret in (429, 605) else self.max_retries
                if error.retryable and attempts < retry_budget:
                    retry_after = self._retry_after(response)
                    if retry_after is not None:
                        time.sleep(retry_after)
                    else:
                        time.sleep(min(2.0, 0.25 * 2**attempts) + secrets.randbelow(100) / 1000)
                    attempts += 1
                    continue
                raise error from None
            except AllTickAPIError:
                raise
            except httpx.HTTPError as exc:
                if attempts < self.max_retries:
                    time.sleep(min(2.0, 0.25 * 2**attempts) + secrets.randbelow(100) / 1000)
                    attempts += 1
                    continue
                raise AllTickTransportError(
                    redact_text(str(exc), self.api_key), secret=self.api_key
                ) from None
            except AllTickTransportError:
                raise
            except Exception as exc:
                raise AllTickTransportError(
                    redact_text(str(exc), self.api_key), secret=self.api_key
                ) from None
