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
from pd_agent.minecraft.runner import ENTITY_SEMANTICS_PROPERTY_NAMES, _entity_semantics_properties
from tests.unit.test_m3_vertical_c_resolver import _runtime, resolve_contract
from tests.unit.test_m3_vertical_d_resolver import ruby_zombie_payload

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
L11 = FIXTURES / "l11_minecraft_harness"
M26 = FIXTURES / "fabric_26_2_minecraft_harness"
JAVA = Path("src/main/java/dev/pdpunto/l11harness")

ZOMBIE = {
    "base": "zombie", "spawn_group": "MONSTER",
    "attributes": {"max_health": 30.0, "attack_damage": 4.0},
    "drops": True,
    "spawn_egg_item_id": "rubymod:ruby_zombie_spawn_egg",
    "natural_spawn": {"dimension": "overworld", "weight": 20, "min_group": 1, "max_group": 3},
}


def _request(parameters: dict[str, object], entity_id: str = "rubymod:ruby_zombie") -> ObservationRequest:
    return ObservationRequest(
        observation_id="entity",
        observation_type=MinecraftObservationType.ENTITY_SEMANTICS,
        profile="entity_semantics",
        selector={"kind": "entity", "entity_id": entity_id},
        parameters=parameters,
        expected={"semantics_match": True},
    )


def test_entity_request_round_trips_and_exposes_effective_params() -> None:
    request = _request(ZOMBIE)
    assert ObservationRequest.from_dict(request.to_dict()) == request
    observation_type, params = effective_observation_config(request)
    assert observation_type is MinecraftObservationType.ENTITY_SEMANTICS
    assert params == {**ZOMBIE, "entity_id": "rubymod:ruby_zombie"}


