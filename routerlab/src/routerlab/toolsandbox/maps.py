"""Maps Data3 transport for ToolSandbox's place-search tool."""

from contextlib import contextmanager
import json
import os
from time import monotonic, sleep


UPSTREAM_URL = "https://maps-data.p.rapidapi.com/searchmaps.php"
DATA3_HOST = "maps-data3.p.rapidapi.com"
DATA3_URL = f"https://{DATA3_HOST}/api/maps-data-api/searchmaps.php"
RETRYABLE = {429, 500, 502, 503, 504}
ATTEMPTS, REQUEST_GAP, MAX_WAIT, TIMEOUT = 3, 1.5, 12, 18


def retry_delay(header, attempt):
    try:
        retry_after = float(header)
    except (TypeError, ValueError):
        retry_after = 0
    return max(2 ** (attempt - 1), retry_after)


@contextmanager
def maps_provider(name, events):
    """Route place lookups to Data3 for a single sequential CLI run."""
    if name == "upstream":
        yield
        return
    if name != "data3":
        raise ValueError(f"Unknown ToolSandbox maps backend: {name}")
    from tool_sandbox.tools import rapid_api_search_tools as upstream

    original = upstream.rapid_api_get_request
    cache = {}
    next_allowed = 0.0

    def request(url, params, headers):
        nonlocal next_allowed
        if url != UPSTREAM_URL:
            return original(url, params, headers)
        if not upstream.get_wifi_status():
            raise ConnectionError("Wifi is not enabled")
        api_key = os.getenv("RAPID_API_KEY")
        if not api_key:
            raise PermissionError("RAPID_API_KEY is required for Maps Data3")
        base_event = {"endpoint": DATA3_URL, "query": params.get("query")}
        key = json.dumps(params, sort_keys=True)
        if key in cache:
            events.append({**base_event, "outcome": "places", "cached": True, "http_attempted": False})
            return cache[key]
        for attempt in range(1, ATTEMPTS + 1):
            event = {**base_event, "attempt": attempt}
            wait = max(0, next_allowed - monotonic())
            if wait > MAX_WAIT:
                events.append({**event, "outcome": "provider_cooldown", "http_attempted": False})
                raise RuntimeError("Maps Data3 provider cooldown exceeded inline wait")
            sleep(wait)
            started = monotonic()
            next_allowed = started + REQUEST_GAP
            events.append(event)
            try:
                response = upstream.requests.get(DATA3_URL, params=params, headers={
                    **headers, "X-RapidAPI-Host": DATA3_HOST, "X-RapidAPI-Key": api_key,
                }, timeout=TIMEOUT)
            except (upstream.requests.Timeout, upstream.requests.ConnectionError) as exc:
                event.update(outcome=type(exc).__name__, seconds=monotonic() - started)
                next_allowed = max(next_allowed, monotonic() + retry_delay(None, attempt))
                if attempt == ATTEMPTS:
                    raise RuntimeError(f"Maps Data3 request failed: {type(exc).__name__}") from None
                continue
            event.update(status=response.status_code, seconds=monotonic() - started)
            if not response.ok:
                event["outcome"] = "http_error"
                if response.status_code in RETRYABLE:
                    delay = retry_delay(response.headers.get("Retry-After"), attempt)
                    next_allowed = max(next_allowed, monotonic() + delay)
                    if attempt < ATTEMPTS and delay <= MAX_WAIT:
                        continue
                raise RuntimeError(f"Maps Data3 provider error HTTP {response.status_code}")
            try:
                body = response.json()
            except ValueError:
                event["outcome"] = "invalid_json"
                raise RuntimeError("Maps Data3 response is not JSON") from None
            places = body.get("data") if isinstance(body, dict) else None
            if not isinstance(places, list):
                event["outcome"] = "invalid_schema"
                raise RuntimeError("Maps Data3 response has no place list")
            event.update(outcome="places" if places else "empty_places", places=len(places))
            if places and response.status_code == 200:
                cache[key] = body
            return body

    upstream.rapid_api_get_request = request
    try:
        yield
    finally:
        upstream.rapid_api_get_request = original
