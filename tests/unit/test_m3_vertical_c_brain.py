from __future__ import annotations

import json

from pd_agent.brain import (
    FabricBrainOrchestrator,
    FabricVerticalAKnowledgeSource,
    KnowledgeService,
    PreCodeKnowledgeNeedDeriver,
)
from pd_agent.core import FabricTaskContract
from tests.unit.test_m3_vertical_a_brain import LEGACY, MODERN
from tests.unit.test_m3_vertical_c_resolver import three_family_payload

SIGNALS = ("fabric.item", "fabric.item_assets", "fabric.recipe", "fabric.armor", "fabric.tool", "fabric.weapon")
EXPECTED_DOMAINS = {
    "vertical_c_composition", "item_registration", "tool_semantics", "weapon_semantics",
    "armor_semantics", "equipment_materials", "equipment_assets_recipes", "equipment_platform_api",
}


def _needs(environment, text: str | None = None, signals=SIGNALS):
    return PreCodeKnowledgeNeedDeriver().derive(
        text or json.dumps(three_family_payload()), environment, capability_signals=signals
    ).needs


def test_three_family_knowledge_fits_exactly_eight_needs() -> None:
    needs = _needs(LEGACY)
    assert PreCodeKnowledgeNeedDeriver().max_needs == 8
    assert len(needs) == 8
    assert {need.query for need in needs} == EXPECTED_DOMAINS
    assert all(need.id.startswith("pre-code:vertical-c:") for need in needs)


def test_equipment_request_is_detected_from_json_without_capability_signals() -> None:
    assert {need.query for need in _needs(MODERN, signals=())} == EXPECTED_DOMAINS


def test_plain_vertical_b_request_still_uses_vertical_b_domains() -> None:
    payload = three_family_payload()
    for item in payload["items"]:
        item.pop("equipment", None)
    needs = _needs(LEGACY, json.dumps(payload), ("fabric.item", "fabric.item_assets", "fabric.recipe"))
    assert all(need.id.startswith("pre-code:vertical-b:") for need in needs)


def test_curated_source_serves_exact_api_names_per_platform() -> None:
    source = FabricVerticalAKnowledgeSource()
    served = {}
    for environment in (LEGACY, MODERN):
        results = [source.resolve(need, offline=True) for need in _needs(environment)]
        assert all(result.status.value == "SUCCESS" for result in results), [r.error for r in results]
        served[environment.minecraft_version] = {
            result.items[0].content["domain"]: result.items[0] for result in results
        }
    legacy_api = served["1.21.11"]["armor_semantics"].content["api"]
    modern_api = served["26.2"]["armor_semantics"].content["api"]
    assert legacy_api["armor_call"] == "new Item.Settings().armor(ArmorMaterials.IRON, EquipmentType.HELMET)"
    assert modern_api["armor_call"] == "new Item.Properties().humanoidArmor(ArmorMaterials.IRON, ArmorType.HELMET)"
    assert legacy_api["chain_armor_material"] == "ArmorMaterials.CHAIN"
    assert modern_api["chain_armor_material"] == "ArmorMaterials.CHAINMAIL"
    assert "net.minecraft.item.equipment.ArmorMaterials" in legacy_api["imports"]
    assert "net.minecraft.item.equipment.EquipmentType" in legacy_api["imports"]
    assert "net.minecraft.world.item.equipment.ArmorType" in modern_api["imports"]
    assert not any(name.startswith("net.minecraft.world.") for name in legacy_api["imports"])
    assert "Item.Settings" not in json.dumps(served["26.2"]["tool_semantics"].content)
    assert served["26.2"]["tool_semantics"].metadata["capability"] == "vertical_c"


def test_brain_on_injects_vertical_c_context() -> None:
    contract = FabricTaskContract(
        task_id="vertical-c",
        revision="1",
        goal=json.dumps(three_family_payload()),
        requirements=(),
        required_capabilities=SIGNALS,
    )
    result = FabricBrainOrchestrator(
        knowledge_service=KnowledgeService((FabricVerticalAKnowledgeSource(),))
    ).prepare(contract=contract, environment=MODERN, brain_enabled=True)
    assert len(result.needs) == 8
    assert result.injected_context_item_ids


def test_item_registration_serves_verified_pattern_per_platform() -> None:
    source = FabricVerticalAKnowledgeSource()
    served = {}
    for environment in (LEGACY, MODERN):
        need = next(item for item in _needs(environment) if item.query == "item_registration")
        served[environment.minecraft_version] = source.resolve(need, offline=True).items[0].content["api"]
    assert "registryKey(KEY)" in served["1.21.11"]["register"]
    assert "net.minecraft.registry.RegistryKeys" in served["1.21.11"]["imports"]
    assert "BuiltInRegistries.ITEM" in served["26.2"]["register"]
    assert "setId(KEY)" in served["26.2"]["register"]
    assert "Identifier.fromNamespaceAndPath" in served["26.2"]["registry_key"]
    assert not any("ResourceLocation" in name for name in served["26.2"]["imports"])
    assert any("Item id not set" in rule for rule in served["26.2"]["rules"])