@pytest.mark.parametrize("parameters", [
    {**ZOMBIE, "base": "dragon"},
    {**ZOMBIE, "spawn_group": "CREATURE"},
    {**ZOMBIE, "attributes": {"max_health": 5000.0}},
    {**ZOMBIE, "drops": "yes"},
    {**ZOMBIE, "spawn_egg_item_id": "ruby_zombie_spawn_egg"},
    {**ZOMBIE, "natural_spawn": {"dimension": "moon", "weight": 20}},
    {**ZOMBIE, "colour": "red"},
    {key: value for key, value in ZOMBIE.items() if key != "drops"},
    {"base": "cow", "spawn_group": "CREATURE", "attributes": {"attack_damage": 2.0}, "drops": False},
])
def test_entity_request_rejects_invalid_semantics(parameters: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _request(parameters)


def test_entity_request_rejects_bad_selector() -> None:
    with pytest.raises(ValueError, match="namespaced"):
        _request(ZOMBIE, entity_id="ruby_zombie")


def test_launch_properties_are_flat_and_shell_safe() -> None:
    assert _entity_semantics_properties({**ZOMBIE, "entity_id": "rubymod:ruby_zombie"}) == (
        "rubymod:ruby_zombie", "zombie", "MONSTER", "attack_damage=4.0,max_health=30.0", "true",
        "rubymod:ruby_zombie_spawn_egg", "overworld,20,1,3",
    )
    calm = {"entity_id": "rubymod:calm_cow", "base": "cow", "spawn_group": "CREATURE", "attributes": {}, "drops": False}
    assert _entity_semantics_properties(calm) == ("rubymod:calm_cow", "cow", "CREATURE", "none", "false", "none", "none")


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_resolved_contract_becomes_a_runnable_runtime_spec(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path, ruby_zombie_payload(), platform=platform)

    spec = runtime_spec_from_requirement(_runtime(contract).to_dict())

    entity = next(item for item in spec.observations if item.observation_type is MinecraftObservationType.ENTITY_SEMANTICS)
    assert entity.selector == {"kind": "entity", "entity_id": "examplemod:ruby_zombie"}
    assert entity.parameters["natural_spawn"]["dimension"] == "overworld"


def _classify(tmp_path: Path, functional_result: str, actual: dict[str, object], error_code: str | None = None):
    runner = MinecraftTestRunner(project_root=tmp_path)
    target = SimpleNamespace(path=tmp_path / "target.jar", sha256="a" * 64, mod_id="rubymod")
    harness_result = {
        "target_loaded": True, "target_origin_resolved": True, "target_sha_match": True,
        "server_started": True, "shutdown_requested": True,
        "functional_test_result": functional_result,
        "observation_type": "ENTITY_SEMANTICS",
        "observation_expected": {"semantics_match": True},
        "observation_actual": actual,
        "reason": "entity semantics compared",
    }
    if error_code:
        harness_result["error_code"] = error_code
    return runner._classify_runtime(
        process={"timed_out": False, "exit_code": 0}, harness_result=harness_result, latest_log=None,
        launch_mode="pass", target=target, timeout_seconds=30, observation_id="entity",
    )


def test_harness_pass_and_mismatch_are_normalized(tmp_path: Path) -> None:
    status, _reason, metadata = _classify(tmp_path, "PASS", {"semantics_match": True, "checks": []})
    assert status.value == "PASS"
    assert metadata["observation_result"]["observation_type"] == "ENTITY_SEMANTICS"
    assert metadata["observation_result"]["error"] is None

    actual = {"semantics_match": False, "checks": [{"name": "attribute_max_health", "expected": 30.0, "actual": 20.0, "pass": False}]}
    status, _reason, metadata = _classify(tmp_path, "FAIL", actual, error_code="ENTITY_SEMANTICS_MISMATCH")
    assert status.value == "FAIL"
    assert metadata["observation_result"]["error"]["code"] == "ENTITY_SEMANTICS_MISMATCH"
    assert metadata["observation_result"]["actual"]["checks"][0]["name"] == "attribute_max_health"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_harnesses_route_entity_semantics_to_the_probes() -> None:
    assert 'OBSERVATION_ENTITY_SEMANTICS = "ENTITY_SEMANTICS"' in _read(L11 / JAVA / "HarnessConfig.java")
    assert "EntitySemanticsProbe.observe(config, identity, server, world)" in _read(L11 / JAVA / "HarnessRunner.java")
    assert '"ENTITY_SEMANTICS_MISMATCH"' in _read(L11 / JAVA / "HarnessResult.java")
    assert '"ENTITY_SEMANTICS"' in _read(M26 / JAVA / "HarnessConfig26_2.java")
    assert "EntitySemanticsProbe26_2.observe(config, identity, server)" in _read(M26 / JAVA / "L262HarnessMod.java")
    assert '"ENTITY_SEMANTICS_MISMATCH"' in _read(M26 / JAVA / "HarnessResult26_2.java")


@pytest.mark.parametrize("harness", [L11, M26])
def test_harness_build_forwards_every_entity_property(harness: Path) -> None:
    build = _read(harness / "build.gradle.kts")
    for name in ENTITY_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name.removeprefix("pd.agent.observation")}"' in build


@pytest.mark.parametrize("probe", [L11 / JAVA / "EntitySemanticsProbe.java", M26 / JAVA / "EntitySemanticsProbe26_2.java"])
def test_probes_check_every_declared_property_and_read_every_forwarded_one(probe: Path) -> None:
    from pd_agent.fabric.entities import ATTRIBUTE_RANGES, ENTITY_BASES, NATURAL_SPAWN_DIMENSIONS

    source = _read(probe)
    for name in ENTITY_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name}"' in source
    checks = set(re.findall(r'record\("([a-z_]+)"', source))
    assert checks == {
        "registry_entry", "spawn_group", "base_class", "attribute_", "loot_table_key", "loot_table_loaded",
        "spawn_egg_registered", "spawn_egg_type", "natural_spawn_weight", "natural_spawn_group",
    }
    cases = set(re.findall(r'case "([a-z]+)" ->', source))
    assert cases == set(ENTITY_BASES) | set(NATURAL_SPAWN_DIMENSIONS)
    for attribute in ATTRIBUTE_RANGES:
        assert f'table.put("{attribute}"' in source
