"""Transport-only retry for throttled calls. Same input, provider and frozen config."""
import os
import time
from unittest.mock import patch

import run_tau2_global_v2 as runner
from litellm.exceptions import RateLimitError
from tau2.utils import llm_utils

original=llm_utils.completion
play=runner.play


def retry_play(arm,job):
    def completion(*args,**kwargs):
        for attempt in range(5):
            try:
                return original(*args,**kwargs)
            except RateLimitError:
                if attempt==4:
                    raise
                wait=min(40,5*2**attempt)+os.getpid()%4
                event=dict(arm=arm,id=job[1],timestamp=time.time(),attempt=attempt+1,
                           model=kwargs.get("model"),wait=wait)
                path=runner.OUT/arm/"dual"/job[1]/f"throttle-{time.time_ns()}.json"
                runner.s.save(path,event)
                print("429",arm,job[1],wait,flush=True)
                time.sleep(wait)
    with patch.object(llm_utils,"completion",completion):
        return play(arm,job)


if __name__=="__main__":
    with patch.object(runner,"play",retry_play):
        raise SystemExit(runner.main())
