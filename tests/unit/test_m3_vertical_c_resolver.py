from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pd_agent.minecraft import runtime_spec_from_requirement
from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.product.fabric import ProductFabricTaskContractError
from pd_agent.project.models import DetectedValue
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task


def three_family_payload() -> dict[str, object]:
    return {
        "items": [
            {"declaration_key": "ruby", "item_id": "ruby", "assets": {"texture_strategy": "REUSE"}},
            {
                "declaration_key": "ruby-pickaxe", "item_id": "ruby_pickaxe",
                "equipment": {"family": "tool", "subtype": "pickaxe", "material": "iron", "attack_damage": 1.0, "attack_speed": -2.8},
                "assets": {"texture_strategy": "REUSE", "texture_reference": "minecraft:item/iron_pickaxe"},
            },
            {
                "declaration_key": "ruby-sword", "item_id": "ruby_sword",
                "equipment": {"family": "weapon", "subtype": "sword", "material": "iron", "attack_damage": 3.0, "attack_speed": -2.4},
                "assets": {"texture_strategy": "REUSE", "texture_reference": "minecraft:item/iron_sword"},
            },
            {
                "declaration_key": "ruby-helmet", "item_id": "ruby_helmet",
                "equipment": {"family": "armor", "slot": "helmet", "material": "iron"},
                "assets": {"texture_strategy": "REUSE", "texture_reference": "minecraft:item/iron_helmet"},
            },
        ],
        "recipes": [
            {"declaration_key": "recipe-ruby", "recipe_id": "ruby", "output": "ruby",
             "ingredients": [{"kind": "vanilla", "item_id": "minecraft:redstone"}]},
            {"declaration_key": "recipe-pickaxe", "recipe_id": "ruby_pickaxe", "output": "ruby-pickaxe",
             "ingredients": [{"kind": "capability", "declaration_key": "ruby", "quantity": 3}, {"kind": "vanilla", "item_id": "minecraft:stick", "quantity": 2}]},
            {"declaration_key": "recipe-sword", "recipe_id": "ruby_sword", "output": "ruby-sword",
             "ingredients": [{"kind": "capability", "declaration_key": "ruby", "quantity": 2}, {"kind": "vanilla", "item_id": "minecraft:stick"}]},
            {"declaration_key": "recipe-helmet", "recipe_id": "ruby_helmet", "output": "ruby-helmet",
             "ingredients": [{"kind": "capability", "declaration_key": "ruby", "quantity": 5}]},
        ],
    }


def _snapshot_26_2(snapshot):
    detected = {key: value for key, value in snapshot.detected_versions.items() if key not in {"yarn", "yarn_version"}}
    return replace(snapshot, detected_versions={
        **detected,
        "minecraft_version": DetectedValue("26.2", "test"),
        "fabric_api_version": DetectedValue("0.158.0+26.2", "test"),
        "java_version": DetectedValue("25", "test"),
        "loom": DetectedValue("1.17-SNAPSHOT", "test"),
        "mapping_family": DetectedValue("UNOBFUSCATED", "test"),
    })


def resolve_contract(tmp_path: Path, payload: dict[str, object], *, platform: str = "1.21.11"):
    tmp_path.mkdir(parents=True, exist_ok=True)
    project, _task, snapshot = _records(tmp_path)
    if platform == "26.2":
        snapshot = _snapshot_26_2(snapshot)
    return ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, payload), snapshot)


def _runtime(contract):
    return next(item for item in contract.validation_requirements if item.kind == "minecraft")


