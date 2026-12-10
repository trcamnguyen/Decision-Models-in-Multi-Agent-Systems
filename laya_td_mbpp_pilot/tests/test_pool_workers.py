from slm_mas.workers.pool import build_messages, extract_last_python_block, load_pool_config, load_template, worker_spec


def test_extract_takes_last_python_block():
    text = "1. plan\n```python\na = 1\n```\nmore\n```python\ndef f():\n    return 2\n```\n"
    assert extract_last_python_block(text) == "def f():\n    return 2\n"


def test_extract_failures():
    assert extract_last_python_block("def f(): pass") is None
    assert extract_last_python_block("```py\nx = 1\n```") is None
    assert extract_last_python_block("```python\ntruncated") is None
    assert extract_last_python_block("") is None


def test_prompts_are_verbatim_and_workers_match_cards():
    config = load_pool_config()
    assert config["system_prompt"] == "You are a Python programmer."
    assert load_template(config, "mbpp_direct_v1") == (
        "Write a Python function that solves the task below. Return only the complete function in a single "
        "```python code block, with no explanation.\n\n{task_prompt}")
    assert load_template(config, "mbpp_plan_v1") == (
        "First write a short numbered plan (at most 5 steps) for solving the task below. Then write the complete "
        "function in a single ```python code block. Do not write anything after the code block.\n\n{task_prompt}")
    assert worker_spec(config, "W_C")["max_new_tokens"] == 1024
    assert worker_spec(config, "W_B")["max_new_tokens"] == 512
    messages = build_messages(config, "mbpp_direct_v1", "{x}\nassert f(1) == 1\n")
    assert messages[1]["content"].endswith("\n\n{x}\nassert f(1) == 1\n")
