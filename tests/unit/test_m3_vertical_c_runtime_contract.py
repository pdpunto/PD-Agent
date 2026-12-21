from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from pd_agent.minecraft import (
    MinecraftObservationType,
    MinecraftTestRunner,
    ObservationRequest,
    effective_observation_config,
)
from pd_agent.minecraft.runner import _item_equipment_semantics_properties


def _request(parameters: dict[str, object], item_id: str = "rubymod:ruby_pickaxe") -> ObservationRequest:
    return ObservationRequest(
        observation_id="equipment",
        observation_type=MinecraftObservationType.ITEM_EQUIPMENT_SEMANTICS,
        profile="equipment_semantics",
        selector={"kind": "item", "item_id": item_id},
        parameters=parameters,
        expected={"semantics_match": True},
    )


TOOL = {"family": "tool", "subtype": "pickaxe", "material": "iron", "attack_damage": 1.0, "attack_speed": -2.8}
ARMOR = {"family": "armor", "slot": "helmet", "material": "chain"}


def test_equipment_request_round_trips_and_exposes_effective_params() -> None:
    request = _request(TOOL)
    assert ObservationRequest.from_dict(request.to_dict()) == request
    observation_type, params = effective_observation_config(request)
    assert observation_type is MinecraftObservationType.ITEM_EQUIPMENT_SEMANTICS
    assert params == {**TOOL, "item_id": "rubymod:ruby_pickaxe"}


@pytest.mark.parametrize(
    "parameters",
    [
        {**TOOL, "subtype": "sword"},
        {**TOOL, "material": "ruby"},
        {**TOOL, "slot": "helmet"},
        {key: value for key, value in TOOL.items() if key != "attack_speed"},
        {**ARMOR, "attack_damage": 1.0},
        {**ARMOR, "slot": "body"},
        {"family": "shield", "slot": "helmet", "material": "iron"},
    ],
)
def test_equipment_request_rejects_invalid_semantics(parameters: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _request(parameters)


def test_equipment_request_rejects_bad_selector_and_expected() -> None:
    with pytest.raises(ValueError, match="namespaced"):
        _request(TOOL, item_id="ruby_pickaxe")
    with pytest.raises(ValueError, match="profile or expected"):
        ObservationRequest(
            observation_id="equipment",
            observation_type=MinecraftObservationType.ITEM_EQUIPMENT_SEMANTICS,
            profile="equipment_semantics",
            selector={"kind": "item", "item_id": "rubymod:ruby_pickaxe"},
            parameters=TOOL,
            expected={"semantics_match": False},
        )


def test_launch_properties_are_scalar_and_family_specific() -> None:
    assert _item_equipment_semantics_properties({**TOOL, "item_id": "rubymod:ruby_pickaxe"}) == (
        "rubymod:ruby_pickaxe", "tool", "pickaxe", "iron", "1.0", "-2.8",
    )
    assert _item_equipment_semantics_properties({**ARMOR, "item_id": "rubymod:ruby_helmet"}) == (
        "rubymod:ruby_helmet", "armor", "helmet", "chain", "", "",
    )


def _classify(tmp_path: Path, functional_result: str, actual: dict[str, object], error_code: str | None = None):
    runner = MinecraftTestRunner(project_root=tmp_path)
    target = SimpleNamespace(path=tmp_path / "target.jar", sha256="a" * 64, mod_id="rubymod")
    harness_result = {
        "target_loaded": True,
        "target_origin_resolved": True,
        "target_sha_match": True,
        "server_started": True,
        "shutdown_requested": True,
        "functional_test_result": functional_result,
        "observation_type": "ITEM_EQUIPMENT_SEMANTICS",
        "observation_expected": {"semantics_match": True},
        "observation_actual": actual,
        "reason": "equipment semantics compared",
    }
    if error_code:
        harness_result["error_code"] = error_code
    return runner._classify_runtime(
        process={"timed_out": False, "exit_code": 0},
        harness_result=harness_result,
        latest_log=None,
        launch_mode="pass",
        target=target,
        timeout_seconds=30,
        observation_id="equipment",
    )


def test_harness_pass_result_is_normalized(tmp_path: Path) -> None:
    actual = {"semantics_match": True, "checks": [{"name": "durability", "expected": 250, "actual": 250, "pass": True}]}
    status, _reason, metadata = _classify(tmp_path, "PASS", actual)
    assert status.value == "PASS"
    observation = metadata["observation_result"]
    assert observation["observation_type"] == "ITEM_EQUIPMENT_SEMANTICS"
    assert observation["actual"] == actual
    assert observation["error"] is None


def test_harness_mismatch_names_the_failing_property(tmp_path: Path) -> None:
    actual = {"semantics_match": False, "checks": [{"name": "attack_damage", "expected": 5.0, "actual": 4.0, "pass": False}]}
    status, _reason, metadata = _classify(tmp_path, "FAIL", actual, error_code="EQUIPMENT_SEMANTICS_MISMATCH")
    assert status.value == "FAIL"
    observation = metadata["observation_result"]
    assert observation["error"]["code"] == "EQUIPMENT_SEMANTICS_MISMATCH"
    assert observation["actual"]["checks"][0]["name"] == "attack_damage"
