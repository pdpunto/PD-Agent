"""Vertical E lot E4: ore world generation and the data files copied from the model."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from pd_agent.fabric.material_world import MATERIAL_WORLD_API_PROFILES
from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.product.fabric import FabricProductExecutionRunner, ProductFabricTaskContractError
from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_c_resolver import resolve_contract
from tests.unit.test_m3_vertical_e_vanilla_data import _fake_jar
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task


def _payload(model: str = "diamond", material: str = "sapphire") -> dict:
    return {"material_data": [{"declaration_key": f"{material}-data", "material_id": material, "model": model}]}


def _data_spec(contract) -> dict:  # noqa: ANN001
    return next(item.spec for item in contract.validation_requirements if item.spec.get("profile") == "vertical_e_data_v1")


@pytest.mark.parametrize(("platform", "api"), [("1.21.11", "yarn_1_21_11"), ("26.2", "mojang_26_2")])
def test_gem_data_resolves_features_files_and_recipe_probes(tmp_path: Path, platform: str, api: str) -> None:
    contract = resolve_contract(tmp_path, _payload(), platform=platform)
    spec = _data_spec(contract)

    assert spec["api_profile"] == api and spec["biomes"] == "overworld"
    assert spec["placed_features"] == ["ore_sapphire", "ore_sapphire_medium", "ore_sapphire_large", "ore_sapphire_buried"]
    assert spec["source_path"] == "src/main/java/examplemod/SapphireWorldGen.java"
    assert "src/main/resources/data/examplemod/loot_table/blocks/deepslate_sapphire_ore.json" in spec["data_files"]
    observations = next(item for item in contract.validation_requirements if item.kind == "minecraft").spec["observations"]
    recipes = {item["selector"]["recipe_id"] for item in observations if item["observation_type"] == "RECIPE_LOADED"}
    assert {"examplemod:sapphire_from_smelting_sapphire_ore", "examplemod:sapphire_from_blasting_deepslate_sapphire_ore", "examplemod:sapphire_block"} <= recipes


def test_metal_and_emerald_models_follow_vanilla(tmp_path: Path) -> None:
    metal = _data_spec(resolve_contract(tmp_path / "tin", _payload("iron", "tin")))
    assert "tin_ingot_from_smelting_raw_tin" in metal["recipe_ids"]
    assert metal["placed_features"] == ["ore_tin_upper", "ore_tin_middle", "ore_tin_small"]
    assert _data_spec(resolve_contract(tmp_path / "jade", _payload("emerald", "jade")))["biomes"] == "mountains"


def test_world_generation_needs_fabric_api(tmp_path: Path) -> None:
    project, _task, snapshot = _records(tmp_path)
    snapshot = replace(snapshot, detected_versions={k: v for k, v in snapshot.detected_versions.items() if "fabric_api" not in k})
    with pytest.raises(ProductFabricTaskContractError) as error:
        ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, _payload()), snapshot)
    assert error.value.code == "VERTICAL_E_FABRIC_API_MISSING"


def _codes(root: Path, contract) -> set[str]:  # noqa: ANN001
    result = PreBuildWorkspaceValidator().validate(root, contract.to_dict())
    return {violation.code for violation in result.violations if violation.code.startswith("VERTICAL_E_")}


def test_world_generation_source_and_data_files_are_checked(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload())
    spec = _data_spec(contract)
    root = tmp_path / "project"
    (root / "src/main/java/examplemod").mkdir(parents=True)
    (root / "build.gradle").write_text('modImplementation "net.fabricmc.fabric-api:fabric-api:1"', encoding="utf-8")
    profile = MATERIAL_WORLD_API_PROFILES[spec["api_profile"]]
    lines = "\n".join(profile.snippet("examplemod", feature, "overworld") for feature in spec["placed_features"])
    (root / spec["source_path"]).write_text(f"public static void register() {{\n{lines}\n}}\n", encoding="utf-8")
    for path in spec["data_files"]:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("{}", encoding="utf-8")

    assert _codes(root, contract) == set()

    source = root / spec["source_path"]
    source.write_text(source.read_text(encoding="utf-8").replace('"ore_sapphire_buried"', '"ore_diamond_buried"'), encoding="utf-8")
    (root / spec["data_files"][0]).unlink()
    assert _codes(root, contract) == {"VERTICAL_E_WORLDGEN_MISSING", "VERTICAL_E_DATA_MISSING"}


def test_runner_writes_the_model_data_and_merges_shared_tags(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload())
    project_root = tmp_path / "project"
    tag = project_root / "src/main/resources/data/minecraft/tags/block/mineable/pickaxe.json"
    tag.parent.mkdir(parents=True)
    tag.write_text(json.dumps({"replace": False, "values": ["examplemod:ruby_ore"]}), encoding="utf-8")
    jar_root = tmp_path / "gradle/caches/fabric-loom/1.21.11"
    jar_root.mkdir(parents=True)
    _fake_jar(jar_root)

    class _Orchestrator:
        gradle_user_home = tmp_path / "gradle"

    runner = FabricProductExecutionRunner(orchestrator=_Orchestrator())  # type: ignore[arg-type]
    runner._prepare_material_data(contract, type("Snapshot", (), {"project_root": project_root})())

    for path in _data_spec(contract)["data_files"]:
        assert (project_root / path).is_file(), path
    assert json.loads(tag.read_text(encoding="utf-8"))["values"] == ["examplemod:ruby_ore", "examplemod:sapphire_ore", "examplemod:sapphire_block"]
