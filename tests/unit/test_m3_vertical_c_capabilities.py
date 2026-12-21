from __future__ import annotations

import pytest

from pd_agent.fabric.capabilities import CapabilityCandidate, CapabilityModelError, DeclarativeCapabilityReference
from pd_agent.fabric.equipment import (
    ARMOR_MATERIALS,
    ARMOR_SLOTS,
    EQUIPMENT_API_PROFILES,
    TOOL_MATERIALS,
    TOOL_SUBTYPES,
    equipment_api_profile_for_platform,
    validate_equipment_parameters,
)
from pd_agent.fabric.planning import CapabilityPlanner
from pd_agent.fabric.registry import foundation_capability_registry


def _item(key: str, item_id: str) -> CapabilityCandidate:
    return CapabilityCandidate(
        definition_id="fabric.item",
        declaration_key=key,
        parameters={"namespace": "rubymod", "item_id": item_id, "source_path": f"src/main/java/rubymod/{item_id}.java"},
    )


def _equipment(family: str, key: str, item_key: str, item_id: str, **semantic: object) -> CapabilityCandidate:
    return CapabilityCandidate(
        definition_id=f"fabric.{family}",
        declaration_key=key,
        parameters={
            "namespace": "rubymod",
            "item_id": item_id,
            "api_profile": "yarn_1_21_11",
            "source_path": f"src/main/java/rubymod/{item_id}.java",
            **semantic,
        },
        references=(DeclarativeCapabilityReference(capability_id="fabric.item", declaration_key=item_key, role="item"),),
    )


def _three_family_candidates() -> list[CapabilityCandidate]:
    return [
        _item("pickaxe", "ruby_pickaxe"),
        _item("sword", "ruby_sword"),
        _item("helmet", "ruby_helmet"),
        _equipment("tool", "pickaxe-tool", "pickaxe", "ruby_pickaxe", subtype="pickaxe", material="iron", attack_damage=1.0, attack_speed=-2.8),
        _equipment("weapon", "sword-weapon", "sword", "ruby_sword", subtype="sword", material="iron", attack_damage=3.0, attack_speed=-2.4),
        _equipment("armor", "helmet-armor", "helmet", "ruby_helmet", slot="helmet", material="iron"),
    ]


@pytest.mark.parametrize("subtype", TOOL_SUBTYPES)
@pytest.mark.parametrize("material", TOOL_MATERIALS)
def test_every_tool_subtype_and_material_is_accepted(subtype: str, material: str) -> None:
    validate_equipment_parameters("tool", {"subtype": subtype, "material": material, "attack_damage": 1, "attack_speed": -2.8})


@pytest.mark.parametrize("slot", ARMOR_SLOTS)
@pytest.mark.parametrize("material", ARMOR_MATERIALS)
def test_every_armor_slot_and_material_is_accepted(slot: str, material: str) -> None:
    validate_equipment_parameters("armor", {"slot": slot, "material": material})


@pytest.mark.parametrize(
    ("family", "parameters"),
    [
        ("tool", {"subtype": "sword", "material": "iron", "attack_damage": 1, "attack_speed": -2.8}),
        ("tool", {"subtype": "pickaxe", "material": "leather", "attack_damage": 1, "attack_speed": -2.8}),
        ("tool", {"subtype": "pickaxe", "material": "ruby", "attack_damage": 1, "attack_speed": -2.8}),
        ("tool", {"subtype": "pickaxe", "material": "iron", "attack_speed": -2.8}),
        ("tool", {"subtype": "pickaxe", "material": "iron", "attack_damage": True, "attack_speed": -2.8}),
        ("weapon", {"subtype": "sword", "material": "iron", "attack_damage": 65, "attack_speed": -2.4}),
        ("weapon", {"subtype": "sword", "material": "iron", "attack_damage": 3, "attack_speed": -5}),
        ("weapon", {"subtype": "spear", "material": "iron", "attack_damage": 3, "attack_speed": -2.4}),
        ("armor", {"slot": "body", "material": "iron"}),
        ("armor", {"slot": "helmet", "material": "wood"}),
        ("armor", {"slot": "helmet", "material": "turtle_scute"}),
        ("shield", {"slot": "helmet", "material": "iron"}),
    ],
)
def test_invalid_equipment_semantics_fail_closed(family: str, parameters: dict[str, object]) -> None:
    with pytest.raises(CapabilityModelError):
        validate_equipment_parameters(family, parameters)


