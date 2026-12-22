"""Items must render (items/<id>.json) and appear in a creative tab, found in a manual in-game test."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_c_resolver import resolve_contract, three_family_payload
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task


def _item_specs(contract) -> dict[str, dict]:  # noqa: ANN001
    return {
        item.spec["item_id"]: item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_b_resources_v1" and item.spec.get("source_path")
    }


def _asset_specs(contract) -> dict[str, dict]:  # noqa: ANN001
    return {
        item.spec["item_id"]: item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_b_resources_v1" and "item_model" in (item.spec.get("resource_paths") or {})
    }


def _write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _codes(root: Path, contract) -> set[str]:  # noqa: ANN001
    result = PreBuildWorkspaceValidator().validate(root, contract.to_dict())
    return {violation.code for violation in result.violations}


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_every_item_gets_an_item_definition_and_a_vanilla_like_tab(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path, three_family_payload(), platform=platform)

    tabs = {item_id: spec.get("creative_tab") for item_id, spec in _item_specs(contract).items()}
    assert tabs == {"ruby": "ingredients", "ruby_pickaxe": "tools", "ruby_sword": "combat", "ruby_helmet": "combat"}
    for item_id, spec in _asset_specs(contract).items():
        assert spec["resource_paths"]["item_definition"] == f"src/main/resources/assets/examplemod/items/{item_id}.json"
    mutations = {item.path for item in contract.mutation_expectations}
    assert "src/main/resources/assets/examplemod/items/ruby_pickaxe.json" in mutations


def test_requested_tab_overrides_the_default(tmp_path: Path) -> None:
    payload = three_family_payload()
    payload["items"][0]["creative_tab"] = "combat"

    assert _item_specs(resolve_contract(tmp_path, payload))["ruby"]["creative_tab"] == "combat"


def test_projects_without_fabric_api_get_no_tab(tmp_path: Path) -> None:
    project, _task, snapshot = _records(tmp_path)
    detected = {key: value for key, value in snapshot.detected_versions.items() if "fabric_api" not in key}
    snapshot = replace(snapshot, detected_versions=detected)

    contract = ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, three_family_payload()), snapshot)

    assert not any(spec.get("creative_tab") for spec in _item_specs(contract).values())


def _visible_ruby_project(root: Path, contract, tab_line: str) -> None:  # noqa: ANN001
    spec = _item_specs(contract)["ruby"]
    assets = _asset_specs(contract)["ruby"]["resource_paths"]
    _write(root, "build.gradle", 'dependencies { modImplementation "net.fabricmc.fabric-api:fabric-api:${fabric_api_version}" }')
    _write(root, spec["source_path"], (
        'public static final Item RUBY = Registry.register(Registries.ITEM, Identifier.of("examplemod", "ruby"), new Item(new Item.Settings()));\n'
        f"{tab_line}\n"
    ))
    _write(root, assets["item_model"], {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/iron_ingot"}})
    _write(root, assets["item_definition"], {"model": {"type": "minecraft:model", "model": "examplemod:item/ruby"}})
    _write(root, assets["lang"], {"item.examplemod.ruby": "Ruby"})


def _ruby_codes(codes: set[str]) -> set[str]:
    return {code for code in codes if "CREATIVE_TAB" in code or "ITEM_DEFINITION" in code or code.endswith("RESOURCE_MISSING")}


@pytest.mark.parametrize("tab_line", [
    "ItemGroupEvents.modifyEntriesEvent(ItemGroups.INGREDIENTS).register(entries -> entries.add(RUBY));",
    "CreativeModeTabEvents.modifyOutputEvent(CreativeModeTabs.INGREDIENTS).register(output -> {\n    output.accept(RubyItem.RUBY);\n});",
])
def test_ruby_in_its_tab_with_a_definition_passes(tmp_path: Path, tab_line: str) -> None:
    contract = resolve_contract(tmp_path / "resolve", {"items": [three_family_payload()["items"][0]]})
    root = tmp_path / "project"
    _visible_ruby_project(root, contract, tab_line)

    assert not _ruby_codes(_codes(root, contract))


def test_missing_definition_and_tab_are_reported(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", {"items": [three_family_payload()["items"][0]]})
    root = tmp_path / "project"
    _visible_ruby_project(root, contract, "ItemGroupEvents.modifyEntriesEvent(ItemGroups.COMBAT).register(entries -> entries.add(RUBY));")
    (root / _asset_specs(contract)["ruby"]["resource_paths"]["item_definition"]).unlink()

    assert _ruby_codes(_codes(root, contract)) == {"VERTICAL_B_CREATIVE_TAB_MISSING", "VERTICAL_B_RESOURCE_MISSING"}


def test_definition_pointing_elsewhere_is_reported(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", {"items": [three_family_payload()["items"][0]]})
    root = tmp_path / "project"
    _visible_ruby_project(root, contract, "ItemGroupEvents.modifyEntriesEvent(ItemGroups.INGREDIENTS).register(entries -> entries.add(RUBY));")
    _write(root, _asset_specs(contract)["ruby"]["resource_paths"]["item_definition"], {"model": {"type": "minecraft:model", "model": "minecraft:item/diamond"}})

    assert _ruby_codes(_codes(root, contract)) == {"VERTICAL_B_ITEM_DEFINITION_INVALID"}


def test_block_item_gets_an_item_definition(tmp_path: Path) -> None:
    project, task, snapshot = _records(tmp_path)
    contract = ProductFabricTaskContractResolver().resolve(project, task, snapshot)

    mutations = {item.path for item in contract.mutation_expectations}
    assert any(path.endswith(".json") and "/items/" in path for path in mutations)


def test_model_context_lists_the_contract_files_and_tabs(tmp_path: Path) -> None:
    from pd_agent.context import ContextRequest
    from pd_agent.context.sources import RunContextSource
    from pd_agent.core import RunState, RunStatus
    from tests.unit.test_m3_vertical_d_resolver import ruby_zombie_payload

    payload = three_family_payload()
    payload["entities"] = ruby_zombie_payload()["entities"]
    contract = resolve_contract(tmp_path, payload)
    run_state = RunState(project_root=tmp_path, task="rubimod", state=RunStatus.PLANNING, task_contract=contract)

    items = RunContextSource().get(ContextRequest(run_state=run_state))
    targets = next(item for item in items if item.label == "contract-targets").content

    for path in (
        "src/main/java/examplemod/RubyPickaxeItem.java",
        "src/main/java/examplemod/RubyZombieEntity.java",
        "src/main/java/examplemod/ExamplemodClient.java",
        "src/main/resources/assets/examplemod/items/ruby_sword.json",
    ):
        assert path in targets
    assert "ruby_pickaxe -> tools" in targets and "ruby_zombie_spawn_egg -> spawn_eggs" in targets


def _tinted_helmet_payload() -> dict:
    payload = three_family_payload()
    helmet = next(item for item in payload["items"] if item["item_id"] == "ruby_helmet")
    helmet["assets"] = {"texture_strategy": "DERIVE", "texture_reference": "minecraft:item/diamond_helmet", "tint": "#C0203A"}
    helmet["equipment"]["material"] = "diamond"
    return payload


def _armor_spec(contract) -> dict:  # noqa: ANN001
    return next(
        item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_c_equipment_v1" and item.spec.get("family") == "armor"
    )


def test_tinted_armor_gets_its_own_worn_look(tmp_path: Path) -> None:
    from pd_agent.fabric.textures import derived_texture_specs

    contract = resolve_contract(tmp_path, _tinted_helmet_payload())
    spec = _armor_spec(contract)

    assert spec["equipment_asset"] == {
        "asset_id": "examplemod:ruby",
        "asset_path": "src/main/resources/assets/examplemod/equipment/ruby.json",
    }
    assert spec["equipment_texture"]["texture_source"] == "minecraft:entity/equipment/humanoid/diamond"
    worn = {item["texture_path"] for item in derived_texture_specs(contract)}
    assert "src/main/resources/assets/examplemod/textures/entity/equipment/humanoid/ruby.png" in worn
    assert "src/main/resources/assets/examplemod/textures/entity/equipment/humanoid_leggings/ruby.png" in worn


def test_untinted_armor_keeps_the_vanilla_look(tmp_path: Path) -> None:
    assert not _armor_spec(resolve_contract(tmp_path, three_family_payload())).get("equipment_asset")


def _armor_look_codes(root: Path, contract) -> set[str]:  # noqa: ANN001
    return {code for code in _codes(root, contract) if code.startswith("VERTICAL_C_EQUIPMENT_ASSET")}


def test_custom_armor_material_and_asset_pass_and_defects_are_reported(tmp_path: Path) -> None:
    from pd_agent.fabric.equipment import EQUIPMENT_API_PROFILES

    contract = resolve_contract(tmp_path / "resolve", _tinted_helmet_payload())
    spec = _armor_spec(contract)
    root = tmp_path / "project"
    material = EQUIPMENT_API_PROFILES["yarn_1_21_11"].custom_armor_material("diamond", "examplemod:ruby")
    _write(root, spec["source_path"], (
        f"{material}\n"
        'Item RUBY_HELMET = Registry.register(Registries.ITEM, Identifier.of("examplemod", "ruby_helmet"), '
        "new Item(new Item.Settings().armor(RUBY_MATERIAL, EquipmentType.HELMET)));\n"
    ))
    layers = {"layers": {"humanoid": [{"texture": "examplemod:ruby"}], "humanoid_leggings": [{"texture": "examplemod:ruby"}]}}
    _write(root, spec["equipment_asset"]["asset_path"], layers)

    assert _armor_look_codes(root, contract) == set()

    _write(root, spec["equipment_asset"]["asset_path"], {"layers": {"humanoid": [{"texture": "minecraft:diamond"}]}})
    _write(root, spec["source_path"], (
        'Item RUBY_HELMET = Registry.register(Registries.ITEM, Identifier.of("examplemod", "ruby_helmet"), '
        "new Item(new Item.Settings().armor(ArmorMaterials.DIAMOND, EquipmentType.HELMET)));\n"
    ))
    assert _armor_look_codes(root, contract) == {"VERTICAL_C_EQUIPMENT_ASSET_MISSING", "VERTICAL_C_EQUIPMENT_ASSET_INVALID"}
