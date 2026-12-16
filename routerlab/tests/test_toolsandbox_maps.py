from types import SimpleNamespace

import pytest

from routerlab.toolsandbox import maps


def test_data3_preserves_wifi_and_other_endpoints_and_reuses_success(monkeypatch):
    upstream = pytest.importorskip("tool_sandbox.tools.rapid_api_search_tools")
    places = {"data": [{"name": "Example place"}]}
    calls = []
    wifi = True

    def original(url, params, headers):
        return {"from": "upstream"}

    def get(url, *, params, headers, timeout):
        calls.append((url, params, headers, timeout))
        return SimpleNamespace(ok=True, status_code=200, json=lambda: places)

    monkeypatch.setattr(upstream, "rapid_api_get_request", original)
    monkeypatch.setattr(upstream, "get_wifi_status", lambda: wifi)
    monkeypatch.setattr(upstream.requests, "get", get)
    monkeypatch.setenv("RAPID_API_KEY", "test-key")
    monkeypatch.setattr(maps, "sleep", lambda seconds: None)
    events = []
    params = {"query": "example", "lat": 12.3, "lng": 45.6}
    with maps.maps_provider("data3", events):
        assert upstream.rapid_api_get_request("weather", {}, {}) == {"from": "upstream"}
        assert upstream.rapid_api_get_request(maps.UPSTREAM_URL, params, {}) == places
        assert upstream.rapid_api_get_request(maps.UPSTREAM_URL, params, {}) == places
        wifi = False
        with pytest.raises(ConnectionError, match="Wifi is not enabled"):
            upstream.rapid_api_get_request(maps.UPSTREAM_URL, params, {})

    assert upstream.rapid_api_get_request is original
    assert calls == [(maps.DATA3_URL, params, {"X-RapidAPI-Host": maps.DATA3_HOST, "X-RapidAPI-Key": "test-key"}, 18)]
    assert [event.get("cached", False) for event in events] == [False, True]


def test_data3_records_retry_and_keeps_empty_results_live(monkeypatch):
    upstream = pytest.importorskip("tool_sandbox.tools.rapid_api_search_tools")
    responses = iter([
        SimpleNamespace(ok=False, status_code=500, headers={}),
        SimpleNamespace(ok=True, status_code=200, json=lambda: {"data": []}),
        SimpleNamespace(ok=True, status_code=200, json=lambda: {"data": []}),
    ])
    monkeypatch.setattr(upstream, "get_wifi_status", lambda: True)
    monkeypatch.setattr(upstream.requests, "get", lambda *args, **kwargs: next(responses))
    monkeypatch.setenv("RAPID_API_KEY", "test-key")
    monkeypatch.setattr(maps, "sleep", lambda seconds: None)
    events = []
    with maps.maps_provider("data3", events):
        for _ in range(2):
            assert upstream.rapid_api_get_request(maps.UPSTREAM_URL, {"query": "empty"}, {}) == {"data": []}
    assert [event["outcome"] for event in events] == ["http_error", "empty_places", "empty_places"]
