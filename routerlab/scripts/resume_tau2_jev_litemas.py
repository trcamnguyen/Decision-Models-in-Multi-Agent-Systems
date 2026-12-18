"""Sequential transport recovery only for incomplete episodes with recorded 429s."""
import time,os
from unittest.mock import patch
from run_tau2_jev_litemas import OUT,prepare,s,ref,play,balance,SECONDS
from litellm.exceptions import RateLimitError

def main():
    for env in (s.ROOT/".env",s.ROOT.parent/".env"):s.load_dotenv(env,override=False)
    config,jobs=prepare()
    assert s.read(OUT/"protocol.json")==config
    b=s.read(OUT/"budget.json")
    t0=time.monotonic()
    original=ref.llm_utils.completion
    for j in jobs:
        p=OUT/"dual"/j[1]
        if (p/"result.json").exists() or (p/"trajectory.json").exists():continue
        if not any(s.read(f)["status"]==429 for f in p.glob("error-*.json")):continue
        available=balance()
        print(j[1],"remaining",available,flush=True)
        if available<0.095 or b["charged_seconds"]+time.monotonic()-t0>SECONDS:break
        def throttle(*args,**kwargs):
            if time.monotonic()-t0+b["charged_seconds"]>SECONDS:raise TimeoutError("GPU reserve")
            for delay in (12,25,None):
                try:return original(*args,**kwargs)
                except RateLimitError:
                    if delay is None:raise
                    print("backoff",j[1],delay,flush=True)
                    s.save(p/f"throttle-{time.time_ns()}.json",dict(model=kwargs.get("model"),wait=delay))
                    time.sleep(delay)
        with patch.object(ref.llm_utils,"completion",throttle):
            print(play(j),flush=True)
        s.save(OUT/f"recovery-{j[1]}.json",dict(start=available,end=balance(),cumulative_seconds=time.monotonic()-t0))
    ref.v1.frozen()
    print("total scored",len(list(OUT.glob("dual/*/result.json"))),flush=True)
if __name__=="__main__":main()