@pytest.mark.parametrize(("platform", "api_profile"), [("1.21.11", "yarn_1_21_11"), ("26.2", "mojang_26_2")])
def test_three_family_request_resolves_to_one_coherent_contract(tmp_path: Path, platform: str, api_profile: str) -> None:
    contract = resolve_contract(tmp_path, three_family_payload(), platform=platform)

    equipment_specs = [
        item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_c_equipment_v1"
    ]
    assert sorted(spec["family"] for spec in equipment_specs) == ["armor", "tool", "weapon"]
    assert {spec["api_profile"] for spec in equipment_specs} == {api_profile}
    by_family = {spec["family"]: spec for spec in equipment_specs}
    assert by_family["tool"]["source_path"] == "src/main/java/examplemod/RubyPickaxeItem.java"
    assert by_family["armor"]["slot"] == "helmet"
    assert "attack_damage" not in by_family["armor"]

    runtime = _runtime(contract)
    observations = runtime.spec["observations"]
    types = [item["observation_type"] for item in observations]
    assert types.count("REGISTRY_ENTRY_PRESENT") == 4
    assert types.count("RECIPE_LOADED") == 4
    assert types.count("ITEM_EQUIPMENT_SEMANTICS") == 3
    semantics = {item["observation_id"]: item for item in observations if item["observation_type"] == "ITEM_EQUIPMENT_SEMANTICS"}
    tool = semantics["vertical-c-tool-semantics-ruby_pickaxe"]
    assert tool["selector"] == {"kind": "item", "item_id": "examplemod:ruby_pickaxe"}
    assert tool["parameters"] == {"family": "tool", "subtype": "pickaxe", "material": "iron", "attack_damage": 1.0, "attack_speed": -2.8}
    assert semantics["vertical-c-armor-semantics-ruby_helmet"]["parameters"] == {"family": "armor", "slot": "helmet", "material": "iron"}
    for item in semantics.values():
        assert item["requirement_ids"]
        assert set(item["requirement_ids"]).issubset(runtime.requirement_ids)

    spec = runtime_spec_from_requirement(runtime.to_dict())
    assert sum(1 for item in spec.observations if item.observation_type.value == "ITEM_EQUIPMENT_SEMANTICS") == 3


def test_equipment_requirements_are_distinct_from_item_requirements(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, three_family_payload())
    runtime = _runtime(contract)
    semantics = [item for item in runtime.spec["observations"] if item["observation_type"] == "ITEM_EQUIPMENT_SEMANTICS"]
    registry = [item for item in runtime.spec["observations"] if item["observation_type"] == "REGISTRY_ENTRY_PRESENT"]
    semantic_ids = {req for item in semantics for req in item["requirement_ids"]}
    registry_ids = {req for item in registry for req in item["requirement_ids"]}
    assert semantic_ids and not semantic_ids & registry_ids


def test_resolution_is_deterministic(tmp_path: Path) -> None:
    first = resolve_contract(tmp_path / "a", three_family_payload())
    second = resolve_contract(tmp_path / "b", three_family_payload())
    assert [item.spec for item in first.validation_requirements if item.kind != "minecraft"] == [
        item.spec for item in second.validation_requirements if item.kind != "minecraft"
    ]
    assert _runtime(first).spec["observations"] == _runtime(second).spec["observations"]


def test_plain_vertical_b_request_is_unchanged(tmp_path: Path) -> None:
    payload = three_family_payload()
    for item in payload["items"]:
        item.pop("equipment", None)
    contract = resolve_contract(tmp_path, payload)
    types = [item["observation_type"] for item in _runtime(contract).spec["observations"]]
    assert "ITEM_EQUIPMENT_SEMANTICS" not in types
    assert not any(item.spec.get("profile") == "vertical_c_equipment_v1" for item in contract.validation_requirements)


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda p: p["items"][1]["equipment"].update(material="ruby"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][1]["equipment"].update(subtype="sword"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][2]["equipment"].pop("attack_damage"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][3]["equipment"].update(slot="body"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][3]["equipment"].update(material="wood"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][3]["equipment"].update(color="red"), "INVALID_PARAMETERS"),
        (lambda p: p["items"][1].update(equipment={"family": "shield"}), "INVALID_EQUIPMENT"),
        (lambda p: p["items"][1].update(equipment="pickaxe"), "INVALID_EQUIPMENT"),
        (lambda p: p["items"][1]["equipment"].update(declaration_key="ruby"), "DUPLICATE_DECLARATION_KEY"),
    ],
)
def test_invalid_equipment_requests_fail_closed(tmp_path: Path, mutate, code: str) -> None:
    payload = three_family_payload()
    mutate(payload)
    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, payload)
    assert error.value.code == code
