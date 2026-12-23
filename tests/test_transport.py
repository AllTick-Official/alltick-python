import time

import httpx
import pytest

from alltick import AllTickAPIError, AllTickClient, AllTickTransportError, LocalRateLimitError


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]

    def advance(seconds):
        now[0] += seconds

    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(time, "sleep", advance)


@pytest.mark.parametrize("halt,wait", [(False, False), (True, False), (True, True)])
def test_retry_obeys_request_pacing(clock, halt, wait):
    sent = []

    def respond(request):
        sent.append(time.monotonic())
        if len(sent) == 1:
            return httpx.Response(503)
        body = {"success": True, "data": []} if halt else {"ret": 200, "data": {"tick_list": []}}
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as http,
        AllTickClient(f"pacing-{halt}-{wait}", http_client=http) as client,
    ):
        if halt and not wait:
            with pytest.raises(LocalRateLimitError):
                client.trading_status("nyse")
            assert sent == [100.0]
            assert time.monotonic() == 100.0
            return
        if halt:
            client.trading_status("sse", wait=True)
        else:
            client.quote("Apple")
        assert sent == pytest.approx([100.0, 160.0 if halt else 101.1])


@pytest.mark.parametrize("status,ret,reason", [(500, 200, "request"), (503, 600, "symbol")])
def test_status_and_gateway_errors(status, ret, reason):
    def respond(request):
        return httpx.Response(status, json={"ret": ret, "data": {"tick_list": []}})

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as http,
        AllTickClient(f"status-{status}", http_client=http, max_retries=0) as client,
        pytest.raises(AllTickAPIError) as error,
    ):
        client.quote("AAPL.US")
    assert error.value.reason == reason
    assert error.value.http_status == status
    assert error.value.ret == ret
    assert error.value.retryable is (status == 500)


def test_redirect_setting_is_local_to_sdk_request():
    def respond(request):
        if request.url.path == "/other":
            pytest.fail("unexpected second request")
        return httpx.Response(302, headers={"Location": "/other"})

    with httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True) as http:
        with AllTickClient("redirect", http_client=http) as client:
            with pytest.raises(AllTickAPIError) as error:
                client.quote("Apple")
            assert error.value.http_status == 302
        assert http.follow_redirects and not http.is_closed


def test_oversize_body_stops_before_next_chunk():
    def chunks():
        block = b" " * (1024 * 1024)
        for _ in range(11):
            yield block
        pytest.fail("read beyond response size limit")

    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=chunks()))
    with (
        httpx.Client(transport=transport) as http,
        AllTickClient("limit", http_client=http) as client,
        pytest.raises(AllTickTransportError, match="10 MiB"),
    ):
        client.quote("Apple")
