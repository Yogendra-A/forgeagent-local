import pytest
from forge_agent.agent.planner import Planner, PlanStep, Plan
from forge_agent.config.settings import settings

def test_planner_schema_validation():
    # Make sure we can validate a standard plan structure
    plan_data = {
        "steps": [
            {
                "step_index": 1,
                "action_name": "notepad_open",
                "arguments": {},
                "description": "Open Notepad window"
            },
            {
                "step_index": 2,
                "action_name": "notepad_write",
                "arguments": {"text": "hello"},
                "description": "Write text"
            }
        ]
    }
    
    plan = Plan.model_validate(plan_data)
    assert len(plan.steps) == 2
    assert plan.steps[0].action_name == "notepad_open"
    assert plan.steps[1].arguments == {"text": "hello"}

def test_planner_policy_validation():
    planner = Planner()
    
    # Validation check: Invented/illegal action name should fail
    bad_step = PlanStep(
        step_index=1,
        action_name="unsupported_malicious_tool",
        arguments={},
        description="Exploit action"
    )
    with pytest.raises(PermissionError):
        planner._validate_step_policy(bad_step)

    # Validation check: Escaping file paths should fail
    bad_path_step = PlanStep(
        step_index=1,
        action_name="notepad_save",
        arguments={"filename": "../outside.txt"},
        description="Escape path"
    )
    with pytest.raises(PermissionError):
        planner._validate_step_policy(bad_path_step)

def test_planner_rule_based_fallback():
    planner = Planner()
    
    # When offline or Ollama is missing, plan falls back to rule-based template
    plan = planner.plan("open notepad and write 'hello world' then save as test.txt")
    assert len(plan.steps) == 3
    assert plan.steps[0].action_name == "notepad_open"
    assert plan.steps[1].arguments["text"] == "hello world"
    assert plan.steps[2].arguments["filename"] == "test.txt"
