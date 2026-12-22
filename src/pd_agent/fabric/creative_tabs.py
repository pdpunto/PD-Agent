"""Vanilla creative inventory tabs a generated item is placed in, per platform.

Registering an item does not make it visible in the creative inventory: the
mod must add it to a tab through the Fabric API event of its platform.
"""

from __future__ import annotations

from typing import Mapping


CREATIVE_TABS = ("building_blocks", "natural_blocks", "functional", "ingredients", "tools", "combat", "food_and_drinks", "spawn_eggs")

# Tab constants per mappings family; Fabric API widens their access.
CREATIVE_TAB_CONSTANTS: Mapping[str, Mapping[str, str]] = {
    "yarn": {
        "building_blocks": "ItemGroups.BUILDING_BLOCKS",
        "natural_blocks": "ItemGroups.NATURAL",
        "functional": "ItemGroups.FUNCTIONAL",
        "ingredients": "ItemGroups.INGREDIENTS",
        "tools": "ItemGroups.TOOLS",
        "combat": "ItemGroups.COMBAT",
        "food_and_drinks": "ItemGroups.FOOD_AND_DRINK",
        "spawn_eggs": "ItemGroups.SPAWN_EGGS",
    },
    "mojang": {
        "building_blocks": "CreativeModeTabs.BUILDING_BLOCKS",
        "natural_blocks": "CreativeModeTabs.NATURAL_BLOCKS",
        "functional": "CreativeModeTabs.FUNCTIONAL_BLOCKS",
        "ingredients": "CreativeModeTabs.INGREDIENTS",
        "tools": "CreativeModeTabs.TOOLS_AND_UTILITIES",
        "combat": "CreativeModeTabs.COMBAT",
        "food_and_drinks": "CreativeModeTabs.FOOD_AND_DRINKS",
        "spawn_eggs": "CreativeModeTabs.SPAWN_EGGS",
    },
}

# Verified against fabric-item-group-api-v1 (1.21.11) and fabric-creative-tab-api-v1 (26.2).
CREATIVE_TAB_API: Mapping[str, Mapping[str, object]] = {
    "yarn": {
        "imports": ["net.fabricmc.fabric.api.itemgroup.v1.ItemGroupEvents", "net.minecraft.item.ItemGroups"],
        "add_to_tab": "ItemGroupEvents.modifyEntriesEvent(<TAB>).register(entries -> entries.add(<ITEM>));",
    },
    "mojang": {
        "imports": ["net.fabricmc.fabric.api.creativetab.v1.CreativeModeTabEvents", "net.minecraft.world.item.CreativeModeTabs"],
        "add_to_tab": "CreativeModeTabEvents.modifyOutputEvent(<TAB>).register(output -> output.accept(<ITEM>));",
    },
}

_EQUIPMENT_TABS = {"tool": "tools", "weapon": "combat", "armor": "combat"}


def default_creative_tab(equipment_family: object = None, *, food: bool = False) -> str:
    """The vanilla tab where a comparable vanilla item lives."""
    if food and equipment_family is None:
        return "food_and_drinks"
    return _EQUIPMENT_TABS.get(str(equipment_family), "ingredients")


def creative_tab_constants(tab: str) -> tuple[str, ...]:
    """Every platform's constant for one tab, for platform-neutral checks."""
    return tuple(names[tab] for names in CREATIVE_TAB_CONSTANTS.values() if tab in names)
