"""Bounded, version-aware knowledge for the M3 Vertical A composition."""

from __future__ import annotations

import hashlib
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
    ("item_model_asset", "item model", KnowledgeType.PATTERN, "An item model references the associated BlockItem resource using the platform-valid form."),
    ("texture_reference", "texture", KnowledgeType.PATTERN, "REUSE, DERIVE and GENERATE are bounded asset strategies; REUSE needs a valid reference. With DERIVE and a tint, PD Agent itself writes the tinted PNG before you start; never write or edit PNG files, only point the item model at the contract texture_reference (\"textures\": {\"layer0\": \"<namespace>:item/<item_id>\"})."),
    ("recipe_resource", "recipe", KnowledgeType.CONCEPT, "A recipe is a bounded data resource with namespace, ingredients, result and positive count."),
    ("vertical_b_items", "standalone item", KnowledgeType.CAPABILITY, "A standalone Fabric item is a bounded registry capability independent of a BlockItem."),
    ("item_registration", "item registration", KnowledgeType.API, "A standalone item uses a stable identifier and is registered during Fabric initialization."),
    ("item_settings", "Item.Settings", KnowledgeType.PATTERN, "Item.Settings carries only bounded, platform-compatible settings for the item declaration."),
    ("item_assets", "item assets", KnowledgeType.PATTERN, "An item model, language entry and bounded texture strategy provide the standalone item resources."),
    ("item_resource", "item resource", KnowledgeType.PATTERN, "Standalone item resources stay under the namespace assets path and use the declared item identifier."),
    ("recipe_ingredients", "recipe ingredients", KnowledgeType.PATTERN, "Recipe ingredients preserve vanilla registry references and explicit own-task item references. On both certified platforms each ingredient is a plain namespaced id string such as \"minecraft:stick\" (shapeless: an \"ingredients\" list of strings; shaped: \"key\" values are strings), never an {\"item\": ...} object."),
    ("platform_versioning", "platform versioning", KnowledgeType.CONCEPT, "Fabric item and recipe APIs are selected against the exact Minecraft, Loader, API and mappings environment."),
)

_VERTICAL_C_DOMAINS: tuple[tuple[str, str, KnowledgeType, str], ...] = (
    ("vertical_c_composition", "tool weapon armor", KnowledgeType.CAPABILITY, "Tool, Weapon and Armor are semantics composed over exactly one registered fabric.item; the item keeps its registration identity."),
    ("tool_semantics", "tool", KnowledgeType.API, "A Tool is a plain Item configured with the settings helper named after its subtype (pickaxe, axe, shovel, hoe) taking a vanilla ToolMaterial, attack damage and attack speed; the material supplies durability, repair tag, enchantability and mining rules."),
    ("weapon_semantics", "weapon", KnowledgeType.API, "A sword-like Weapon is a plain Item configured with the sword settings helper taking a vanilla ToolMaterial, attack damage and attack speed; effective damage adds the material attack bonus."),
    ("armor_semantics", "armor", KnowledgeType.API, "Armor is a plain Item configured with the humanoid armor settings helper taking a vanilla ArmorMaterial and one of HELMET, CHESTPLATE, LEGGINGS or BOOTS; the material and slot supply durability, defense, toughness, equip slot and repair tag."),
    ("equipment_materials", "equipment materials", KnowledgeType.CONCEPT, "Only vanilla materials are used: tool materials wood, stone, copper, iron, gold, diamond, netherite; armor materials leather, copper, chain, iron, gold, diamond, netherite. Vanilla armor materials need no equipment asset resource."),
    ("equipment_assets_recipes", "equipment assets and recipes", KnowledgeType.PATTERN, "Equipment items reuse the standalone item model, language entry and texture strategy, and ordinary crafting recipes whose output is the equipment item."),
    ("equipment_platform_api", "equipment platform api", KnowledgeType.CONCEPT, "Equipment source must use the exact API names of the resolved platform profile."),
)
_VERTICAL_C_KEYS = frozenset(item[0] for item in _VERTICAL_C_DOMAINS)
_VERTICAL_B_KEYS = frozenset(item[0] for item in _DOMAINS[8:])
_ALL_DOMAINS = (*_DOMAINS, *_VERTICAL_C_DOMAINS)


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
)


def _item_registration_api(environment: KnowledgeEnvironment) -> dict[str, Any]:
    family = "yarn" if environment.mappings_namespace == "yarn" else "mojang"
    return {**_ITEM_REGISTRATION_API[family], "rules": list(_ITEM_REGISTRATION_RULES)}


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
        "armor_slot_class": profile.armor_slot_class,
        "imports": list(profile.imports),
    }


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
                "capability": "vertical_c" if key in _VERTICAL_C_KEYS else "vertical_b" if key in _VERTICAL_B_KEYS else "vertical_a",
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
