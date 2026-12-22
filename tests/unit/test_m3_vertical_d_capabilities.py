from __future__ import annotations

import pytest

from pd_agent.fabric.capabilities import CapabilityCandidate, CapabilityModelError
from pd_agent.fabric.entities import (
    ENTITY_API_PROFILES,
    ENTITY_BASES,
    entity_api_profile_for_platform,
    validate_entity_parameters,
)
from pd_agent.fabric.planning import CapabilityPlanner
from pd_agent.fabric.registry import foundation_capability_registry


def _entity(**overrides: object) -> CapabilityCandidate:
    parameters = {
        "namespace": "rubymod",
        "entity_id": "ruby_zombie",
        "base": "zombie",
        "attributes": {"max_health": 30.0, "movement_speed": 0.25, "attack_damage": 4.0, "armor": 2.0},
        "drops": [{"item_id": "rubymod:ruby", "min": 0, "max": 2}],
        "spawn_egg_item_id": "ruby_zombie_spawn_egg",
        "natural_spawn": {"dimension": "overworld", "weight": 20, "min_group": 1, "max_group": 3},
        "api_profile": "yarn_1_21_11",
        "source_path": "src/main/java/rubymod/RubyZombieEntity.java",
        "client_source_path": "src/client/java/rubymod/RubymodClient.java",
        "mutation_paths": ["src/main/resources/assets/rubymod/lang/en_us.json"],
    }
    parameters.update(overrides)
    return CapabilityCandidate(definition_id="fabric.entity", declaration_key="ruby-zombie", parameters=parameters)


def test_complete_entity_plans_with_build_validation_and_three_requirements() -> None:
    plan = CapabilityPlanner(foundation_capability_registry()).plan([_entity()])
    assert plan.success, plan.failure
    (instance,) = plan.instances
    assert instance.definition_id == "fabric.entity"


@pytest.mark.parametrize("base", ENTITY_BASES)
def test_every_base_is_accepted_without_optional_parts(base: str) -> None:
    attributes = {"max_health": 10.0} if base in {"pig", "cow"} else {"attack_damage": 3.0}
    validate_entity_parameters({"base": base, "attributes": attributes})


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"base": "dragon"}, "entity base"),
        ({"base": "pig", "attributes": {"attack_damage": 2.0}}, "hostile"),
        ({"attributes": {"max_health": 0.0}}, "max_health"),
        ({"attributes": {"flying_speed": 0.5}}, "entity attribute"),
        ({"drops": [{"item_id": "ruby", "min": 0, "max": 1}]}, "namespaced"),
        ({"drops": [{"item_id": "rubymod:ruby", "min": 3, "max": 1}]}, "min must not exceed"),
        ({"natural_spawn": {"dimension": "moon", "weight": 5}}, "dimension"),
        ({"natural_spawn": {"dimension": "overworld", "weight": 0}}, "spawn weight"),
    ],
)
def test_out_of_vocabulary_entity_is_rejected(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(CapabilityModelError, match=message):
        validate_entity_parameters({**_entity().parameters, **overrides})
    plan = CapabilityPlanner(foundation_capability_registry()).plan([_entity(**overrides)])
    assert not plan.success


def test_profiles_cover_every_base_with_platform_names() -> None:
    legacy = entity_api_profile_for_platform("fabric-minecraft-1.21.11")
    modern = entity_api_profile_for_platform("fabric-minecraft-26.2")
    assert set(legacy.bases) == set(modern.bases) == set(ENTITY_BASES)
    assert legacy.bases["zombie"].renderer_class == "ZombieEntityRenderer"
    assert modern.bases["zombie"].renderer_class == "ZombieRenderer"
    assert legacy.spawn_group_constant("zombie") == "SpawnGroup.MONSTER"
    assert modern.spawn_group_constant("cow") == "MobCategory.CREATURE"
    assert modern.attribute_constant("max_health") == "Attributes.MAX_HEALTH"
    assert legacy.bases["pig"].vanilla_texture == "minecraft:entity/pig/temperate_pig"
    assert modern.bases["pig"].vanilla_texture == "minecraft:entity/pig/pig_temperate"
    for profile in ENTITY_API_PROFILES.values():
        assert not any(name.startswith("net.minecraft.world.") for name in profile.imports) or profile.api_profile == "mojang_26_2"