def test_platform_profiles_map_the_chain_material_and_armor_call() -> None:
    yarn = equipment_api_profile_for_platform("fabric-minecraft-1.21.11")
    mojang = equipment_api_profile_for_platform("fabric-minecraft-26.2")
    assert yarn.armor_material_constant("chain") == "ArmorMaterials.CHAIN"
    assert mojang.armor_material_constant("chain") == "ArmorMaterials.CHAINMAIL"
    assert yarn.family_call("armor", "helmet") == ".armor("
    assert mojang.family_call("armor", "helmet") == ".humanoidArmor("
    assert yarn.family_call("tool", "pickaxe") == mojang.family_call("tool", "pickaxe") == ".pickaxe("
    assert yarn.armor_slot_constant("boots") == "EquipmentType.BOOTS"
    assert mojang.armor_slot_constant("boots") == "ArmorType.BOOTS"
    assert set(EQUIPMENT_API_PROFILES) == {"yarn_1_21_11", "mojang_26_2"}
    with pytest.raises(CapabilityModelError):
        equipment_api_profile_for_platform("fabric-minecraft-26.1.2")


def test_registry_exposes_three_equipment_families_over_fabric_item() -> None:
    registry = foundation_capability_registry()
    for family in ("tool", "weapon", "armor"):
        definition = registry.get(f"fabric.{family}")
        assert definition.prerequisites == ({"capability": "fabric.item", "reference": "item_instance_id", "required_parameter": "item_instance_id"},)
        (validation,) = definition.validations
        assert validation["spec"]["profile"] == "vertical_c_equipment_v1"
        assert validation["spec"]["family"] == family


def test_three_family_composition_reuses_item_identity() -> None:
    plan = CapabilityPlanner(foundation_capability_registry()).plan(_three_family_candidates())
    assert plan.success, plan.failure
    items = {item.identity: item for item in plan.instances if item.definition_id == "fabric.item"}
    equipment = [item for item in plan.instances if item.definition_id in {"fabric.tool", "fabric.weapon", "fabric.armor"}]
    assert len(items) == 3 and len(equipment) == 3
    item_refs = [ref for ref in plan.resolved_references if ref.role == "item"]
    assert {ref.instance_identity for ref in item_refs} == set(items)
    order = [item.identity for item in plan.instances]
    for edge in plan.dependency_edges:
        assert order.index(edge.prerequisite_instance_id) < order.index(edge.dependent_instance_id)


def test_three_family_plan_is_stable_under_permutation() -> None:
    planner = CapabilityPlanner(foundation_capability_registry())
    candidates = _three_family_candidates()
    first = planner.plan(candidates)
    second = planner.plan(list(reversed(candidates)))
    assert first.plan_fingerprint == second.plan_fingerprint


def test_missing_referenced_item_fails_planning() -> None:
    candidates = [_equipment("tool", "pickaxe-tool", "missing", "ruby_pickaxe", subtype="pickaxe", material="iron", attack_damage=1.0, attack_speed=-2.8)]
    plan = CapabilityPlanner(foundation_capability_registry()).plan(candidates)
    assert not plan.success
    assert plan.failure.code == "MISSING_DECLARATION_KEY"


def test_reference_to_non_item_capability_is_rejected() -> None:
    candidates = [
        _item("pickaxe", "ruby_pickaxe"),
        _equipment("weapon", "sword-weapon", "pickaxe", "ruby_pickaxe", subtype="sword", material="iron", attack_damage=3.0, attack_speed=-2.4),
        CapabilityCandidate(
            definition_id="fabric.armor",
            declaration_key="bad-armor",
            parameters={"namespace": "rubymod", "item_id": "x", "api_profile": "yarn_1_21_11", "source_path": "x.java", "slot": "helmet", "material": "iron"},
            references=(DeclarativeCapabilityReference(capability_id="fabric.item", declaration_key="sword-weapon", role="item"),),
        ),
    ]
    plan = CapabilityPlanner(foundation_capability_registry()).plan(candidates)
    assert not plan.success
    assert plan.failure.code == "INCOMPATIBLE_CAPABILITY_REFERENCE"


def test_invalid_material_fails_planning_with_invalid_parameters() -> None:
    candidates = [
        _item("helmet", "ruby_helmet"),
        _equipment("armor", "helmet-armor", "helmet", "ruby_helmet", slot="helmet", material="ruby"),
    ]
    plan = CapabilityPlanner(foundation_capability_registry()).plan(candidates)
    assert not plan.success
    assert plan.failure.code == "INVALID_PARAMETERS"
