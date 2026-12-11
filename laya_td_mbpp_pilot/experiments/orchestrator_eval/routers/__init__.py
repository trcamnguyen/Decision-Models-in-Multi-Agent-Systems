"""Router adapters. `build(router_id, config)` returns an object with `decide(RouterInput) -> Decision`."""
from __future__ import annotations


def build(router_id: str, config: dict):
    spec = config["routers"][router_id]
    adapter = spec["adapter"]
    if adapter == "laya":
        from .laya import LayaRouter
        return LayaRouter(router_id, spec, config)
    if adapter == "systemone":
        from .systemone import SystemOneRouter
        return SystemOneRouter(router_id, spec)
    if adapter == "openai_decisions":
        from .openai_decisions import OpenAIDecisionsRouter
        return OpenAIDecisionsRouter(router_id, spec)
    if adapter == "openrouter_chat":
        from .openrouter_chat import OpenRouterChatRouter
        return OpenRouterChatRouter(router_id, spec)
    if adapter == "drex_modal":
        from .selfhosted import DrexModalRouter
        return DrexModalRouter(router_id, spec)
    if adapter == "pplx_modal":
        from .selfhosted import PPLXModalRouter
        return PPLXModalRouter(router_id, spec)
    if adapter == "vllm_modal":
        from .vllm_modal import VLLMModalRouter
        return VLLMModalRouter(router_id, spec)
    raise ValueError(f"unknown adapter {adapter} for {router_id}")
