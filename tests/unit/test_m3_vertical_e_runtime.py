"""Vertical E lot E6: MATERIAL_SEMANTICS runtime observation and harness probes."""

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
from pd_agent.minecraft.runner import MATERIAL_SEMANTICS_PROPERTY_NAMES, _material_semantics_properties
from tests.unit.test_m3_vertical_c_resolver import _runtime, resolve_contract

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
L11 = FIXTURES / "l11_minecraft_harness"
M26 = FIXTURES / "fabric_26_2_minecraft_harness"
JAVA = Path("src/main/java/dev/pdpunto/l11harness")

SAPPHIRE = {
    "blocks": [
        {"block_id": "gemmod:sapphire_ore", "vanilla_block_id": "minecraft:diamond_ore"},
        {"block_id": "gemmod:sapphire_block", "vanilla_block_id": "minecraft:diamond_block"},
    ],
    "ore_drops": [{"block_id": "gemmod:sapphire_ore", "drop_item_id": "gemmod:sapphire"}],
    "placed_features": ["gemmod:ore_sapphire", "gemmod:ore_sapphire_buried"],
    "sample_biome": "minecraft:plains",
}


def _request(parameters: dict[str, object], material_id: str = "gemmod:sapphire") -> ObservationRequest:
    return ObservationRequest(
        observation_id="material",
        observation_type=MinecraftObservationType.MATERIAL_SEMANTICS,
        profile="material_semantics",
        selector={"kind": "material", "material_id": material_id},
        parameters=parameters,
        expected={"semantics_match": True},
    )


def test_material_request_round_trips_and_exposes_effective_params() -> None:
    request = _request(SAPPHIRE)
    assert ObservationRequest.from_dict(request.to_dict()) == request
    observation_type, params = effective_observation_config(request)
    assert observation_type is MinecraftObservationType.MATERIAL_SEMANTICS
    assert params == {**SAPPHIRE, "material_id": "gemmod:sapphire"}


