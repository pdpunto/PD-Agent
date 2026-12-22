from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pd_agent.fabric.textures import derived_texture_specs
from pd_agent.product.fabric import ProductFabricTaskContractError
from tests.unit.test_m3_vertical_c_resolver import _runtime, resolve_contract
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task
from pd_agent.product import ProductFabricTaskContractResolver


def ruby_zombie_payload(**entity_overrides: object) -> dict[str, object]:
    entity: dict[str, object] = {
        "declaration_key": "ruby-zombie", "entity_id": "ruby_zombie", "base": "zombie",
        "attributes": {"max_health": 30.0, "attack_damage": 4.0},
        "drops": [
            {"kind": "capability", "declaration_key": "ruby", "min": 0, "max": 2},
            {"item_id": "minecraft:rotten_flesh", "min": 0, "max": 1},
        ],
        "spawn_egg": True,
        "natural_spawn": {"biomes": "overworld", "weight": 20, "min_group": 1, "max_group": 3},
        "tint": "#c0182a",
    }
    entity.update(entity_overrides)
    return {
        "items": [{"declaration_key": "ruby", "item_id": "ruby", "assets": {"texture_strategy": "REUSE"}}],
        "entities": [entity],
    }


def _entity_spec(contract):
    return next(item.spec for item in contract.validation_requirements if item.spec.get("profile") == "vertical_d_entity_v1")


@pytest.mark.parametrize(("platform", "api_profile", "zombie_texture"), [
    ("1.21.11", "yarn_1_21_11", "minecraft:entity/zombie/zombie"),
    ("26.2", "mojang_26_2", "minecraft:entity/zombie/zombie"),
])
def test_entity_request_resolves_paths_drops_egg_and_tint(tmp_path: Path, platform: str, api_profile: str, zombie_texture: str) -> None:
    contract = resolve_contract(tmp_path, ruby_zombie_payload(), platform=platform)

    spec = _entity_spec(contract)
    assert spec["api_profile"] == api_profile
    assert spec["base"] == "zombie"
    assert spec["source_path"] == "src/main/java/examplemod/RubyZombieEntity.java"
    assert spec["client_source_path"] == "src/main/java/examplemod/ExamplemodClient.java"
    assert spec["loot_table_path"] == "src/main/resources/data/examplemod/loot_table/entities/ruby_zombie.json"
    assert spec["drops"] == [
        {"item_id": "examplemod:ruby", "min": 0, "max": 2},
        {"item_id": "minecraft:rotten_flesh", "min": 0, "max": 1},
    ]
    assert spec["natural_spawn"] == {"dimension": "overworld", "weight": 20, "min_group": 1, "max_group": 3}
    assert spec["texture_source"] == zombie_texture
    assert spec["tint"] == "#C0182A"
    assert spec["texture_path"] == "src/main/resources/assets/examplemod/textures/entity/ruby_zombie.png"
    assert spec["spawn_egg_item_id"] == "ruby_zombie_spawn_egg"
    egg = spec["spawn_egg_texture"]
    assert egg["texture_source"] == "minecraft:item/zombie_spawn_egg"
    assert egg["texture_path"] == "src/main/resources/assets/examplemod/textures/item/ruby_zombie_spawn_egg.png"
    assert "fabric.entity" in contract.required_capabilities

    texture_paths = [item["texture_path"] for item in derived_texture_specs(contract)]
    assert texture_paths == [
        "src/main/resources/assets/examplemod/textures/entity/ruby_zombie.png",
        "src/main/resources/assets/examplemod/textures/item/ruby_zombie_spawn_egg.png",
    ]

    mutated = {item.path for item in contract.mutation_expectations}
    assert {
        "src/main/java/examplemod/RubyZombieEntity.java",
        "src/main/java/examplemod/ExamplemodClient.java",
        "src/main/resources/fabric.mod.json",
        "src/main/resources/data/examplemod/loot_table/entities/ruby_zombie.json",
        "src/main/resources/assets/examplemod/models/item/ruby_zombie_spawn_egg.json",
        "src/main/resources/assets/examplemod/items/ruby_zombie_spawn_egg.json",
    } <= mutated

    observation = next(item for item in _runtime(contract).spec["observations"] if item["observation_type"] == "ENTITY_SEMANTICS")
    assert observation["observation_id"] == "vertical-d-entity-semantics-ruby_zombie"
    assert observation["selector"] == {"kind": "entity", "entity_id": "examplemod:ruby_zombie"}
    assert observation["parameters"]["spawn_group"] == "MONSTER"
    assert observation["parameters"]["spawn_egg_item_id"] == "examplemod:ruby_zombie_spawn_egg"
    assert observation["requirement_ids"]


