"""Vertical E material blocks: ores and storage blocks copying a vanilla block.

The block copies the vanilla block's shallow settings (hardness, resistance,
sound, map color, tool requirement) but never its loot table or name, and an
ore drops the same experience as its vanilla model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .capabilities import CapabilityModelError


MATERIAL_BLOCK_ROLES = ("ore", "storage", "plain")

# Experience dropped by each vanilla ore (min, max); ores without experience use 0.
VANILLA_ORE_EXPERIENCE: Mapping[str, tuple[int, int]] = {
    "diamond_ore": (3, 7), "deepslate_diamond_ore": (3, 7),
    "emerald_ore": (3, 7), "deepslate_emerald_ore": (3, 7),
    "lapis_ore": (2, 5), "deepslate_lapis_ore": (2, 5),
    "iron_ore": (0, 0), "deepslate_iron_ore": (0, 0),
    "gold_ore": (0, 0), "deepslate_gold_ore": (0, 0),
    "copper_ore": (0, 0), "deepslate_copper_ore": (0, 0),
}
VANILLA_STORAGE_BLOCKS = (
    "diamond_block", "emerald_block", "lapis_block",
    "iron_block", "raw_iron_block", "gold_block", "raw_gold_block", "copper_block", "raw_copper_block",
)
# Plain full-cube stone blocks a behavior block can copy: one texture on every
# face, mined with any pickaxe, no behavior of their own. PD Agent writes
# their self-drop loot table and pickaxe tag.
VANILLA_PLAIN_BLOCKS = (
    "stone", "smooth_stone", "cobblestone", "stone_bricks", "bricks",
    "polished_andesite", "polished_diorite", "polished_granite", "deepslate_tiles",
)


@dataclass(frozen=True, slots=True)
class MaterialBlockApiProfile:
    api_profile: str
    platform_id: str
    block_key: str
    ore_block: str
    storage_block: str
    block_item: str
    experience: str
    no_experience: str
    imports: tuple[str, ...]

    def snippet(self, role: str, namespace: str, block_id: str, vanilla_block: str) -> str:
        """Registration of the block and its BlockItem, ready to paste into the contract class."""
        name = block_id.upper()
        low, high = VANILLA_ORE_EXPERIENCE.get(vanilla_block, (0, 0))
        experience = self.experience.format(low=low, high=high) if high else self.no_experience
        block = (self.ore_block if role == "ore" else self.storage_block).format(
            NAME=name, VANILLA=vanilla_block.upper(), EXPERIENCE=experience,
        )
        return "\n".join((
            self.block_key.format(NAME=name, namespace=namespace, block_id=block_id),
            block,
            self.block_item.format(NAME=name, namespace=namespace, block_id=block_id),
        ))


MATERIAL_BLOCK_API_PROFILES: Mapping[str, MaterialBlockApiProfile] = {
    "yarn_1_21_11": MaterialBlockApiProfile(
        api_profile="yarn_1_21_11",
        platform_id="fabric-minecraft-1.21.11",
        block_key='public static final RegistryKey<Block> {NAME}_KEY = RegistryKey.of(RegistryKeys.BLOCK, Identifier.of("{namespace}", "{block_id}"));',
        ore_block=(
            "public static final Block {NAME} = Registry.register(Registries.BLOCK, {NAME}_KEY, "
            "new ExperienceDroppingBlock({EXPERIENCE}, AbstractBlock.Settings.copyShallow(Blocks.{VANILLA}).registryKey({NAME}_KEY)));"
        ),
        storage_block=(
            "public static final Block {NAME} = Registry.register(Registries.BLOCK, {NAME}_KEY, "
            "new Block(AbstractBlock.Settings.copyShallow(Blocks.{VANILLA}).registryKey({NAME}_KEY)));"
        ),
        block_item=(
            'public static final RegistryKey<Item> {NAME}_ITEM_KEY = RegistryKey.of(RegistryKeys.ITEM, Identifier.of("{namespace}", "{block_id}"));\n'
            "public static final Item {NAME}_ITEM = Registry.register(Registries.ITEM, {NAME}_ITEM_KEY, "
            "new BlockItem({NAME}, new Item.Settings().useBlockPrefixedTranslationKey().registryKey({NAME}_ITEM_KEY)));"
        ),
        experience="UniformIntProvider.create({low}, {high})",
        no_experience="ConstantIntProvider.create(0)",
        imports=(
            "net.minecraft.block.AbstractBlock",
            "net.minecraft.block.Block",
            "net.minecraft.block.Blocks",
            "net.minecraft.block.ExperienceDroppingBlock",
            "net.minecraft.item.BlockItem",
            "net.minecraft.item.Item",
            "net.minecraft.registry.Registries",
            "net.minecraft.registry.Registry",
            "net.minecraft.registry.RegistryKey",
            "net.minecraft.registry.RegistryKeys",
            "net.minecraft.util.Identifier",
            "net.minecraft.util.math.intprovider.ConstantIntProvider",
            "net.minecraft.util.math.intprovider.UniformIntProvider",
        ),
    ),
    "mojang_26_2": MaterialBlockApiProfile(
        api_profile="mojang_26_2",
        platform_id="fabric-minecraft-26.2",
        block_key='public static final ResourceKey<Block> {NAME}_KEY = ResourceKey.create(Registries.BLOCK, Identifier.fromNamespaceAndPath("{namespace}", "{block_id}"));',
        ore_block=(
            "public static final Block {NAME} = Registry.register(BuiltInRegistries.BLOCK, {NAME}_KEY, "
            "new DropExperienceBlock({EXPERIENCE}, BlockBehaviour.Properties.ofLegacyCopy(Blocks.{VANILLA}).setId({NAME}_KEY)));"
        ),
        storage_block=(
            "public static final Block {NAME} = Registry.register(BuiltInRegistries.BLOCK, {NAME}_KEY, "
            "new Block(BlockBehaviour.Properties.ofLegacyCopy(Blocks.{VANILLA}).setId({NAME}_KEY)));"
        ),
        block_item=(
            'public static final ResourceKey<Item> {NAME}_ITEM_KEY = ResourceKey.create(Registries.ITEM, Identifier.fromNamespaceAndPath("{namespace}", "{block_id}"));\n'
            "public static final Item {NAME}_ITEM = Registry.register(BuiltInRegistries.ITEM, {NAME}_ITEM_KEY, "
            "new BlockItem({NAME}, new Item.Properties().useBlockDescriptionPrefix().setId({NAME}_ITEM_KEY)));"
        ),
        experience="UniformInt.of({low}, {high})",
        no_experience="ConstantInt.of(0)",
        imports=(
            "net.minecraft.core.Registry",
            "net.minecraft.core.registries.BuiltInRegistries",
            "net.minecraft.core.registries.Registries",
            "net.minecraft.resources.Identifier",
            "net.minecraft.resources.ResourceKey",
            "net.minecraft.util.valueproviders.ConstantInt",
            "net.minecraft.util.valueproviders.UniformInt",
            "net.minecraft.world.item.BlockItem",
            "net.minecraft.world.item.Item",
            "net.minecraft.world.level.block.Block",
            "net.minecraft.world.level.block.Blocks",
            "net.minecraft.world.level.block.DropExperienceBlock",
            "net.minecraft.world.level.block.state.BlockBehaviour",
        ),
    ),
}


def material_block_api_profile_for_platform(platform_id: str) -> MaterialBlockApiProfile:
    for profile in MATERIAL_BLOCK_API_PROFILES.values():
        if profile.platform_id == platform_id:
            return profile
    raise CapabilityModelError(f"no material block API profile for platform: {platform_id}")


def material_block_role(vanilla_block: str) -> str:
    """Ore or storage, from the vanilla block the new block copies."""
    if vanilla_block in VANILLA_ORE_EXPERIENCE:
        return "ore"
    if vanilla_block in VANILLA_STORAGE_BLOCKS:
        return "storage"
    if vanilla_block in VANILLA_PLAIN_BLOCKS:
        return "plain"
    raise CapabilityModelError(
        "vanilla block must be a supported ore, storage or plain block: "
        + ", ".join((*VANILLA_ORE_EXPERIENCE, *VANILLA_STORAGE_BLOCKS, *VANILLA_PLAIN_BLOCKS))
    )


__all__ = [
    "MATERIAL_BLOCK_API_PROFILES",
    "MATERIAL_BLOCK_ROLES",
    "MaterialBlockApiProfile",
    "VANILLA_ORE_EXPERIENCE",
    "VANILLA_PLAIN_BLOCKS",
    "VANILLA_STORAGE_BLOCKS",
    "material_block_api_profile_for_platform",
    "material_block_role",
]
