"""Bounded Vertical D entity vocabulary and per-platform API names.

The single place that knows how a basic custom mob maps to each certified
platform: a subclass of one vanilla base, rendered with that base's vanilla
renderer (optionally returning a PD Agent tinted texture). Every name here was
read with javap from the certified platform jars (see the Vertical D RFC).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any, Mapping

from .capabilities import CapabilityModelError

ENTITY_BASES = ("zombie", "spider", "pig", "cow")
HOSTILE_BASES = frozenset({"zombie", "spider"})
ATTRIBUTE_RANGES: Mapping[str, tuple[float, float]] = {
    "max_health": (1.0, 1024.0),
    "movement_speed": (0.0, 1.0),
    "attack_damage": (0.0, 64.0),
    "armor": (0.0, 30.0),
}
NATURAL_SPAWN_DIMENSIONS = ("overworld", "nether", "end")
SPAWN_WEIGHT_RANGE = (1, 100)
SPAWN_GROUP_RANGE = (1, 8)
DROP_COUNT_RANGE = (0, 64)
_ID = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")


@dataclass(frozen=True, slots=True)
class EntityBaseApi:
    base_class: str
    base_import: str
    attributes_call: str
    renderer_class: str
    renderer_import: str
    render_state_class: str
    render_state_import: str
    vanilla_texture: str


@dataclass(frozen=True, slots=True)
class EntityApiProfile:
    api_profile: str
    platform_id: str
    builder_call: str
    size_call: str
    spawn_group_class: str
    attributes_class: str
    renderer_registry_call: str
    texture_method: str
    settings_class: str
    spawn_egg_call: str
    bases: Mapping[str, EntityBaseApi]
    imports: tuple[str, ...]

    def spawn_group_constant(self, base: str) -> str:
        return f"{self.spawn_group_class}.{'MONSTER' if base in HOSTILE_BASES else 'CREATURE'}"

    def attribute_constant(self, attribute: str) -> str:
        return f"{self.attributes_class}.{attribute.upper()}"


_YARN_ENTITY = "net.minecraft.entity"
_YARN_RENDER = "net.minecraft.client.render.entity"
_MOJANG_ENTITY = "net.minecraft.world.entity"
_MOJANG_RENDER = "net.minecraft.client.renderer.entity"

ENTITY_API_PROFILES: Mapping[str, EntityApiProfile] = {
    "yarn_1_21_11": EntityApiProfile(
        api_profile="yarn_1_21_11",
        platform_id="fabric-minecraft-1.21.11",
        builder_call="EntityType.Builder.create(",
        size_call=".dimensions(",
        spawn_group_class="SpawnGroup",
        attributes_class="EntityAttributes",
        renderer_registry_call="EntityRendererRegistry.register(",
        texture_method="getTexture",
        settings_class="Item.Settings",
        spawn_egg_call=".spawnEgg(",
        bases={
            "zombie": EntityBaseApi("ZombieEntity", f"{_YARN_ENTITY}.mob.ZombieEntity", "ZombieEntity.createZombieAttributes()",
                                    "ZombieEntityRenderer", f"{_YARN_RENDER}.ZombieEntityRenderer",
                                    "ZombieEntityRenderState", f"{_YARN_RENDER}.state.ZombieEntityRenderState",
                                    "minecraft:entity/zombie/zombie"),
            "spider": EntityBaseApi("SpiderEntity", f"{_YARN_ENTITY}.mob.SpiderEntity", "SpiderEntity.createSpiderAttributes()",
                                    "SpiderEntityRenderer", f"{_YARN_RENDER}.SpiderEntityRenderer",
                                    "LivingEntityRenderState", f"{_YARN_RENDER}.state.LivingEntityRenderState",
                                    "minecraft:entity/spider/spider"),
            "pig": EntityBaseApi("PigEntity", f"{_YARN_ENTITY}.passive.PigEntity", "PigEntity.createPigAttributes()",
                                 "PigEntityRenderer", f"{_YARN_RENDER}.PigEntityRenderer",
                                 "PigEntityRenderState", f"{_YARN_RENDER}.state.PigEntityRenderState",
                                 "minecraft:entity/pig/temperate_pig"),
            "cow": EntityBaseApi("CowEntity", f"{_YARN_ENTITY}.passive.CowEntity", "CowEntity.createCowAttributes()",
                                 "CowEntityRenderer", f"{_YARN_RENDER}.CowEntityRenderer",
                                 "CowEntityRenderState", f"{_YARN_RENDER}.state.CowEntityRenderState",
                                 "minecraft:entity/cow/temperate_cow"),
        },
        imports=(
            f"{_YARN_ENTITY}.EntityType",
            f"{_YARN_ENTITY}.SpawnGroup",
            f"{_YARN_ENTITY}.attribute.EntityAttributes",
            "net.minecraft.item.Item",
            "net.minecraft.item.SpawnEggItem",
            "net.minecraft.registry.Registries",
            "net.minecraft.registry.Registry",
            "net.minecraft.registry.RegistryKey",
            "net.minecraft.registry.RegistryKeys",
            "net.minecraft.util.Identifier",
            "net.fabricmc.fabric.api.object.builder.v1.entity.FabricDefaultAttributeRegistry",
            "net.fabricmc.fabric.api.biome.v1.BiomeModifications",
            "net.fabricmc.fabric.api.biome.v1.BiomeSelectors",
            "net.fabricmc.fabric.api.client.rendering.v1.EntityRendererRegistry",
        ),
    ),
    "mojang_26_2": EntityApiProfile(
        api_profile="mojang_26_2",
        platform_id="fabric-minecraft-26.2",
        builder_call="EntityType.Builder.of(",
        size_call=".sized(",
        spawn_group_class="MobCategory",
        attributes_class="Attributes",
        renderer_registry_call="EntityRendererRegistry.register(",
        texture_method="getTextureLocation",
        settings_class="Item.Properties",
        spawn_egg_call=".spawnEgg(",
        bases={
            "zombie": EntityBaseApi("Zombie", f"{_MOJANG_ENTITY}.monster.zombie.Zombie", "Zombie.createAttributes()",
                                    "ZombieRenderer", f"{_MOJANG_RENDER}.ZombieRenderer",
                                    "ZombieRenderState", f"{_MOJANG_RENDER}.state.ZombieRenderState",
                                    "minecraft:entity/zombie/zombie"),
            "spider": EntityBaseApi("Spider", f"{_MOJANG_ENTITY}.monster.spider.Spider", "Spider.createAttributes()",
                                    "SpiderRenderer", f"{_MOJANG_RENDER}.SpiderRenderer",
                                    "LivingEntityRenderState", f"{_MOJANG_RENDER}.state.LivingEntityRenderState",
                                    "minecraft:entity/spider/spider"),
            "pig": EntityBaseApi("Pig", f"{_MOJANG_ENTITY}.animal.pig.Pig", "Pig.createAttributes()",
                                 "PigRenderer", f"{_MOJANG_RENDER}.PigRenderer",
                                 "PigRenderState", f"{_MOJANG_RENDER}.state.PigRenderState",
                                 "minecraft:entity/pig/pig_temperate"),
            "cow": EntityBaseApi("Cow", f"{_MOJANG_ENTITY}.animal.cow.Cow", "Cow.createAttributes()",
                                 "CowRenderer", f"{_MOJANG_RENDER}.CowRenderer",
                                 "CowRenderState", f"{_MOJANG_RENDER}.state.CowRenderState",
                                 "minecraft:entity/cow/cow_temperate"),
        },
        imports=(
            f"{_MOJANG_ENTITY}.EntityType",
            f"{_MOJANG_ENTITY}.MobCategory",
            f"{_MOJANG_ENTITY}.ai.attributes.Attributes",
            "net.minecraft.world.item.Item",
            "net.minecraft.world.item.SpawnEggItem",
            "net.minecraft.core.Registry",
            "net.minecraft.core.registries.BuiltInRegistries",
            "net.minecraft.core.registries.Registries",
            "net.minecraft.resources.ResourceKey",
            "net.minecraft.resources.Identifier",
            "net.fabricmc.fabric.api.object.builder.v1.entity.FabricDefaultAttributeRegistry",
            "net.fabricmc.fabric.api.biome.v1.BiomeModifications",
            "net.fabricmc.fabric.api.biome.v1.BiomeSelectors",
            "net.fabricmc.fabric.api.client.rendering.v1.EntityRendererRegistry",
        ),
    ),
}


BASE_DIMENSIONS: Mapping[str, tuple[float, float]] = {
    "zombie": (0.6, 1.95), "spider": (1.4, 0.9), "pig": (0.9, 0.9), "cow": (0.9, 1.4),
}
DIMENSION_SELECTORS: Mapping[str, str] = {
    "overworld": "BiomeSelectors.foundInOverworld()",
    "nether": "BiomeSelectors.foundInTheNether()",
    "end": "BiomeSelectors.foundInTheEnd()",
}

# Names that differ per mapping family beyond the EntityApiProfile table, read with javap.
_SNIPPET_NAMES: Mapping[str, Mapping[str, str]] = {
    "yarn_1_21_11": {
        "world": "World", "world_import": "net.minecraft.world.World",
        "identifier": "Identifier.of", "key_class": "RegistryKey", "key_create": "RegistryKey.of",
        "keys": "RegistryKeys", "entity_registry": "Registries.ENTITY_TYPE", "item_registry": "Registries.ITEM",
        "settings_key": ".registryKey(", "context": "EntityRendererFactory.Context",
        "context_import": "net.minecraft.client.render.entity.EntityRendererFactory",
        "client_initializer_import": "net.fabricmc.api.ClientModInitializer",
    },
    "mojang_26_2": {
        "world": "Level", "world_import": "net.minecraft.world.level.Level",
        "identifier": "Identifier.fromNamespaceAndPath", "key_class": "ResourceKey", "key_create": "ResourceKey.create",
        "keys": "Registries", "entity_registry": "BuiltInRegistries.ENTITY_TYPE", "item_registry": "BuiltInRegistries.ITEM",
        "settings_key": ".setId(", "context": "EntityRendererProvider.Context",
        "context_import": "net.minecraft.client.renderer.entity.EntityRendererProvider",
        "client_initializer_import": "net.fabricmc.api.ClientModInitializer",
    },
}


def entity_api_snippets(api_profile: str, base: str) -> dict[str, Any]:
    """Exact per-platform Java snippets for one basic mob (placeholders in <angle brackets>)."""
    profile = ENTITY_API_PROFILES[api_profile]
    api = profile.bases[base]
    names = _SNIPPET_NAMES[api_profile]
    width, height = BASE_DIMENSIONS[base]
    generic = "<<EntityClass>>" if base == "spider" else ""
    group = profile.spawn_group_constant(base)
    texture = f'{names["identifier"]}("<namespace>", "textures/entity/<entity_id>.png")'
    return {
        "api_profile": profile.api_profile,
        "entity_class": (
            f"public class <EntityClass> extends {api.base_class} {{ "
            f"public <EntityClass>(EntityType<? extends {api.base_class}> type, {names['world']} world) {{ super(type, world); }} }}"
        ),
        "entity_type_key": (
            f'{names["key_class"]}<EntityType<?>> KEY = {names["key_create"]}({names["keys"]}.ENTITY_TYPE, '
            f'{names["identifier"]}("<namespace>", "<entity_id>"));'
        ),
        "entity_type_register": (
            f"EntityType<<EntityClass>> TYPE = Registry.register({names['entity_registry']}, KEY, "
            f"{profile.builder_call}<EntityClass>::new, {group}){profile.size_call}{width}F, {height}F).build(KEY));"
        ),
        "attributes_register": (
            f"FabricDefaultAttributeRegistry.register(TYPE, {api.attributes_call}"
            f".add({profile.attribute_constant('max_health')}, <max_health>));"
        ),
        "attribute_constants": {name: profile.attribute_constant(name) for name in ATTRIBUTE_RANGES},
        "spawn_egg_register": (
            f'{names["key_class"]}<Item> EGG_KEY = {names["key_create"]}({names["keys"]}.ITEM, '
            f'{names["identifier"]}("<namespace>", "<spawn_egg_item_id>")); '
            f"Item EGG = Registry.register({names['item_registry']}, EGG_KEY, new SpawnEggItem(new {profile.settings_class}()"
            f"{profile.spawn_egg_call}TYPE){names['settings_key']}EGG_KEY)));"
        ),
        "natural_spawn": f"BiomeModifications.addSpawn(<selector>, {group}, TYPE, <weight>, <min_group>, <max_group>);",
        "dimension_selectors": dict(DIMENSION_SELECTORS),
        "client_renderer": (
            f"{profile.renderer_registry_call}<EntityClass>.TYPE, context -> new {api.renderer_class}{generic}(context));"
        ),
        "client_renderer_tinted": (
            f"{profile.renderer_registry_call}<EntityClass>.TYPE, context -> new {api.renderer_class}{generic}(context) {{ "
            f"@Override public Identifier {profile.texture_method}({api.render_state_class} state) {{ return {texture}; }} }});"
        ),
        "imports": [
            *profile.imports,
            api.base_import, api.renderer_import, api.render_state_import,
            names["world_import"], names["context_import"], names["client_initializer_import"],
        ],
    }


def entity_api_profile_for_platform(platform_id: str) -> EntityApiProfile:
    for profile in ENTITY_API_PROFILES.values():
        if profile.platform_id == platform_id:
            return profile
    raise CapabilityModelError(f"no entity API profile for platform: {platform_id}")


def _number(value: Any, name: str, bounds: tuple[float, float]) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CapabilityModelError(f"entity {name} must be a finite number")
    if not bounds[0] <= value <= bounds[1]:
        raise CapabilityModelError(f"entity {name} must be within {bounds[0]} and {bounds[1]}")


def _integer(value: Any, name: str, bounds: tuple[int, int]) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not bounds[0] <= value <= bounds[1]:
        raise CapabilityModelError(f"entity {name} must be an integer within {bounds[0]} and {bounds[1]}")


def validate_entity_parameters(parameters: Mapping[str, Any]) -> None:
    """Validate the closed Vertical D vocabulary for one fabric.entity instance."""
    base = parameters.get("base")
    if base not in ENTITY_BASES:
        raise CapabilityModelError(f"entity base must be one of: {', '.join(ENTITY_BASES)}")
    api_profile = parameters.get("api_profile")
    if api_profile is not None and api_profile not in ENTITY_API_PROFILES:
        raise CapabilityModelError(f"unsupported entity api_profile: {api_profile}")
    attributes = parameters.get("attributes", {})
    if not isinstance(attributes, Mapping):
        raise CapabilityModelError("entity attributes must be an object")
    for name, value in attributes.items():
        if name not in ATTRIBUTE_RANGES:
            raise CapabilityModelError(f"entity attribute must be one of: {', '.join(ATTRIBUTE_RANGES)}")
        if name == "attack_damage" and base not in HOSTILE_BASES:
            raise CapabilityModelError("attack_damage is only supported for hostile bases (zombie, spider)")
        _number(value, name, ATTRIBUTE_RANGES[name])
    drops = parameters.get("drops", [])
    if not isinstance(drops, list):
        raise CapabilityModelError("entity drops must be a list")
    for drop in drops:
        if not isinstance(drop, Mapping) or not isinstance(drop.get("item_id"), str) or not _ID.match(drop["item_id"]):
            raise CapabilityModelError("each entity drop needs a namespaced item_id")
        _integer(drop.get("min", 1), "drop min", DROP_COUNT_RANGE)
        _integer(drop.get("max", 1), "drop max", DROP_COUNT_RANGE)
        if drop.get("min", 1) > drop.get("max", 1):
            raise CapabilityModelError("entity drop min must not exceed max")
    spawn = parameters.get("natural_spawn")
    if spawn is not None:
        if not isinstance(spawn, Mapping) or spawn.get("dimension") not in NATURAL_SPAWN_DIMENSIONS:
            raise CapabilityModelError(f"natural_spawn dimension must be one of: {', '.join(NATURAL_SPAWN_DIMENSIONS)}")
        _integer(spawn.get("weight"), "spawn weight", SPAWN_WEIGHT_RANGE)
        _integer(spawn.get("min_group", 1), "spawn min_group", SPAWN_GROUP_RANGE)
        _integer(spawn.get("max_group", 1), "spawn max_group", SPAWN_GROUP_RANGE)
        if spawn.get("min_group", 1) > spawn.get("max_group", 1):
            raise CapabilityModelError("natural_spawn min_group must not exceed max_group")


__all__ = [
    "ATTRIBUTE_RANGES",
    "BASE_DIMENSIONS",
    "DIMENSION_SELECTORS",
    "entity_api_snippets",
    "ENTITY_API_PROFILES",
    "ENTITY_BASES",
    "EntityApiProfile",
    "EntityBaseApi",
    "HOSTILE_BASES",
    "NATURAL_SPAWN_DIMENSIONS",
    "entity_api_profile_for_platform",
    "validate_entity_parameters",
]
