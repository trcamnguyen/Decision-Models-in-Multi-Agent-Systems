"""Isolated evaluator-only counterfactual. Never writes to the original episode."""
from run_tau2_jev_litemas import OUT,s
p=OUT/"dual"/"airline-041"
raw=s.read(p/"trajectory.json")["simulation"]
cfg=s.conf("airline","dual",[raw["task_id"]])
loaded=s.pin_language_artifacts(cfg)
task,=s.select_run_tasks(cfg,loaded)
ctx=s.resolve_task(loaded,task,42)
obj=s.build_text_orchestrator(cfg,task,seed=42,language_context=ctx)
results={}
for reverse in [False,True]:
    sim=s.SimulationRun.model_validate(raw).model_copy(deep=True)
    call,=[c for m in sim.messages if m.role=="assistant" for c in m.tool_calls or [] if c.name=="update_reservation_passengers"]
    if reverse:
        # The recorded return value echoes the updated reservation. Keep strict replay.
        call.arguments["passengers"].reverse()
        tool,=[m for m in sim.messages if m.role=="tool" and m.id==call.id]
        value=s.json.loads(tool.content)
        value["passengers"].reverse()
        assert value["passengers"]==call.arguments["passengers"]
        tool.content=s.json.dumps(value)
    res=s.evaluate_simulation(simulation=sim,task=task,evaluation_type=s.EvaluationType.ENV,solo_mode=False,
        domain="airline",env_kwargs=s._build_env_kwargs(cfg,task,language_context=ctx) or None,
        communicate_scoring=obj.call_context.communicate_scoring,customer_language=ctx.provider_language)
    results["reversed" if reverse else "observed"]=res.db_check.model_dump(mode="json")
print(results)
s.save(OUT/"order_check.json",results)
