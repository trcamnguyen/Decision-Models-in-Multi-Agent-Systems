"""Only grade cached native runs with failed HTTP evaluation. No agent rerun."""
import os
from unittest.mock import patch
from run_tau2_jev_litemas import OUT,play,s,ref,balance
from pathlib import Path

def main():
    for env in (s.ROOT/".env",s.ROOT.parent/".env"):s.load_dotenv(env,override=False)
    config=s.read(OUT/"protocol.json")
    ref.v1.frozen()
    for path,sha in config["sources"].items():
        assert s.digest(s.ROOT/path)==sha
    for eid in config["paired"]["order"]:
        p=OUT/"dual"/eid
        src=p/"trajectory.json"
        if (p/"result.json").exists() or not src.exists():continue
        errors=[s.read(x) for x in p.glob("error-*.json")]
        if not any(e["stage"]=="evaluation" for e in errors):continue
        data=s.read(src)
        dom=data["domain"]
        assert eid==data["id"] and data["mode"]=="dual" and data["simulation"]["seed"]==42
        old=s.digest(src)
        cfg=s.conf(dom,"dual",[data["simulation"]["task_id"]])
        loaded=s.pin_language_artifacts(cfg)
        task,=s.select_run_tasks(cfg,loaded)
        ctx=s.resolve_task(loaded,task,42)
        assert balance()>0.045
        original=s.judge.generate
        def bounded(**kwargs):
            if kwargs["model"]==s.JUDGE:kwargs["max_tokens"]=4096
            return original(**kwargs)
        with patch.object(s.judge,"generate",bounded):
            res=play(("dual",eid,cfg,task,ctx))
        assert s.digest(src)==old
        s.save(p/"rescore.json",dict(trajectory_sha256=old,nl_assertions_max_tokens=4096,scored=res[1] is not None))
        print(res,flush=True)
if __name__=="__main__":main()
