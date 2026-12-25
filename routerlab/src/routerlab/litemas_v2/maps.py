"""Use the Maps Data3 adapter from the official refresh, scoped to one worker process."""
from contextlib import contextmanager
from types import SimpleNamespace
import time
from unittest.mock import patch


@contextmanager
def data3(ledger, gates):
    from tool_sandbox.tools import rapid_api_search_tools as upstream
    import rerun_toolsandbox_official_maps as refresh
    from . import ROOT
    maps=refresh.maps
    lock,next_allowed,cache_lock=gates
    original=upstream.rapid_api_get_request
    get=upstream.requests.get
    events=[]
    def request(url,*args,**kwargs):
        if url!=maps.pilot.MAPS_NEW:
            return get(url,*args,**kwargs)
        start=time.monotonic()
        try:
            response=get(url,*args,**kwargs)
        except Exception:
            ledger.waits.append((start,time.monotonic()))
            raise
        if not response.ok:
            ledger.waits.append((start,time.monotonic()))
        return response
    def wait(seconds):
        start=time.monotonic()
        time.sleep(seconds)
        if seconds>0:
            ledger.waits.append((start,time.monotonic()))
    with patch.object(upstream,'rapid_api_get_request',original),patch.object(
            maps.pilot,'_api',events),patch.object(maps,'sleep',wait),patch.object(upstream.requests,'get',request):
        maps.install_stable_maps(lock,next_allowed)
        refresh.install_maps_cache(ROOT/'runs/litemas_v2',cache_lock)
        try:
            yield
        finally:
            ledger.simulation_events.extend(events)
            if events and events[-1].get('outcome') not in ('places','empty_places'):
                ledger.failed=True
