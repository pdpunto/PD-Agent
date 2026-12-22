"""Vertical E material data: world generation and the files copied from the model.

PD Agent writes every data file of the vanilla model (see vanilla_data); the
mod only adds each placed feature to the model's biomes through Fabric API.
This module names what the contract can predict without opening the jar.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .capabilities import CapabilityModelError
from .vanilla_data import MATERIAL_MODELS, MaterialModel, material_names


@dataclass(frozen=True, slots=True)
class MaterialWorldApiProfile:
    api_profile: str
    platform_id: str
    add_feature: str
    selectors: Mapping[str, str]
    imports: tuple[str, ...]

    def snippet(self, namespace: str, placed_feature: str, biomes: str) -> str:
        return self.add_feature.format(SELECTOR=self.selectors[biomes], namespace=namespace, feature=placed_feature)


MATERIAL_WORLD_API_PROFILES: Mapping[str, MaterialWorldApiProfile] = {
    "yarn_1_21_11": MaterialWorldApiProfile(
        api_profile="yarn_1_21_11",
        platform_id="fabric-minecraft-1.21.11",
        add_feature=(
            "BiomeModifications.addFeature({SELECTOR}, GenerationStep.Feature.UNDERGROUND_ORES, "
            'RegistryKey.of(RegistryKeys.PLACED_FEATURE, Identifier.of("{namespace}", "{feature}")));'
        ),
        selectors={"overworld": "BiomeSelectors.foundInOverworld()", "mountains": "BiomeSelectors.tag(BiomeTags.IS_MOUNTAIN)"},
        imports=(
            "net.fabricmc.fabric.api.biome.v1.BiomeModifications",
            "net.fabricmc.fabric.api.biome.v1.BiomeSelectors",
            "net.minecraft.registry.RegistryKey",
            "net.minecraft.registry.RegistryKeys",
            "net.minecraft.registry.tag.BiomeTags",
            "net.minecraft.util.Identifier",
            "net.minecraft.world.gen.GenerationStep",
        ),
    ),
    "mojang_26_2": MaterialWorldApiProfile(
        api_profile="mojang_26_2",
        platform_id="fabric-minecraft-26.2",
        add_feature=(
            "BiomeModifications.addFeature({SELECTOR}, GenerationStep.Decoration.UNDERGROUND_ORES, "
            'ResourceKey.create(Registries.PLACED_FEATURE, Identifier.fromNamespaceAndPath("{namespace}", "{feature}")));'
        ),
        selectors={"overworld": "BiomeSelectors.foundInOverworld()", "mountains": "BiomeSelectors.tag(BiomeTags.IS_MOUNTAIN)"},
        imports=(
            "net.fabricmc.fabric.api.biome.v1.BiomeModifications",
            "net.fabricmc.fabric.api.biome.v1.BiomeSelectors",
            "net.minecraft.core.registries.Registries",
            "net.minecraft.resources.Identifier",
            "net.minecraft.resources.ResourceKey",
            "net.minecraft.tags.BiomeTags",
            "net.minecraft.world.level.levelgen.GenerationStep",
        ),
    ),
}


def material_world_api_profile_for_platform(platform_id: str) -> MaterialWorldApiProfile:
    for profile in MATERIAL_WORLD_API_PROFILES.values():
        if profile.platform_id == platform_id:
            return profile
    raise CapabilityModelError(f"no material world API profile for platform: {platform_id}")


def material_model(name: str) -> MaterialModel:
    model = MATERIAL_MODELS.get(name)
    if model is None:
        raise CapabilityModelError(f"material model must be one of: {', '.join(MATERIAL_MODELS)}")
    return model


def placed_feature_ids(model: MaterialModel, material_id: str) -> tuple[str, ...]:
    return tuple(feature.replace(f"ore_{model.name}", f"ore_{material_id}", 1) for feature in model.placed_features)


def predictable_material_files(
    model: MaterialModel, namespace: str, material_id: str, equipment: tuple[str, ...] = (),
) -> dict[str, tuple[str, ...]]:
    """Data files and recipe ids every model yields, named as the renamer names them."""
    names = material_names(model, material_id)
    data = f"src/main/resources/data/{namespace}"
    ores = (names["ore"], names["deepslate_ore"])
    sources = (*ores, *((names["raw"],) if "raw" in names else ()))
    return {
        "placed_features": tuple(f"{data}/worldgen/placed_feature/{feature}.json" for feature in placed_feature_ids(model, material_id)),
        "loot_tables": tuple(f"{data}/loot_table/blocks/{block}.json" for block in ores),
        "recipe_ids": (
            *(f"{names['material']}_from_{process}_{source}" for process in ("smelting", "blasting") for source in sources),
            names["block"],
            *(f"{material_id}_{piece}" for piece in equipment),
        ),
    }


__all__ = [
    "MATERIAL_WORLD_API_PROFILES",
    "MaterialWorldApiProfile",
    "material_model",
    "material_world_api_profile_for_platform",
    "placed_feature_ids",
    "predictable_material_files",
]