def test_passive_entity_without_extras_keeps_vanilla_look(tmp_path: Path) -> None:
    payload = {"entities": [{"declaration_key": "calm-cow", "entity_id": "calm_cow", "base": "cow",
                             "attributes": {"max_health": 20.0}}]}

    contract = resolve_contract(tmp_path, payload, platform="26.2")

    spec = _entity_spec(contract)
    assert spec["base"] == "cow"
    assert spec.get("drops") in (None, {}, [])
    assert spec.get("tint") in (None, {})
    assert not derived_texture_specs(contract)
    observation = next(item for item in _runtime(contract).spec["observations"] if item["observation_type"] == "ENTITY_SEMANTICS")
    assert observation["parameters"]["spawn_group"] == "CREATURE"


def test_untinted_spawn_egg_reuses_vanilla_egg_texture(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, ruby_zombie_payload(tint=None))

    egg = _entity_spec(contract)["spawn_egg_texture"]
    assert egg == {
        "texture_strategy": "REUSE",
        "texture_reference": "minecraft:item/zombie_spawn_egg",
        "item_model_path": "src/main/resources/assets/examplemod/models/item/ruby_zombie_spawn_egg.json",
        "item_definition_path": "src/main/resources/assets/examplemod/items/ruby_zombie_spawn_egg.json",
    }
    assert not derived_texture_specs(contract)


@pytest.mark.parametrize(("overrides", "code"), [
    ({"drops": [{"kind": "capability", "declaration_key": "missing"}]}, "MISSING_DROP_REFERENCE"),
    ({"base": "dragon"}, "INVALID_ENTITY"),
    ({"tint": "red"}, "INVALID_ITEM_ASSETS"),
])
def test_invalid_entity_requests_fail_closed(tmp_path: Path, overrides: dict[str, object], code: str) -> None:
    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, ruby_zombie_payload(**overrides))
    assert error.value.code == code


def test_out_of_vocabulary_attribute_fails_planning(tmp_path: Path) -> None:
    payload = ruby_zombie_payload()
    payload["entities"][0]["attributes"] = {"max_health": 5000.0}

    with pytest.raises(ProductFabricTaskContractError):
        resolve_contract(tmp_path, payload)


def test_duplicate_entity_ids_are_rejected(tmp_path: Path) -> None:
    payload = ruby_zombie_payload()
    payload["entities"].append({**payload["entities"][0], "declaration_key": "other"})

    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, payload)
    assert error.value.code == "DUPLICATE_ENTITY_ID"


def test_entities_need_fabric_api(tmp_path: Path) -> None:
    tmp_path.mkdir(parents=True, exist_ok=True)
    project, _task, snapshot = _records(tmp_path)
    detected = {key: value for key, value in snapshot.detected_versions.items() if "fabric_api" not in key}
    snapshot = replace(snapshot, detected_versions=detected)

    with pytest.raises(ProductFabricTaskContractError) as error:
        ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, ruby_zombie_payload()), snapshot)
    assert error.value.code == "VERTICAL_D_FABRIC_API_MISSING"
