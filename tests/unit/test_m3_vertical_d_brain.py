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
from tests.unit.test_m3_vertical_d_resolver import ruby_zombie_payload

SIGNALS = ("fabric.item", "fabric.item_assets", "fabric.entity")
EXPECTED_DOMAINS = {
    "vertical_d_composition", "entity_registration", "entity_attributes", "entity_rendering",
    "entity_drops", "spawn_egg", "natural_spawn", "entity_platform_api",
}


def _needs(environment, signals=SIGNALS, payload=None):
    return PreCodeKnowledgeNeedDeriver().derive(
        json.dumps(payload or ruby_zombie_payload()), environment, capability_signals=signals
    ).needs


def _served(environment, payload=None) -> dict:
    source = FabricVerticalAKnowledgeSource()
    results = [source.resolve(need, offline=True) for need in _needs(environment, payload=payload)]
    assert all(result.status.value == "SUCCESS" for result in results), [result.error for result in results]
    return {result.items[0].content["domain"]: result.items[0] for result in results}


def test_entity_knowledge_fits_exactly_eight_needs() -> None:
    needs = _needs(LEGACY)
    assert len(needs) == 8
    assert {need.query for need in needs} == EXPECTED_DOMAINS
    assert all(need.id.startswith("pre-code:vertical-d:") for need in needs)


def test_entity_request_is_detected_from_json_without_capability_signals() -> None:
    assert {need.query for need in _needs(MODERN, signals=())} == EXPECTED_DOMAINS


def _mixed_payload() -> dict:
    from tests.unit.test_m3_vertical_c_resolver import three_family_payload

    payload = three_family_payload()
    payload["entities"] = ruby_zombie_payload()["entities"]
    return payload


def test_mixed_entity_and_equipment_request_also_gets_the_equipment_api() -> None:
    # A real combined E2E failed to build: Codex never saw the equipment API.
    needs = PreCodeKnowledgeNeedDeriver().derive(json.dumps(_mixed_payload()), LEGACY).needs
    assert len(needs) == 8
    assert {need.query for need in needs} == (EXPECTED_DOMAINS - {"entity_platform_api"}) | {"equipment_platform_api"}

    served = _served(LEGACY, _mixed_payload())
    assert ".pickaxe(" in served["equipment_platform_api"].content["api"]["tool_call"]
    assert "net.minecraft.entity.mob.ZombieEntity" in served["entity_registration"].content["api"]["imports"]


def test_mixed_request_fits_the_knowledge_context_budget() -> None:
    from pd_agent.brain.models import KnowledgeRetrievalResult, KnowledgeRetrievalStatus
    from pd_agent.context.knowledge import KnowledgeContextSource, _context_bytes

    budget = KnowledgeContextSource().max_context_bytes
    for environment in (LEGACY, MODERN):
        source = FabricVerticalAKnowledgeSource()
        total = 0
        for need in _needs(environment, payload=_mixed_payload()):
            item = source.resolve(need, offline=True).items[0]
            total += _context_bytes(KnowledgeRetrievalResult(KnowledgeRetrievalStatus.SUCCESS, need, (item,)), item)
        assert total <= budget, (environment.minecraft_version, total, budget)


def test_curated_source_serves_exact_entity_api_per_platform() -> None:
    payload = ruby_zombie_payload()
    payload["entities"] += [
        {"declaration_key": key, "entity_id": key, "base": key} for key in ("spider", "pig", "cow")
    ]
    legacy = {key: item.content.get("api", {}) for key, item in _served(LEGACY, payload).items()}
    modern = {key: item.content.get("api", {}) for key, item in _served(MODERN, payload).items()}

    assert "EntityType.Builder.create(<EntityClass>::new, SpawnGroup.MONSTER).dimensions(0.6F, 1.95F)" in legacy["entity_registration"]["entity_type_register"]["zombie"]
    assert "EntityType.Builder.of(<EntityClass>::new, MobCategory.CREATURE).sized(0.9F, 1.4F)" in modern["entity_registration"]["entity_type_register"]["cow"]
    assert "ZombieEntity.createZombieAttributes()" in legacy["entity_attributes"]["attributes_register"]["zombie"]
    assert "Zombie.createAttributes()" in modern["entity_attributes"]["attributes_register"]["zombie"]
    assert legacy["entity_attributes"]["attribute_constants"]["max_health"] == "EntityAttributes.MAX_HEALTH"
    assert ".spawnEgg(TYPE).registryKey(EGG_KEY)" in legacy["spawn_egg"]["spawn_egg_register"]
    assert ".spawnEgg(TYPE).setId(EGG_KEY)" in modern["spawn_egg"]["spawn_egg_register"]
    assert "getTexture(ZombieEntityRenderState state)" in legacy["entity_rendering"]["client_renderer_tinted"]["zombie"]
    assert "getTextureLocation(PigRenderState state)" in modern["entity_rendering"]["client_renderer_tinted"]["pig"]
    assert "new SpiderRenderer<<EntityClass>>(context)" in modern["entity_rendering"]["client_renderer"]["spider"]
    assert modern["natural_spawn"]["dimension_selectors"]["nether"] == "BiomeSelectors.foundInTheNether()"
    assert "net.minecraft.entity.mob.ZombieEntity" in legacy["entity_platform_api"]["imports"]
    assert "net.minecraft.world.entity.monster.zombie.Zombie" in modern["entity_platform_api"]["imports"]
    assert not any(name.startswith("net.minecraft.world.entity") for name in legacy["entity_platform_api"]["imports"])
    assert "BuiltInRegistries.ITEM" in modern["entity_registration"]["item_registration"]["register"]


def test_all_entity_domains_fit_the_knowledge_context_budget() -> None:
    from pd_agent.brain.models import KnowledgeRetrievalResult, KnowledgeRetrievalStatus
    from pd_agent.context.knowledge import KnowledgeContextSource, _context_bytes

    budget = KnowledgeContextSource().max_context_bytes
    for environment in (LEGACY, MODERN):
        source = FabricVerticalAKnowledgeSource()
        total = 0
        for need in _needs(environment):
            item = source.resolve(need, offline=True).items[0]
            total += _context_bytes(KnowledgeRetrievalResult(KnowledgeRetrievalStatus.SUCCESS, need, (item,)), item)
        assert total <= budget, (environment.minecraft_version, total, budget)


def test_only_the_requested_bases_are_served() -> None:
    api = _served(MODERN)["entity_registration"].content["api"]
    assert "extends Zombie" in api["entity_class"]
    assert "Cow" not in json.dumps(api)


def test_entity_domains_are_tagged_vertical_d_and_drops_have_no_java_api() -> None:
    served = _served(MODERN)
    assert {item.metadata["capability"] for item in served.values()} == {"vertical_d"}
    drops = served["entity_drops"].content
    assert "api" not in drops
    assert "loot_table/entities/<entity_id>.json" in drops["summary"]
    assert "EntityTypes" in served["entity_platform_api"].content["summary"]


def test_brain_on_injects_vertical_d_context() -> None:
    contract = FabricTaskContract(
        task_id="vertical-d",
        revision="1",
        goal=json.dumps(ruby_zombie_payload()),
        requirements=(),
        required_capabilities=SIGNALS,
    )
    result = FabricBrainOrchestrator(
        knowledge_service=KnowledgeService((FabricVerticalAKnowledgeSource(),))
    ).prepare(contract=contract, environment=MODERN, brain_enabled=True)
    assert len(result.needs) == 8
    assert result.injected_context_item_ids
