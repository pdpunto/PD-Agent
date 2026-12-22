"""Bounded Vertical C equipment vocabulary and per-platform API names.

This module is the single place that knows how Tool, Weapon and Armor
semantics map to each certified platform's source API. Numeric material
values are never duplicated here: the runtime probe reads them from the
vanilla material objects.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping

from .capabilities import CapabilityModelError


EQUIPMENT_CAPABILITIES: Mapping[str, str] = {
    "tool": "fabric.tool",
    "weapon": "fabric.weapon",
    "armor": "fabric.armor",
}
TOOL_SUBTYPES = ("pickaxe", "axe", "shovel", "hoe")
WEAPON_SUBTYPES = ("sword",)
ARMOR_SLOTS = ("helmet", "chestplate", "leggings", "boots")
TOOL_MATERIALS = ("wood", "stone", "copper", "iron", "gold", "diamond", "netherite")
ARMOR_MATERIALS = ("leather", "copper", "chain", "iron", "gold", "diamond", "netherite")
# Bonus over the tier; vanilla hoes go down to -4.0 (netherite).
ATTACK_DAMAGE_RANGE = (-4.0, 64.0)
ATTACK_SPEED_RANGE = (-4.0, 4.0)

# Vanilla blocks inside each subtype's mineable tag on both platforms.
TOOL_REFERENCE_BLOCKS: Mapping[str, str] = {
    "pickaxe": "minecraft:stone",
    "axe": "minecraft:oak_log",
    "shovel": "minecraft:dirt",
    "hoe": "minecraft:hay_block",
}


@dataclass(frozen=True, slots=True)
class EquipmentApiProfile:
    """Source API names for one certified platform."""

    api_profile: str
    platform_id: str
    settings_class: str
    armor_method: str
    armor_slot_class: str
    tool_material_class: str
    armor_material_class: str
    armor_material_names: Mapping[str, str]
    imports: tuple[str, ...] = ()
    equipment_asset_registry: str = ""
    equipment_asset_key: str = ""
    custom_material_imports: tuple[str, ...] = ()

    def tool_material_constant(self, material: str) -> str:
        return f"{self.tool_material_class}.{material.upper()}"

    def armor_material_constant(self, material: str) -> str:
        return f"{self.armor_material_class}.{self.armor_material_names.get(material, material.upper())}"

    def armor_slot_constant(self, slot: str) -> str:
        return f"{self.armor_slot_class}.{slot.upper()}"

    def custom_armor_material(self, base_material: str, asset_id: str) -> str:
        """A material with every value of a vanilla one and its own look (equipment asset)."""
        namespace, asset = asset_id.split(":", 1)
        base = self.armor_material_constant(base_material)
        name = asset.upper()
        values = ", ".join(f"{base}.{accessor}()" for accessor in (
            "durability", "defense", "enchantmentValue", "equipSound", "toughness", "knockbackResistance", "repairIngredient",
        ))
        key = self.equipment_asset_key.replace("<namespace>", namespace).replace("<asset>", asset)
        return (
            f"public static final {key.split(' = ')[0]} {name}_ASSET = {key.split(' = ')[1]};\n"
            f"public static final ArmorMaterial {name}_MATERIAL = new ArmorMaterial({values}, {name}_ASSET);"
        )

    def family_call(self, family: str, subtype_or_slot: str) -> str:
        if family == "armor":
            return f".{self.armor_method}("
        return f".{subtype_or_slot}("


EQUIPMENT_API_PROFILES: Mapping[str, EquipmentApiProfile] = {
    "yarn_1_21_11": EquipmentApiProfile(
        api_profile="yarn_1_21_11",
        platform_id="fabric-minecraft-1.21.11",
        settings_class="Item.Settings",
        armor_method="armor",
        armor_slot_class="EquipmentType",
        tool_material_class="ToolMaterial",
        armor_material_class="ArmorMaterials",
        armor_material_names={"chain": "CHAIN"},
        imports=(
            "net.minecraft.item.Item",
            "net.minecraft.item.ToolMaterial",
            "net.minecraft.item.equipment.ArmorMaterials",
            "net.minecraft.item.equipment.EquipmentType",
        ),
        equipment_asset_registry="EquipmentAssetKeys.REGISTRY_KEY",
        equipment_asset_key='RegistryKey<EquipmentAsset> = RegistryKey.of(EquipmentAssetKeys.REGISTRY_KEY, Identifier.of("<namespace>", "<asset>"))',
        custom_material_imports=(
            "net.minecraft.item.equipment.ArmorMaterial",
            "net.minecraft.item.equipment.EquipmentAsset",
            "net.minecraft.item.equipment.EquipmentAssetKeys",
            "net.minecraft.registry.RegistryKey",
            "net.minecraft.util.Identifier",
        ),
    ),
    "mojang_26_2": EquipmentApiProfile(
        api_profile="mojang_26_2",
        platform_id="fabric-minecraft-26.2",
        settings_class="Item.Properties",
        armor_method="humanoidArmor",
        armor_slot_class="ArmorType",
        tool_material_class="ToolMaterial",
        armor_material_class="ArmorMaterials",
        armor_material_names={"chain": "CHAINMAIL"},
        imports=(
            "net.minecraft.world.item.Item",
            "net.minecraft.world.item.ToolMaterial",
            "net.minecraft.world.item.equipment.ArmorMaterials",
            "net.minecraft.world.item.equipment.ArmorType",
        ),
        equipment_asset_registry="EquipmentAssets.ROOT_ID",
        equipment_asset_key='ResourceKey<EquipmentAsset> = ResourceKey.create(EquipmentAssets.ROOT_ID, Identifier.fromNamespaceAndPath("<namespace>", "<asset>"))',
        custom_material_imports=(
            "net.minecraft.world.item.equipment.ArmorMaterial",
            "net.minecraft.world.item.equipment.EquipmentAsset",
            "net.minecraft.world.item.equipment.EquipmentAssets",
            "net.minecraft.resources.ResourceKey",
            "net.minecraft.resources.Identifier",
        ),
    ),
}


def equipment_api_profile_for_platform(platform_id: str) -> EquipmentApiProfile:
    for profile in EQUIPMENT_API_PROFILES.values():
        if profile.platform_id == platform_id:
            return profile
    raise CapabilityModelError(f"no equipment API profile for platform: {platform_id}")


def _bounded_number(parameters: Mapping[str, Any], key: str, bounds: tuple[float, float]) -> None:
    value = parameters.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise CapabilityModelError(f"equipment {key} must be a finite number")
    if not bounds[0] <= value <= bounds[1]:
        raise CapabilityModelError(f"equipment {key} must be within {bounds[0]} and {bounds[1]}")


def validate_equipment_parameters(family: str, parameters: Mapping[str, Any]) -> None:
    """Validate the closed Tool/Weapon/Armor vocabulary for one instance."""
    if family not in EQUIPMENT_CAPABILITIES:
        raise CapabilityModelError(f"unsupported equipment family: {family}")
    api_profile = parameters.get("api_profile")
    if api_profile is not None and api_profile not in EQUIPMENT_API_PROFILES:
        raise CapabilityModelError(f"unsupported equipment api_profile: {api_profile}")
    if family == "armor":
        if parameters.get("slot") not in ARMOR_SLOTS:
            raise CapabilityModelError(f"armor slot must be one of: {', '.join(ARMOR_SLOTS)}")
        if parameters.get("material") not in ARMOR_MATERIALS:
            raise CapabilityModelError(f"armor material must be one of: {', '.join(ARMOR_MATERIALS)}")
        return
    subtypes = TOOL_SUBTYPES if family == "tool" else WEAPON_SUBTYPES
    if parameters.get("subtype") not in subtypes:
        raise CapabilityModelError(f"{family} subtype must be one of: {', '.join(subtypes)}")
    if parameters.get("material") not in TOOL_MATERIALS:
        raise CapabilityModelError(f"{family} material must be one of: {', '.join(TOOL_MATERIALS)}")
    _bounded_number(parameters, "attack_damage", ATTACK_DAMAGE_RANGE)
    _bounded_number(parameters, "attack_speed", ATTACK_SPEED_RANGE)


def equipment_family_for_definition(definition_id: str) -> str | None:
    for family, capability in EQUIPMENT_CAPABILITIES.items():
        if capability == definition_id:
            return family
    return None


__all__ = [
    "ARMOR_MATERIALS",
    "ARMOR_SLOTS",
    "EQUIPMENT_API_PROFILES",
    "EQUIPMENT_CAPABILITIES",
    "EquipmentApiProfile",
    "TOOL_MATERIALS",
    "TOOL_REFERENCE_BLOCKS",
    "TOOL_SUBTYPES",
    "WEAPON_SUBTYPES",
    "equipment_api_profile_for_platform",
    "equipment_family_for_definition",
    "validate_equipment_parameters",
]
