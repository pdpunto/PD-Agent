"""Bounded, version-aware knowledge for the M3 Vertical A composition."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .canonical import canonical_json
from .models import (
    CompatibilityStatus,
    KnowledgeEnvironment,
    KnowledgeItem,
    KnowledgeNeed,
    KnowledgeProvenance,
    KnowledgeRetrievalStatus,
    KnowledgeSourceResult,
    KnowledgeType,
    SourceAuthority,
)


_SUPPORTED_ENVIRONMENTS = (
    KnowledgeEnvironment(
        minecraft_version="1.21.11",
        loader_version="0.19.3",
        loom_version="1.13.3",
        mappings_namespace="yarn",
        mappings_version="1.21.11+build.6",
        fabric_api_version="0.141.6+1.21.11",
        java_version="21",
    ),
    KnowledgeEnvironment(
        minecraft_version="26.2",
        loader_version="0.19.3",
        loom_version="1.17-SNAPSHOT",
        fabric_api_version="0.158.0+26.2",
        java_version="25",
    ),
)

_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_a_composition", "composition", KnowledgeType.CAPABILITY, "Block, BlockItem, minimal assets and recipe form one bounded composition."),
    ("block_registration", "block", KnowledgeType.API, "A block uses a stable namespace and identifier and is registered during initialization."),
    ("block_item", "block item", KnowledgeType.PATTERN, "A BlockItem is a distinct item registry entry associated with the intended Block."),
    ("blockstate_asset", "blockstate", KnowledgeType.PATTERN, "A blockstate resource maps the block identifier to a bounded block model reference."),
    ("block_model_asset", "block model", KnowledgeType.PATTERN, "A block model uses a bounded parent or texture reference for the block resource."),
    ("item_model_asset", "item model", KnowledgeType.PATTERN, "An item model references the associated BlockItem resource using the platform-valid form. Every item also needs the item definition assets/<namespace>/items/<item_id>.json = {\"model\": {\"type\": \"minecraft:model\", \"model\": \"<namespace>:item/<item_id>\"}}; without it the item renders as the purple-black missing texture."),
    ("texture_reference", "texture", KnowledgeType.PATTERN, "REUSE, DERIVE and GENERATE are bounded asset strategies; REUSE needs a valid reference. With DERIVE and a tint, PD Agent itself writes the tinted PNG before you start; never write or edit PNG files, only point the item model at the contract texture_reference (\"textures\": {\"layer0\": \"<namespace>:item/<item_id>\"})."),
    ("recipe_resource", "recipe", KnowledgeType.CONCEPT, "A recipe is a bounded data resource with namespace, ingredients, result and positive count."),
    ("vertical_b_items", "standalone item", KnowledgeType.CAPABILITY, "A standalone Fabric item is a bounded registry capability independent of a BlockItem."),
    ("item_registration", "item registration", KnowledgeType.API, "A standalone item uses a stable identifier and is registered during Fabric initialization."),
    ("item_settings", "Item.Settings", KnowledgeType.PATTERN, "Item.Settings carries only bounded, platform-compatible settings for the item declaration."),
    ("item_assets", "item assets", KnowledgeType.PATTERN, "An item model, language entry and bounded texture strategy provide the standalone item resources. Every item also needs the item definition assets/<namespace>/items/<item_id>.json = {\"model\": {\"type\": \"minecraft:model\", \"model\": \"<namespace>:item/<item_id>\"}}; without it the item renders as the purple-black missing texture."),
    ("item_resource", "item resource", KnowledgeType.PATTERN, "Standalone item resources stay under the namespace assets path and use the declared item identifier."),
    ("recipe_ingredients", "recipe ingredients", KnowledgeType.PATTERN, "Recipe ingredients preserve vanilla registry references and explicit own-task item references. On both certified platforms each ingredient is a plain namespaced id string such as \"minecraft:stick\" (shapeless: an \"ingredients\" list of strings; shaped: \"key\" values are strings), never an {\"item\": ...} object."),
    ("platform_versioning", "platform versioning", KnowledgeType.CONCEPT, "Fabric item and recipe APIs are selected against the exact Minecraft, Loader, API and mappings environment."),
)

_VERTICAL_C_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_c_composition", "tool weapon armor", KnowledgeType.CAPABILITY, "Tool, Weapon and Armor are semantics composed over exactly one registered fabric.item; the item keeps its registration identity."),
    ("tool_semantics", "tool", KnowledgeType.API, "A Tool is a plain Item configured with the settings helper named after its subtype (pickaxe, axe, shovel, hoe) taking a vanilla ToolMaterial, attack damage and attack speed; the material supplies durability, repair tag, enchantability and mining rules."),
    ("weapon_semantics", "weapon", KnowledgeType.API, "A sword-like Weapon is a plain Item configured with the sword settings helper taking a vanilla ToolMaterial, attack damage and attack speed; effective damage adds the material attack bonus."),
    ("armor_semantics", "armor", KnowledgeType.API, "Armor is a plain Item configured with the humanoid armor settings helper taking a vanilla ArmorMaterial and one of HELMET, CHESTPLATE, LEGGINGS or BOOTS; the material and slot supply durability, defense, toughness, equip slot and repair tag. When the contract armor spec has an equipment_asset, the worn armor must look tinted: build the custom_armor_material (every value of the vanilla material, own equipment asset) once, use it instead of the vanilla constant, and write the equipment asset JSON {\"layers\": {\"humanoid\": [{\"texture\": \"<asset_id>\"}], \"humanoid_leggings\": [{\"texture\": \"<asset_id>\"}]}}; PD Agent writes the worn textures."),
    ("equipment_materials", "equipment materials", KnowledgeType.CONCEPT, "Only vanilla materials are used: tool materials wood, stone, copper, iron, gold, diamond, netherite; armor materials leather, copper, chain, iron, gold, diamond, netherite. Vanilla armor materials need no equipment asset resource."),
    ("equipment_assets_recipes", "equipment assets and recipes", KnowledgeType.PATTERN, "Equipment items reuse the standalone item model, language entry and texture strategy, and ordinary crafting recipes whose output is the equipment item. Every item also needs the item definition assets/<namespace>/items/<item_id>.json = {\"model\": {\"type\": \"minecraft:model\", \"model\": \"<namespace>:item/<item_id>\"}}; without it the item renders as the purple-black missing texture."),
    ("equipment_platform_api", "equipment platform api", KnowledgeType.CONCEPT, "Equipment source must use the exact API names of the resolved platform profile. A tool, weapon or armor piece is a plain Item whose settings call the family helper (tool_call, weapon_call, armor_call) with a vanilla material constant; never subclass removed classes such as ArmorItem, PickaxeItem or SwordItem."),
)
_VERTICAL_D_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_d_composition", "basic mob", KnowledgeType.CAPABILITY, "A basic mob is a subclass of one vanilla base (zombie, spider, pig or cow) that keeps the vanilla AI, model and sounds. Put the entity class with its registration in the main source path of the contract, call a static register method of it from ModInitializer.onInitialize, and put the renderer in the contract client source class (a ClientModInitializer) listed under \"client\" in fabric.mod.json entrypoints. Items of the same task (for example a drop item) are registered as standalone items. PD Agent writes tinted PNG textures before you start; never write or edit PNG files."),
    ("entity_registration", "entity registration", KnowledgeType.API, "Register the EntityType once, statically, with the platform builder, the vanilla size of the base and a registry key built from the namespace and entity id; the constructor takes the EntityType and the world and calls super. Use the listed imports; on 26.2 vanilla entity type constants live in EntityTypes, not EntityType."),
    ("entity_attributes", "entity attributes", KnowledgeType.API, "Default attributes are registered once with FabricDefaultAttributeRegistry.register from the vanilla attribute builder of the base; .add(<attribute>, <value>) overrides only the declared attributes, the rest keep vanilla values."),
    ("entity_rendering", "entity rendering", KnowledgeType.API, "The client entrypoint registers the vanilla renderer of the base for the new type. With a tint, an anonymous renderer subclass overrides the texture method to return <namespace>:textures/entity/<entity_id>.png; without a tint the vanilla renderer is used unchanged."),
    ("entity_drops", "entity drops", KnowledgeType.PATTERN, "Drops are an entity loot table at data/<namespace>/loot_table/entities/<entity_id>.json: {\"type\": \"minecraft:entity\", \"pools\": [...]} with one pool per drop, an item entry {\"type\": \"minecraft:item\", \"name\": \"<item id>\"} and a minecraft:set_count function with a uniform count from min to max. The entity type finds it by default; no Java code is needed. Recipe ingredients are plain namespaced id strings."),
    ("spawn_egg", "spawn egg", KnowledgeType.PATTERN, "The spawn egg is a SpawnEggItem registered in the entity class after the type, built from item settings with the spawnEgg(TYPE) call and the item registry key. Resources: models/item/<egg>.json (parent minecraft:item/generated, layer0 the contract egg texture), items/<egg>.json ({\"model\": {\"type\": \"minecraft:model\", \"model\": \"<namespace>:item/<egg>\"}}) and the item.<namespace>.<egg> language entry next to entity.<namespace>.<entity_id>. Add the egg to the spawn_eggs creative tab with the creative_tab call of the item registration api."),
    ("natural_spawn", "natural spawn", KnowledgeType.API, "Natural spawning uses BiomeModifications.addSpawn with the biome selector of the declared dimension, the spawn group of the base, the type, the declared weight and group sizes, called once during initialization."),
    ("entity_platform_api", "entity platform api", KnowledgeType.CONCEPT, "Entity source must use the exact API names and imports of the resolved platform profile; on 26.2 vanilla entity type constants live in EntityTypes, not EntityType."),
)
_VERTICAL_E_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_e_composition", "material blocks", KnowledgeType.CAPABILITY, "A new material copies one vanilla model. Its ore, deepslate ore and storage blocks copy the shallow settings of the vanilla block (hardness, sound, tool requirement) and register a BlockItem with the same id. PD Agent itself writes, before you start, every data file copied from the vanilla model (worldgen features, block loot tables, smelting and storage recipes, mineable and needs-tool tags) and the tinted PNG textures; never write or edit those, only the Java and the block assets."),
    ("material_block_registration", "material block registration", KnowledgeType.API, "Register each block in its contract source class with the snippet of its role: an ore drops the vanilla experience, a storage block is a plain Block. Use the shallow copy of the vanilla settings; the full copy also copies the vanilla loot table and name. Add the BlockItem to the creative_tab of the contract spec."),
    ("material_world_generation", "material world generation", KnowledgeType.API, "The ore spawns like its vanilla model: PD Agent already wrote the model's configured and placed features under data/<namespace>/worldgen. In the contract world generation class, a static register() called from onInitialize adds every placed feature of the contract spec to the model's biomes with add_feature; the features list and biome selector come from the contract spec."),
    ("material_block_assets", "material block assets", KnowledgeType.PATTERN, "Each block needs blockstates/<id>.json {\"variants\": {\"\": {\"model\": \"<namespace>:block/<id>\"}}}, models/block/<id>.json {\"parent\": \"minecraft:block/cube_all\", \"textures\": {\"all\": \"<texture_reference>\"}}, the item definition items/<id>.json {\"model\": {\"type\": \"minecraft:model\", \"model\": \"<namespace>:block/<id>\"}} and the language entry block.<namespace>.<id>."),
)
_VERTICAL_G_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_g_composition", "behaviors and food", KnowledgeType.CAPABILITY, "A behavior is one trigger plus one action with fixed values from the contract spec. The item or block keeps its normal registration but is constructed as its own class (new <Class>(...)) that overrides the vanilla hook of each trigger and runs the actions there, on the server only. A food item copies a vanilla food with one settings call. Never invent other behaviors or change the values; the contract targets list the exact methods to paste."),
    ("behavior_hooks", "behavior hooks", KnowledgeType.API, "Each trigger is one overridden vanilla method: item use, item hit, item eaten, block stepped on, block used. Paste the hook template of the platform and put the actions where <BODY> is; inside it a server world variable named server is in scope. Eating must return the super call so the food is still eaten; stepping acts once a second."),
    ("behavior_actions", "behavior actions", KnowledgeType.API, "Each action is a short statement on one entity: <E> is the entity variable of the hook (self or target), <N> the value from the spec (effect ticks are seconds x 20, amplifier is level - 1). A hit chance below 1 wraps the action in the random roll template."),
    ("food_components", "food components", KnowledgeType.API, "A food item copies its vanilla model: the item settings call .food(<vanilla food>) and, for golden apples and dried kelp, also the vanilla consumable. Do not build custom food values. Extra effects on eating go in the eating hook."),
    ("behavior_platform_api", "behavior platform api", KnowledgeType.CONCEPT, "Behavior code must use the exact names and imports of the resolved platform; names of the other mappings fail the build or PRE_BUILD."),
)
_VERTICAL_G_KEYS = frozenset(item[0] for item in _VERTICAL_G_DOMAINS)
_VERTICAL_C_KEYS = frozenset(item[0] for item in _VERTICAL_C_DOMAINS)
_VERTICAL_E_KEYS = frozenset(item[0] for item in _VERTICAL_E_DOMAINS)
_VERTICAL_D_KEYS = frozenset(item[0] for item in _VERTICAL_D_DOMAINS)
_VERTICAL_B_KEYS = frozenset(item[0] for item in _DOMAINS[8:])
_ALL_DOMAINS = (*_DOMAINS, *_VERTICAL_C_DOMAINS, *_VERTICAL_D_DOMAINS, *_VERTICAL_E_DOMAINS, *_VERTICAL_G_DOMAINS)


# Registration verified by real builds and runtime harness runs on each platform.
_ITEM_REGISTRATION_API: dict[str, dict[str, Any]] = {
    "yarn": {
        "imports": [
            "net.minecraft.item.Item",
            "net.minecraft.registry.Registries",
            "net.minecraft.registry.Registry",
            "net.minecraft.registry.RegistryKey",
            "net.minecraft.registry.RegistryKeys",
            "net.minecraft.util.Identifier",
        ],
        "registry_key": 'RegistryKey<Item> KEY = RegistryKey.of(RegistryKeys.ITEM, Identifier.of("<namespace>", "<item_id>"));',
        "register": "Item ITEM = Registry.register(Registries.ITEM, KEY, new Item(new Item.Settings().registryKey(KEY)));",
    },
    "mojang": {
        "imports": [
            "net.minecraft.core.Registry",
            "net.minecraft.core.registries.BuiltInRegistries",
            "net.minecraft.core.registries.Registries",
            "net.minecraft.resources.Identifier",
            "net.minecraft.resources.ResourceKey",
            "net.minecraft.world.item.Item",
        ],
        "registry_key": 'ResourceKey<Item> KEY = ResourceKey.create(Registries.ITEM, Identifier.fromNamespaceAndPath("<namespace>", "<item_id>"));',
        "register": "Item ITEM = Registry.register(BuiltInRegistries.ITEM, KEY, new Item(new Item.Properties().setId(KEY)));",
    },
}
_ITEM_REGISTRATION_RULES = (
    "Set the registry key on the settings before the Item is constructed; otherwise startup fails with 'Item id not set'.",
    "Equipment helpers chain on the same settings object before the key is set.",
    "Reference every item class from ModInitializer.onInitialize so its static registration runs.",
    "Registering does not show an item in the creative inventory: during initialization add each item to the creative_tab of its contract spec (tools, combat, ingredients, spawn_eggs...) with the creative_tab call, naming the item field <ITEM_ID> in upper case.",
)


def _item_registration_api(environment: KnowledgeEnvironment) -> dict[str, Any]:
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.creative_tabs import CREATIVE_TAB_API, CREATIVE_TAB_CONSTANTS

    family = "yarn" if environment.mappings_namespace == "yarn" else "mojang"
    creative_tab = {
        "imports": list(CREATIVE_TAB_API[family]["imports"]),
        "call": CREATIVE_TAB_API[family]["add_to_tab"],
        "tabs": dict(CREATIVE_TAB_CONSTANTS[family]),
    }
    return {**_ITEM_REGISTRATION_API[family], "creative_tab": creative_tab, "rules": list(_ITEM_REGISTRATION_RULES)}


def _equipment_api(environment: KnowledgeEnvironment) -> dict[str, Any]:
    """Exact per-platform equipment API names from the single Fabric table."""
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.equipment import EQUIPMENT_API_PROFILES

    profile = EQUIPMENT_API_PROFILES["yarn_1_21_11" if environment.mappings_namespace == "yarn" else "mojang_26_2"]
    return {
        "api_profile": profile.api_profile,
        "settings_class": profile.settings_class,
        "tool_call": f"new {profile.settings_class}().pickaxe({profile.tool_material_constant('iron')}, 1.0F, -2.8F)",
        "weapon_call": f"new {profile.settings_class}().sword({profile.tool_material_constant('iron')}, 3.0F, -2.4F)",
        "armor_call": (
            f"new {profile.settings_class}().{profile.armor_method}("
            f"{profile.armor_material_constant('iron')}, {profile.armor_slot_constant('helmet')})"
        ),
        "chain_armor_material": profile.armor_material_constant("chain"),
        "custom_armor_material": profile.custom_armor_material("iron", "<namespace>:<asset>"),
        "custom_armor_material_imports": list(profile.custom_material_imports),
        "armor_slot_class": profile.armor_slot_class,
        "imports": list(profile.imports),
    }


_ENTITY_DOMAIN_KEYS: dict[str, tuple[str, ...]] = {
    "entity_registration": ("entity_class", "entity_type_key", "entity_type_register", "imports"),
    "entity_attributes": ("attributes_register", "attribute_constants"),
    "entity_rendering": ("client_renderer", "client_renderer_tinted"),
    "spawn_egg": ("spawn_egg_register",),
    "natural_spawn": ("natural_spawn", "dimension_selectors"),
    "entity_platform_api": ("imports",),
}


def _entity_api(environment: KnowledgeEnvironment, domain: str, hints: tuple[str, ...] = ()) -> dict[str, Any]:
    """The slice of the exact per-platform entity snippets one domain needs, from the single Fabric table.

    A need may name the requested bases with `base:<name>` hints; only those are served.
    """
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.entities import ENTITY_BASES, entity_api_snippets

    api_profile = "yarn_1_21_11" if environment.mappings_namespace == "yarn" else "mojang_26_2"
    wanted = [base for base in ENTITY_BASES if f"base:{base}" in hints] or list(ENTITY_BASES)
    snippets = {base: entity_api_snippets(api_profile, base) for base in wanted}
    api: dict[str, Any] = {"api_profile": api_profile}
    for key in _ENTITY_DOMAIN_KEYS[domain]:
        values = {base: snippet[key] for base, snippet in snippets.items()}
        if key == "imports":
            api[key] = sorted({name for names in values.values() for name in names})
        elif len({json.dumps(value, sort_keys=True) for value in values.values()}) == 1:
            api[key] = next(iter(values.values()))
        else:
            api[key] = values
    if domain == "entity_registration":
        api["item_registration"] = _item_registration_api(environment)
    return api


def _material_block_api(environment: KnowledgeEnvironment, hints: tuple[str, ...] = ()) -> dict[str, Any]:
    """Exact per-platform block registration; `vanilla:<block>` hints pick the examples served."""
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.material_blocks import MATERIAL_BLOCK_API_PROFILES, material_block_role

    profile = MATERIAL_BLOCK_API_PROFILES["yarn_1_21_11" if environment.mappings_namespace == "yarn" else "mojang_26_2"]
    vanilla = [hint.removeprefix("vanilla:") for hint in hints if hint.startswith("vanilla:")] or ["diamond_ore", "diamond_block"]
    examples = {}
    for block in vanilla:
        try:
            role = material_block_role(block)
        except Exception:  # noqa: BLE001 - unknown hints are ignored
            continue
        examples[block] = profile.snippet(role, "<namespace>", f"<{role}_block_id>", block)
    return {
        "api_profile": profile.api_profile,
        "examples": examples,
        "imports": list(profile.imports),
        "item_registration": _item_registration_api(environment),
    }


def _material_world_api(environment: KnowledgeEnvironment) -> dict[str, Any]:
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.material_world import MATERIAL_WORLD_API_PROFILES

    profile = MATERIAL_WORLD_API_PROFILES["yarn_1_21_11" if environment.mappings_namespace == "yarn" else "mojang_26_2"]
    return {
        "api_profile": profile.api_profile,
        "add_feature": profile.add_feature.replace("{SELECTOR}", "<selector>").replace("{namespace}", "<namespace>").replace("{feature}", "<placed_feature>"),
        "selectors": dict(profile.selectors),
        "imports": list(profile.imports),
    }


def _behavior_api(environment: KnowledgeEnvironment, domain: str, hints: tuple[str, ...] = ()) -> dict[str, Any]:
    """Exact per-platform behavior templates from the single Fabric table; `trigger:` and `action:` hints narrow them."""
    # Imported lazily: pd_agent.fabric imports the Brain through orchestration.
    from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES, VANILLA_FOODS, _HOOK_VARIABLES

    profile = BEHAVIOR_API_PROFILES["yarn_1_21_11" if environment.mappings_namespace == "yarn" else "mojang_26_2"]
    triggers = {hint.removeprefix("trigger:") for hint in hints if hint.startswith("trigger:")}
    actions = {hint.removeprefix("action:") for hint in hints if hint.startswith("action:")}
    api: dict[str, Any] = {"api_profile": profile.api_profile}
    if domain == "behavior_hooks":
        api["hooks"] = {
            f"{owner} {trigger}": template for (owner, trigger), template in profile.hook_templates.items()
            if not triggers or trigger in triggers
        }
        api["entity_variables"] = {
            f"{owner} {trigger}": dict(names) for (owner, trigger), names in _HOOK_VARIABLES.items()
            if not triggers or trigger in triggers
        }
    elif domain == "behavior_actions":
        api["actions"] = {name: code for name, code in profile.action_templates.items() if not actions or name in actions}
        api["chance"] = profile.chance_template
        api["effect_constant_example"] = profile.effect_constant("minecraft:night_vision")
    elif domain == "food_components":
        api["food_calls"] = {name: profile.food_call(name) for name in VANILLA_FOODS}
    elif domain == "behavior_platform_api":
        api["imports"] = list(profile.imports)
        api["names_of_the_other_mappings"] = list(profile.foreign_names)
        api["velocity_sync_field"] = profile.velocity_flag
    return api


@dataclass(slots=True)
class FabricVerticalAKnowledgeSource:
    """Serve only generic Vertical A facts for explicitly supported environments."""

    source_id: str = "pd-agent:vertical-a-knowledge"
    source_kind: str = "m3-vertical-a-reference"
    artifact_version: str = "m3-vertical-a-1"
    artifact_url: str = "local://pd-agent/m3/vertical-a"
    artifact_checksum: str = field(init=False)

    def __post_init__(self) -> None:
        self.artifact_checksum = hashlib.sha256(canonical_json(_ALL_DOMAINS).encode("utf-8")).hexdigest()

    @property
    def version_sensitive(self) -> bool:
        return True

    def supports(self, need: KnowledgeNeed) -> bool:
        return need.type in {KnowledgeType.API, KnowledgeType.PATTERN, KnowledgeType.CONCEPT, KnowledgeType.CAPABILITY}

    def compatibility(self, environment: KnowledgeEnvironment) -> CompatibilityStatus:
        return CompatibilityStatus.COMPATIBLE if environment in _SUPPORTED_ENVIRONMENTS else CompatibilityStatus.INCOMPATIBLE

    def resolve(self, need: KnowledgeNeed, offline: bool = False) -> KnowledgeSourceResult:
        if not self.supports(need):
            return self._result(need, KnowledgeRetrievalStatus.UNSUPPORTED_NEED, "unsupported Vertical A need type")
        if self.compatibility(need.environment) is not CompatibilityStatus.COMPATIBLE:
            return self._result(need, KnowledgeRetrievalStatus.VERSION_MISMATCH, "Vertical A environment is incompatible")
        domain = next((item for item in _ALL_DOMAINS if item[0] == need.query.casefold()), None)
        if domain is None:
            return self._result(need, KnowledgeRetrievalStatus.NO_COMPATIBLE_KNOWLEDGE, "no bounded Fabric domain matched")
        key, subject, kind, summary = domain
        content: dict[str, Any] = {
            "domain": key,
            "subject": subject,
            "kind": kind.value,
            "summary": summary,
            "platform": need.environment.minecraft_version,
            "mappings_namespace": need.environment.mappings_namespace,
            "version_sensitive": True,
        }
        if key in {"tool_semantics", "weapon_semantics", "armor_semantics", "equipment_platform_api"}:
            content["api"] = _equipment_api(need.environment)
        if key in {"item_registration", "item_settings"}:
            content["api"] = _item_registration_api(need.environment)
        if key in _ENTITY_DOMAIN_KEYS:
            content["api"] = _entity_api(need.environment, key, tuple(need.hints))
        if key == "material_block_registration":
            content["api"] = _material_block_api(need.environment, tuple(need.hints))
        if key == "material_world_generation":
            content["api"] = _material_world_api(need.environment)
        if key in _VERTICAL_G_KEYS and key != "vertical_g_composition":
            content["api"] = _behavior_api(need.environment, key, tuple(need.hints))
        provenance = KnowledgeProvenance(
            source_id=self.source_id,
            source_kind=self.source_kind,
            locator=self.artifact_url,
            artifact_or_document_version=self.artifact_version,
            revision=self.artifact_version,
            checksum_algorithm="sha256",
            checksum=self.artifact_checksum,
            license_id_or_policy="project-bounded-reference",
            retrieved_at=datetime.now(timezone.utc),
        )
        item = KnowledgeItem(
            id=f"vertical-a:{key}",
            content=content,
            environment=need.environment,
            authority=SourceAuthority.AUTHORITATIVE_SOURCE,
            provenance=provenance,
            metadata={
                "record_identity": hashlib.sha256(canonical_json(content).encode("utf-8")).hexdigest(),
                "capability": (
                    "vertical_g" if key in _VERTICAL_G_KEYS
                    else "vertical_e" if key in _VERTICAL_E_KEYS
                    else "vertical_d" if key in _VERTICAL_D_KEYS
                    else "vertical_c" if key in _VERTICAL_C_KEYS
                    else "vertical_b" if key in _VERTICAL_B_KEYS else "vertical_a"
                ),
            },
            version_sensitive=True,
        )
        return KnowledgeSourceResult(
            status=KnowledgeRetrievalStatus.SUCCESS,
            source_id=self.source_id,
            source_kind=self.source_kind,
            need=need,
            items=(item,),
            provenance=(provenance,),
        )

    def _result(self, need: KnowledgeNeed, status: KnowledgeRetrievalStatus, error: str) -> KnowledgeSourceResult:
        return KnowledgeSourceResult(status, self.source_id, self.source_kind, need, error=error)


FabricVerticalBKnowledgeSource = FabricVerticalAKnowledgeSource


__all__ = ["FabricVerticalAKnowledgeSource", "FabricVerticalBKnowledgeSource"]
