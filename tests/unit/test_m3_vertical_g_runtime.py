"""Vertical G lot G5: BEHAVIOR_SEMANTICS runtime observation and harness probes."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from pd_agent.minecraft import (
    MinecraftObservationType,
    MinecraftTestRunner,
    ObservationRequest,
    effective_observation_config,
    runtime_spec_from_requirement,
)
from pd_agent.minecraft.runner import BEHAVIOR_SEMANTICS_PROPERTY_NAMES, _behavior_semantics_properties
from tests.unit.test_m3_vertical_c_resolver import _runtime, resolve_contract
from tests.unit.test_m3_vertical_g_behaviors import _behavior_payload

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
L11 = FIXTURES / "l11_minecraft_harness"
M26 = FIXTURES / "fabric_26_2_minecraft_harness"
JAVA = Path("src/main/java/dev/pdpunto/l11harness")

SWORD = {
    "behaviors": [{"trigger": "on_hit", "action": "lightning", "target": "target", "chance": 0.25}],
    "cooldown_ticks": 0,
    "food_model": "",
}
PIE = {
    "behaviors": [{
        "trigger": "on_eat", "action": "apply_effect", "effect": "minecraft:night_vision", "seconds": 120, "level": 1, "target": "self",
    }],
    "cooldown_ticks": 0,
    "food_model": "minecraft:golden_apple",
}


def _request(parameters: dict[str, object], owner: str = "item", owner_id: str = "gemmod:thunder_sword") -> ObservationRequest:
    return ObservationRequest(
        observation_id="behavior",
        observation_type=MinecraftObservationType.BEHAVIOR_SEMANTICS,
        profile="behavior_semantics",
        selector={"kind": "behavior", "owner": owner, "owner_id": owner_id},
        parameters=parameters,
        expected={"semantics_match": True},
    )


def test_behavior_request_round_trips_and_exposes_effective_params() -> None:
    request = _request(SWORD)
    assert ObservationRequest.from_dict(request.to_dict()) == request
    observation_type, params = effective_observation_config(request)
    assert observation_type is MinecraftObservationType.BEHAVIOR_SEMANTICS
    assert params == {**SWORD, "owner": "item", "owner_id": "gemmod:thunder_sword"}


@pytest.mark.parametrize("parameters", [
    {**SWORD, "behaviors": [], "food_model": ""},
    {**SWORD, "behaviors": [{"trigger": "on_step", "action": "heal", "target": "self"}]},
    {**SWORD, "behaviors": [{"trigger": "on_hit", "action": "explode", "target": "target"}]},
    {**SWORD, "behaviors": [{"trigger": "on_hit", "action": "damage", "target": "world"}]},
    {**SWORD, "behaviors": [{"trigger": "on_hit", "action": "damage", "target": "target", "amount": -1}]},
    {**SWORD, "behaviors": [{"trigger": "on_hit", "action": "damage", "target": "target", "colour": "red"}]},
    {**SWORD, "behaviors": [{"trigger": "on_eat", "action": "apply_effect", "target": "self", "effect": "speed"}]},
    {**SWORD, "cooldown_ticks": 1.5},
    {**SWORD, "food_model": "golden_apple"},
    {key: value for key, value in SWORD.items() if key != "food_model"},
])
def test_behavior_request_rejects_invalid_semantics(parameters: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _request(parameters)


def test_behavior_request_rejects_bad_selector() -> None:
    with pytest.raises(ValueError, match="namespaced"):
        _request(SWORD, owner_id="thunder_sword")
    with pytest.raises(ValueError, match="owner item or block"):
        _request(SWORD, owner="entity")


def test_launch_properties_are_flat_and_shell_safe() -> None:
    sword = _behavior_semantics_properties({**SWORD, "owner": "item", "owner_id": "gemmod:thunder_sword"})
    pie = _behavior_semantics_properties({**PIE, "owner": "item", "owner_id": "gemmod:glow_pie"})

    assert sword == ("item", "gemmod:thunder_sword", "on_hit/lightning/target/-/0/0/0/0.25", "0", "-")
    assert pie == ("item", "gemmod:glow_pie", "on_eat/apply_effect/self/minecraft:night_vision/1/2400/0/1", "0", "minecraft:golden_apple")
    for value in (*sword, *pie):
        assert re.fullmatch(r"[a-z0-9_:./,-]+", value)


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_behavior_request_adds_one_probe_per_owner(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path, _behavior_payload(), platform=platform)

    spec = runtime_spec_from_requirement(_runtime(contract).to_dict())

    probes = {
        item.selector["owner_id"]: item
        for item in spec.observations if item.observation_type is MinecraftObservationType.BEHAVIOR_SEMANTICS
    }
    assert set(probes) == {"examplemod:thunder_sword", "examplemod:glow_pie", "examplemod:frost_berry", "examplemod:healing_pad"}
    assert probes["examplemod:thunder_sword"].parameters["behaviors"][0]["action"] == "lightning"
    assert probes["examplemod:glow_pie"].parameters["food_model"] == "minecraft:golden_apple"
    assert probes["examplemod:frost_berry"].parameters["food_model"].startswith("minecraft:")
    assert probes["examplemod:healing_pad"].selector["owner"] == "block"
    assert probes["examplemod:healing_pad"].parameters["food_model"] == ""
    for probe in probes.values():
        assert probe.observation_id == f"vertical-g-behavior-semantics-{probe.selector['owner_id'].split(':')[1]}"


def test_items_without_behaviors_or_food_add_no_probe(tmp_path: Path) -> None:
    payload = {"items": [{"declaration_key": "plain", "item_id": "plain_gem"}]}
    contract = resolve_contract(tmp_path, payload)

    observations = _runtime(contract).spec["observations"]
    assert not [item for item in observations if item["observation_type"] == "BEHAVIOR_SEMANTICS"]


def _classify(tmp_path: Path, functional_result: str, actual: dict[str, object], error_code: str | None = None):
    runner = MinecraftTestRunner(project_root=tmp_path)
    target = SimpleNamespace(path=tmp_path / "target.jar", sha256="a" * 64, mod_id="gemmod")
    harness_result = {
        "target_loaded": True, "target_origin_resolved": True, "target_sha_match": True,
        "server_started": True, "shutdown_requested": True,
        "functional_test_result": functional_result,
        "observation_type": "BEHAVIOR_SEMANTICS",
        "observation_expected": {"semantics_match": True},
        "observation_actual": actual,
        "reason": "behavior semantics compared",
    }
    if error_code:
        harness_result["error_code"] = error_code
    return runner._classify_runtime(
        process={"timed_out": False, "exit_code": 0}, harness_result=harness_result, latest_log=None,
        launch_mode="pass", target=target, timeout_seconds=30, observation_id="behavior",
    )


def test_harness_pass_and_mismatch_are_normalized(tmp_path: Path) -> None:
    status, _reason, metadata = _classify(tmp_path, "PASS", {"semantics_match": True, "checks": []})
    assert status.value == "PASS"
    assert metadata["observation_result"]["observation_type"] == "BEHAVIOR_SEMANTICS"
    assert metadata["observation_result"]["error"] is None

    check = {"name": "behavior on_hit/lightning", "expected": "ok", "actual": "no bolt", "pass": False}
    status, _reason, metadata = _classify(tmp_path, "FAIL", {"semantics_match": False, "checks": [check]}, "BEHAVIOR_SEMANTICS_MISMATCH")
    assert status.value == "FAIL"
    assert metadata["observation_result"]["error"]["code"] == "BEHAVIOR_SEMANTICS_MISMATCH"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_harnesses_route_behavior_semantics_to_the_probes() -> None:
    assert '"BEHAVIOR_SEMANTICS"' in _read(L11 / JAVA / "HarnessConfig.java")
    assert "BehaviorSemanticsProbe.observe(" in _read(L11 / JAVA / "HarnessRunner.java")
    assert '"BEHAVIOR_SEMANTICS_MISMATCH"' in _read(L11 / JAVA / "HarnessResult.java")
    assert '"BEHAVIOR_SEMANTICS"' in _read(M26 / JAVA / "HarnessConfig26_2.java")
    assert "BehaviorSemanticsProbe26_2.observe(config, identity, server)" in _read(M26 / JAVA / "L262HarnessMod.java")
    assert '"BEHAVIOR_SEMANTICS_MISMATCH"' in _read(M26 / JAVA / "HarnessResult26_2.java")


@pytest.mark.parametrize("harness", [L11, M26])
def test_harness_build_forwards_every_behavior_property(harness: Path) -> None:
    build = _read(harness / "build.gradle.kts")
    for name in BEHAVIOR_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name.removeprefix("pd.agent.observation")}"' in build


@pytest.mark.parametrize("probe", [L11 / JAVA / "BehaviorSemanticsProbe.java", M26 / JAVA / "BehaviorSemanticsProbe26_2.java"])
def test_probes_read_every_property_and_check_behaviors_food_and_cooldown(probe: Path) -> None:
    source = _read(probe)
    for name in BEHAVIOR_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name}"' in source
    checks = set(re.findall(r'record\("([a-z_]+)', source))
    assert checks == {
        "item_registered", "block_registered", "behavior", "use_cooldown",
        "food_model", "food_component", "consumable_component", "eaten_hunger_and_saturation",
    }
    for action in ("apply_effect", "heal", "damage", "ignite", "lightning", "launch", "teleport_forward"):
        assert f'"{action}"' in source