@pytest.mark.parametrize("parameters", [
    {**SAPPHIRE, "blocks": []},
    {**SAPPHIRE, "blocks": [{"block_id": "sapphire_ore", "vanilla_block_id": "minecraft:diamond_ore"}]},
    {**SAPPHIRE, "blocks": [{"block_id": "gemmod:sapphire_ore"}]},
    {**SAPPHIRE, "ore_drops": [{"block_id": "gemmod:ruby_ore", "drop_item_id": "gemmod:ruby"}]},
    {**SAPPHIRE, "placed_features": []},
    {**SAPPHIRE, "sample_biome": "plains"},
    {**SAPPHIRE, "colour": "blue"},
    {key: value for key, value in SAPPHIRE.items() if key != "ore_drops"},
])
def test_material_request_rejects_invalid_semantics(parameters: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _request(parameters)


def test_material_request_rejects_bad_selector() -> None:
    with pytest.raises(ValueError, match="namespaced"):
        _request(SAPPHIRE, material_id="sapphire")


def test_launch_properties_are_flat_and_shell_safe() -> None:
    assert _material_semantics_properties({**SAPPHIRE, "material_id": "gemmod:sapphire"}) == (
        "gemmod:sapphire",
        "gemmod:sapphire_block=minecraft:diamond_block,gemmod:sapphire_ore=minecraft:diamond_ore",
        "gemmod:sapphire_ore=gemmod:sapphire",
        "gemmod:ore_sapphire,gemmod:ore_sapphire_buried",
        "minecraft:plains",
    )


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
@pytest.mark.parametrize(("material", "drop", "biome"), [
    ("sapphire", "sapphire", "minecraft:plains"),
    ("tin", "raw_tin", "minecraft:plains"),
    ("jade", "jade", "minecraft:jagged_peaks"),
])
def test_material_request_adds_one_runnable_probe(tmp_path: Path, platform: str, material: str, drop: str, biome: str) -> None:
    contract = resolve_contract(tmp_path, {"material": {"id": material}}, platform=platform)

    spec = runtime_spec_from_requirement(_runtime(contract).to_dict())

    probes = [item for item in spec.observations if item.observation_type is MinecraftObservationType.MATERIAL_SEMANTICS]
    assert len(probes) == 1
    probe = probes[0]
    assert probe.selector == {"kind": "material", "material_id": f"examplemod:{material}"}
    assert probe.parameters["ore_drops"] == [
        {"block_id": f"examplemod:{material}_ore", "drop_item_id": f"examplemod:{drop}"},
        {"block_id": f"examplemod:deepslate_{material}_ore", "drop_item_id": f"examplemod:{drop}"},
    ]
    assert probe.parameters["sample_biome"] == biome
    vanilla = {pair["block_id"]: pair["vanilla_block_id"] for pair in probe.parameters["blocks"]}
    assert vanilla[f"examplemod:{material}_block"].startswith("minecraft:")


def test_data_without_its_ores_adds_no_probe(tmp_path: Path) -> None:
    payload = {"material_data": [{"declaration_key": "sapphire-data", "material_id": "sapphire", "model": "diamond"}]}
    contract = resolve_contract(tmp_path, payload)

    observations = _runtime(contract).spec["observations"]
    assert not [item for item in observations if item["observation_type"] == "MATERIAL_SEMANTICS"]


def _classify(tmp_path: Path, functional_result: str, actual: dict[str, object], error_code: str | None = None):
    runner = MinecraftTestRunner(project_root=tmp_path)
    target = SimpleNamespace(path=tmp_path / "target.jar", sha256="a" * 64, mod_id="gemmod")
    harness_result = {
        "target_loaded": True, "target_origin_resolved": True, "target_sha_match": True,
        "server_started": True, "shutdown_requested": True,
        "functional_test_result": functional_result,
        "observation_type": "MATERIAL_SEMANTICS",
        "observation_expected": {"semantics_match": True},
        "observation_actual": actual,
        "reason": "material semantics compared",
    }
    if error_code:
        harness_result["error_code"] = error_code
    return runner._classify_runtime(
        process={"timed_out": False, "exit_code": 0}, harness_result=harness_result, latest_log=None,
        launch_mode="pass", target=target, timeout_seconds=30, observation_id="material",
    )


def test_harness_pass_and_mismatch_are_normalized(tmp_path: Path) -> None:
    status, _reason, metadata = _classify(tmp_path, "PASS", {"semantics_match": True, "checks": []})
    assert status.value == "PASS"
    assert metadata["observation_result"]["observation_type"] == "MATERIAL_SEMANTICS"
    assert metadata["observation_result"]["error"] is None

    check = {"name": "drops_with_silk_touch gemmod:sapphire_ore", "expected": "gemmod:sapphire_ore", "actual": "gemmod:sapphire", "pass": False}
    status, _reason, metadata = _classify(tmp_path, "FAIL", {"semantics_match": False, "checks": [check]}, "MATERIAL_SEMANTICS_MISMATCH")
    assert status.value == "FAIL"
    assert metadata["observation_result"]["error"]["code"] == "MATERIAL_SEMANTICS_MISMATCH"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_harnesses_route_material_semantics_to_the_probes() -> None:
    assert 'OBSERVATION_MATERIAL_SEMANTICS = "MATERIAL_SEMANTICS"' in _read(L11 / JAVA / "HarnessConfig.java")
    assert "MaterialSemanticsProbe.observe(config, identity, server, world)" in _read(L11 / JAVA / "HarnessRunner.java")
    assert '"MATERIAL_SEMANTICS_MISMATCH"' in _read(L11 / JAVA / "HarnessResult.java")
    assert '"MATERIAL_SEMANTICS"' in _read(M26 / JAVA / "HarnessConfig26_2.java")
    assert "MaterialSemanticsProbe26_2.observe(config, identity, server)" in _read(M26 / JAVA / "L262HarnessMod.java")
    assert '"MATERIAL_SEMANTICS_MISMATCH"' in _read(M26 / JAVA / "HarnessResult26_2.java")


@pytest.mark.parametrize("harness", [L11, M26])
def test_harness_build_forwards_every_material_property(harness: Path) -> None:
    build = _read(harness / "build.gradle.kts")
    for name in MATERIAL_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name.removeprefix("pd.agent.observation")}"' in build


@pytest.mark.parametrize("probe", [L11 / JAVA / "MaterialSemanticsProbe.java", M26 / JAVA / "MaterialSemanticsProbe26_2.java"])
def test_probes_read_every_property_and_check_mining_drops_and_worldgen(probe: Path) -> None:
    source = _read(probe)
    for name in MATERIAL_SEMANTICS_PROPERTY_NAMES:
        assert f'"{name}"' in source
    checks = set(re.findall(r'record\("([a-z_]+)', source))
    assert checks == {
        "block_registered", "block_tags", "drops_without_silk_touch", "silk_touch_available", "drops_with_silk_touch",
        "sample_biome", "placed_feature_registered", "placed_feature_in_biome",
    }
    for tag in ("mineable/pickaxe", "needs_stone_tool", "needs_iron_tool", "needs_diamond_tool"):
        assert f'"{tag}"' in source
