"""Small declarative M3 capability registry."""

from __future__ import annotations

from collections.abc import Iterable
from types import MappingProxyType
from typing import Any

from .capabilities import CapabilityDefinition, CapabilityModelError
from .creative_tabs import CREATIVE_TABS


class DuplicateCapabilityError(CapabilityModelError):
    """Raised when a definition ID is registered more than once."""


class UnsupportedCapabilityError(CapabilityModelError):
    """Raised when a definition ID is not present in the registry."""


class CapabilityRegistry:
    """Deterministic data registry, frozen before it is used by a planner."""

    def __init__(self, definitions: Iterable[CapabilityDefinition] = ()) -> None:
        values: dict[str, CapabilityDefinition] = {}
        for definition in definitions:
            if definition.definition_id in values:
                raise DuplicateCapabilityError(f"duplicate capability definition: {definition.definition_id}")
            values[definition.definition_id] = definition
        self._definitions = values
        self._frozen = False

    def register(self, definition: CapabilityDefinition) -> "CapabilityRegistry":
        if self._frozen:
            raise CapabilityModelError("capability registry is frozen")
        if not isinstance(definition, CapabilityDefinition):
            raise CapabilityModelError("registry accepts CapabilityDefinition values only")
        if definition.definition_id in self._definitions:
            raise DuplicateCapabilityError(f"duplicate capability definition: {definition.definition_id}")
        self._definitions[definition.definition_id] = definition
        return self

    def freeze(self) -> "CapabilityRegistry":
        self._definitions = dict(self._definitions)
        self._frozen = True
        return self

    def get(self, definition_id: str) -> CapabilityDefinition:
        try:
            return self._definitions[definition_id]
        except KeyError as exc:
            raise UnsupportedCapabilityError(f"unsupported capability: {definition_id}") from exc

    lookup = get

    @property
    def definition_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._definitions))

    def definitions(self) -> tuple[CapabilityDefinition, ...]:
        return tuple(self._definitions[key] for key in self.definition_ids)

    def snapshot(self) -> MappingProxyType[str, CapabilityDefinition]:
        return MappingProxyType(dict(self._definitions))


def _definition(
    definition_id: str,
    *,
    parameter_schema: dict[str, Any],
    prerequisites: tuple[dict[str, Any], ...] = (),
    requirements: tuple[dict[str, Any], ...] = (),
    validations: tuple[dict[str, Any], ...] = (),
    mutation_expectations: tuple[dict[str, Any], ...] = (),
) -> CapabilityDefinition:
    return CapabilityDefinition(
        definition_id=definition_id,
        parameter_schema=parameter_schema,
        prerequisites=prerequisites,
        requirements=requirements,
        validations=validations,
        mutation_expectations=mutation_expectations,
    )


BLOCK_DEFINITION = _definition(
    "fabric.block",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "block_id": {"type": "string", "format": "identifier", "required": False},
        "name": {"type": "string", "format": "identifier", "required": False},
        "display_name": {"type": "string", "required": False},
        "source_path": {"type": "string", "required": False},
        "runtime_spec": {"type": "object", "required": False},
    },
    requirements=(
        {"key": "source", "description": "a relevant source change is present for the block"},
        {"key": "block-registration", "description": "the block runtime declaration is present"},
    ),
    validations=(
        {"key": "build", "kind": "build", "requirement_keys": ("source",)},
        {"key": "runtime", "kind": "minecraft", "requirement_keys": ("block-registration",), "required_parameter": "runtime_spec", "spec": {"$parameter": "runtime_spec"}},
    ),
    mutation_expectations=({"key": "source", "role": "source", "path_parameter": "source_path"},),
)
BLOCK_ITEM_DEFINITION = _definition(
    "fabric.block_item",
    parameter_schema={
        "block_instance_id": {"type": "string"},
        "namespace": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier", "required": False},
        "display_name": {"type": "string", "required": False},
        "source_path": {"type": "string", "required": False},
        "artifact_spec": {"type": "object", "required": False},
        "mutation_paths": {"type": "array", "required": False},
    },
    prerequisites=({"capability": "fabric.block", "reference": "block_instance_id"},),
    requirements=(
        {"key": "item-source", "description": "the BlockItem source declaration is present"},
        {"key": "block-item-association", "description": "the BlockItem association is declared"},
        {"key": "artifact", "description": "the produced artifact contains the declared resources"},
    ),
    validations=(
        {
            "key": "artifact",
            "kind": "artifact",
            "requirement_keys": ("item-source", "block-item-association", "artifact"),
            "required_parameter": "artifact_spec",
            "spec": {"$parameter": "artifact_spec"},
        },
    ),
    mutation_expectations=(
        {"key": "source", "role": "source", "path_parameter": "source_path"},
        {"key": "resource", "role": "resource", "paths_parameter": "mutation_paths"},
    ),
)
BLOCK_ASSETS_DEFINITION = _definition(
    "fabric.block_assets",
    parameter_schema={
        "block_instance_id": {"type": "string"},
        "block_item_instance_id": {"type": "string"},
        "namespace": {"type": "string", "format": "identifier"},
        "block_id": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier"},
        "display_name": {"type": "string", "required": False},
        "texture_strategy": {"type": "string", "enum": ("REUSE", "DERIVE", "GENERATE")},
        "texture_reference": {"type": "string", "required": False},
        "texture_path": {"type": "string", "required": False},
        "resource_paths": {"type": "object"},
        "mutation_paths": {"type": "array", "required": False},
    },
    prerequisites=(
        {"capability": "fabric.block", "reference": "block_instance_id"},
        {"capability": "fabric.block_item", "reference": "block_item_instance_id"},
    ),
    requirements=(
        {"key": "blockstate", "description": "the blockstate resource is present"},
        {"key": "block-model", "description": "the block model resource is present"},
        {"key": "item-model", "description": "the item model resource is present"},
        {"key": "lang", "description": "the language resource is present", "required": False},
        {"key": "texture-reference", "description": "the texture strategy is declared"},
    ),
    validations=({
        "key": "artifact", "kind": "artifact", "requirement_keys": ("blockstate", "block-model", "item-model", "lang", "texture-reference"),
        "spec": {
            "profile": "vertical_a_resources_v1",
            "namespace": {"$parameter": "namespace"},
            "block_id": {"$parameter": "block_id"},
            "item_id": {"$parameter": "item_id"},
            "texture_strategy": {"$parameter": "texture_strategy"},
            "texture_reference": {"$parameter": "texture_reference"},
            "texture_path": {"$parameter": "texture_path"},
            "resource_paths": {"$parameter": "resource_paths"},
        },
    },),
    mutation_expectations=({"key": "resource", "role": "resource", "paths_parameter": "mutation_paths"},),
)
ITEM_DEFINITION = _definition(
    "fabric.item",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier"},
        "display_name": {"type": "string", "required": False},
        "settings": {"type": "object", "required": False},
        "creative_tab": {"type": "string", "enum": CREATIVE_TABS, "required": False},
        "source_path": {"type": "string", "required": False},
        "resource_paths": {"type": "object", "required": False},
    },
    requirements=({"key": "item-source", "description": "the standalone Item source declaration is present"},),
    validations=({
        "key": "build", "kind": "build", "requirement_keys": ("item-source",),
        "required_parameter": "source_path",
        "spec": {
            "profile": "vertical_b_resources_v1",
            "namespace": {"$parameter": "namespace"},
            "item_id": {"$parameter": "item_id"},
            "display_name": {"$parameter": "display_name"},
            "settings": {"$parameter": "settings"},
            "creative_tab": {"$parameter": "creative_tab"},
            "source_path": {"$parameter": "source_path"},
        },
    },),
    mutation_expectations=({"key": "source", "role": "source", "path_parameter": "source_path"},),
)
ITEM_ASSETS_DEFINITION = _definition(
    "fabric.item_assets",
    parameter_schema={
        "item_instance_id": {"type": "string", "required": False},
        "namespace": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier"},
        "display_name": {"type": "string", "required": False},
        "texture_strategy": {"type": "string", "enum": ("REUSE", "DERIVE", "GENERATE")},
        "texture_reference": {"type": "string", "required": False},
        "texture_path": {"type": "string", "required": False},
        "texture_source": {"type": "string", "required": False},
        "tint": {"type": "string", "required": False},
        "resource_paths": {"type": "object"},
        "mutation_paths": {"type": "array", "required": False},
    },
    prerequisites=({"capability": "fabric.item", "reference": "item_instance_id", "required_parameter": "item_instance_id"},),
    requirements=(
        {"key": "item-model", "description": "the standalone item model resource is present"},
        {"key": "lang", "description": "the item language resource is present"},
        {"key": "texture", "description": "the item texture strategy is declared"},
    ),
    validations=({
        "key": "artifact", "kind": "artifact", "requirement_keys": ("item-model", "lang", "texture"),
        "spec": {
            "profile": "vertical_b_resources_v1",
            "namespace": {"$parameter": "namespace"},
            "item_id": {"$parameter": "item_id"},
            "display_name": {"$parameter": "display_name"},
            "texture_strategy": {"$parameter": "texture_strategy"},
            "texture_reference": {"$parameter": "texture_reference"},
            "texture_path": {"$parameter": "texture_path"},
            "texture_source": {"$parameter": "texture_source"},
            "tint": {"$parameter": "tint"},
            "resource_paths": {"$parameter": "resource_paths"},
        },
    },),
    mutation_expectations=({"key": "resource", "role": "resource", "paths_parameter": "mutation_paths"},),
)
RECIPE_DEFINITION = _definition(
    "fabric.recipe",
    parameter_schema={
        "output_instance_id": {"type": "string", "required": False},
        "output_capability_id": {"type": "string", "format": "identifier", "required": False},
        "namespace": {"type": "string", "format": "identifier", "required": False},
        "recipe_id": {"type": "string", "format": "identifier", "required": False},
        "recipe_type": {"type": "string", "format": "identifier", "required": False},
        "ingredients": {"type": "array"},
        "result_item_id": {"type": "string", "format": "identifier", "required": False},
        "result_count": {"type": "integer", "required": False, "minimum": 1},
        "resource_path": {"type": "string", "required": False},
    },
    prerequisites=({"capability": "fabric.block_item", "reference": "output_instance_id", "required_parameter": "output_instance_id"},),
    requirements=({"key": "recipe-resource", "description": "the recipe resource is declared"},),
    validations=(
        {
            "key": "artifact", "kind": "artifact", "requirement_keys": ("recipe-resource",),
            "required_parameter": "resource_path",
            "spec": {
                "profile": "vertical_a_resources_v1",
                "namespace": {"$parameter": "namespace"},
                "block_id": {"$parameter": "result_item_id"},
                "item_id": {"$parameter": "result_item_id"},
                "recipe_id": {"$parameter": "recipe_id"},
                "recipe_type": {"$parameter": "recipe_type"},
                "ingredients": {"$parameter": "ingredients"},
                "result_count": {"$parameter": "result_count"},
                "resource_paths": {"recipe": {"$parameter": "resource_path"}},
            },
        },
    ),
)

MATERIAL_BLOCK_DEFINITION = _definition(
    "fabric.material_block",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "block_id": {"type": "string", "format": "identifier"},
        "display_name": {"type": "string", "required": False},
        "role": {"type": "string", "enum": ("ore", "storage", "plain")},
        "vanilla_block": {"type": "string", "format": "identifier"},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
        "creative_tab": {"type": "string", "enum": CREATIVE_TABS, "required": False},
        "texture_strategy": {"type": "string", "enum": ("REUSE", "DERIVE")},
        "texture_reference": {"type": "string"},
        "texture_source": {"type": "string", "required": False},
        "texture_path": {"type": "string", "required": False},
        "tint": {"type": "string", "required": False},
        "resource_paths": {"type": "object"},
        "mutation_paths": {"type": "array", "required": False},
        # Plain blocks: self-drop loot table and pickaxe tag written by PD Agent.
        "data_files": {"type": "array", "required": False},
    },
    requirements=(
        {"key": "block-source", "description": "the material block and its BlockItem are registered"},
        {"key": "block-assets", "description": "the blockstate, block model, item definition and language entry are present"},
    ),
    validations=({
        "key": "build", "kind": "build", "requirement_keys": ("block-source", "block-assets"),
        "spec": {
            "profile": "vertical_e_block_v1",
            **{key: {"$parameter": key} for key in (
                "namespace", "block_id", "display_name", "role", "vanilla_block", "api_profile", "source_path",
                "creative_tab", "texture_strategy", "texture_reference", "texture_source", "texture_path", "tint",
                "resource_paths", "data_files",
            )},
        },
    },),
    mutation_expectations=(
        {"key": "source", "role": "source", "path_parameter": "source_path"},
        {"key": "resource", "role": "resource", "paths_parameter": "mutation_paths"},
    ),
)


MATERIAL_DATA_DEFINITION = _definition(
    "fabric.material_data",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "material_id": {"type": "string", "format": "identifier"},
        "model": {"type": "string", "enum": ("diamond", "emerald", "lapis", "iron", "gold", "copper")},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
        "biomes": {"type": "string", "enum": ("overworld", "mountains")},
        "placed_features": {"type": "array"},
        "data_files": {"type": "array"},
        "recipe_ids": {"type": "array"},
        "equipment": {"type": "array", "required": False},
        "material_decision": {"type": "object", "required": False},
        "translations": {"type": "array", "required": False},
    },
    requirements=(
        {"key": "world-generation", "description": "every placed feature of the model is added to the model's biomes"},
        {"key": "material-data", "description": "the data files copied from the vanilla model are present"},
    ),
    validations=({
        "key": "build", "kind": "build", "requirement_keys": ("world-generation", "material-data"),
        "spec": {
            "profile": "vertical_e_data_v1",
            **{key: {"$parameter": key} for key in (
                "namespace", "material_id", "model", "api_profile", "source_path", "biomes",
                "placed_features", "data_files", "recipe_ids", "equipment", "material_decision", "translations",
            )},
        },
    },),
    mutation_expectations=({"key": "source", "role": "source", "path_parameter": "source_path"},),
)


def _equipment_definition(family: str, semantic_parameters: dict[str, Any]) -> CapabilityDefinition:
    """Vertical C semantics composed over one authoritative fabric.item."""
    shared_schema = {
        "item_instance_id": {"type": "string", "required": False},
        "namespace": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier"},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
    }
    spec = {
        "profile": "vertical_c_equipment_v1",
        "family": family,
        **{key: {"$parameter": key} for key in ("namespace", "item_id", "api_profile", "source_path", *semantic_parameters)},
    }
    return _definition(
        f"fabric.{family}",
        parameter_schema={**shared_schema, **semantic_parameters},
        prerequisites=({"capability": "fabric.item", "reference": "item_instance_id", "required_parameter": "item_instance_id"},),
        requirements=({"key": f"{family}-semantics", "description": f"the item declares bounded {family} semantics"},),
        validations=({"key": "build", "kind": "build", "requirement_keys": (f"{family}-semantics",), "spec": spec},),
    )


_ATTACK_PARAMETERS = {
    "attack_damage": {"type": "number"},
    "attack_speed": {"type": "number"},
}
TOOL_DEFINITION = _equipment_definition("tool", {
    "subtype": {"type": "string", "enum": ("pickaxe", "axe", "shovel", "hoe")},
    "material": {"type": "string"},
    **_ATTACK_PARAMETERS,
})
WEAPON_DEFINITION = _equipment_definition("weapon", {
    "subtype": {"type": "string", "enum": ("sword",)},
    "material": {"type": "string"},
    **_ATTACK_PARAMETERS,
})
ARMOR_DEFINITION = _equipment_definition("armor", {
    "slot": {"type": "string", "enum": ("helmet", "chestplate", "leggings", "boots")},
    "material": {"type": "string"},
    # A tinted armor piece gets its own look: an equipment asset and worn textures.
    "equipment_asset": {"type": "object", "required": False},
    "equipment_texture": {"type": "object", "required": False},
    "equipment_leggings_texture": {"type": "object", "required": False},
})

_ENTITY_SPEC_PARAMETERS = (
    "namespace", "entity_id", "display_name", "base", "attributes", "drops", "spawn_egg_item_id", "natural_spawn",
    "source_path", "client_source_path", "loot_table_path", "api_profile",
    "texture_strategy", "texture_source", "tint", "texture_reference", "texture_path", "spawn_egg_texture",
)
ENTITY_DEFINITION = _definition(
    "fabric.entity",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "entity_id": {"type": "string", "format": "identifier"},
        "display_name": {"type": "string", "required": False},
        "base": {"type": "string", "enum": ("zombie", "spider", "pig", "cow")},
        "attributes": {"type": "object"},
        "drops": {"type": "array", "required": False},
        "spawn_egg_item_id": {"type": "string", "format": "identifier", "required": False},
        "natural_spawn": {"type": "object", "required": False},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
        "client_source_path": {"type": "string"},
        "loot_table_path": {"type": "string", "required": False},
        "texture_strategy": {"type": "string", "enum": ("DERIVE",), "required": False},
        "texture_source": {"type": "string", "required": False},
        "tint": {"type": "string", "required": False},
        "texture_reference": {"type": "string", "required": False},
        "texture_path": {"type": "string", "required": False},
        "spawn_egg_texture": {"type": "object", "required": False},
        "mutation_paths": {"type": "array"},
    },
    requirements=(
        {"key": "entity-registration", "description": "the entity type is registered with its vanilla base and attributes"},
        {"key": "entity-rendering", "description": "a client entrypoint registers the vanilla base renderer"},
        {"key": "entity-resources", "description": "language entry, loot table and spawn egg resources are present"},
    ),
    validations=({
        "key": "build", "kind": "build",
        "requirement_keys": ("entity-registration", "entity-rendering", "entity-resources"),
        "spec": {"profile": "vertical_d_entity_v1", **{key: {"$parameter": key} for key in _ENTITY_SPEC_PARAMETERS}},
    },),
    mutation_expectations=(
        {"key": "source", "role": "source", "path_parameter": "source_path"},
        {"key": "client-source", "role": "source", "path_parameter": "client_source_path"},
        {"key": "resource", "role": "resource", "paths_parameter": "mutation_paths"},
    ),
)

_BEHAVIOR_SPEC_PARAMETERS = (
    "namespace", "owner", "owner_id", "behaviors", "use_cooldown_seconds", "api_profile", "source_path", "decisions",
)
BEHAVIOR_DEFINITION = _definition(
    "fabric.behavior",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "owner": {"type": "string", "enum": ("item", "block")},
        "owner_id": {"type": "string", "format": "identifier"},
        "behaviors": {"type": "array"},
        "use_cooldown_seconds": {"type": "number", "required": False},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
        "decisions": {"type": "array", "required": False},
    },
    requirements=(
        {"key": "behavior-source", "description": "the item or block class runs each declared behavior on its trigger"},
    ),
    validations=({
        "key": "build", "kind": "build", "requirement_keys": ("behavior-source",),
        "spec": {"profile": "vertical_g_behavior_v1", **{key: {"$parameter": key} for key in _BEHAVIOR_SPEC_PARAMETERS}},
    },),
    mutation_expectations=({"key": "source", "role": "source", "path_parameter": "source_path"},),
)

_FOOD_SPEC_PARAMETERS = (
    "namespace", "item_id", "model", "nutrition", "saturation", "saturation_modifier", "always_edible",
    "eat_seconds", "effects", "api_profile", "source_path", "decisions",
)
FOOD_DEFINITION = _definition(
    "fabric.food",
    parameter_schema={
        "namespace": {"type": "string", "format": "identifier"},
        "item_id": {"type": "string", "format": "identifier"},
        "model": {"type": "string"},
        "nutrition": {"type": "integer", "minimum": 1},
        "saturation": {"type": "number"},
        "saturation_modifier": {"type": "number"},
        "always_edible": {"type": "boolean"},
        "eat_seconds": {"type": "number"},
        "effects": {"type": "array"},
        "api_profile": {"type": "string", "enum": ("yarn_1_21_11", "mojang_26_2")},
        "source_path": {"type": "string"},
        "decisions": {"type": "array", "required": False},
    },
    requirements=(
        {"key": "food-components", "description": "the item declares the food and consumable components of its vanilla model"},
    ),
    validations=({
        "key": "build", "kind": "build", "requirement_keys": ("food-components",),
        "spec": {"profile": "vertical_g_food_v1", **{key: {"$parameter": key} for key in _FOOD_SPEC_PARAMETERS}},
    },),
    mutation_expectations=({"key": "source", "role": "source", "path_parameter": "source_path"},),
)

FOUNDATION_DEFINITIONS = (
    BLOCK_DEFINITION, BLOCK_ITEM_DEFINITION, BLOCK_ASSETS_DEFINITION, RECIPE_DEFINITION,
    ITEM_DEFINITION, ITEM_ASSETS_DEFINITION, TOOL_DEFINITION, WEAPON_DEFINITION, ARMOR_DEFINITION,
    ENTITY_DEFINITION, MATERIAL_BLOCK_DEFINITION, MATERIAL_DATA_DEFINITION, BEHAVIOR_DEFINITION, FOOD_DEFINITION,
)


def foundation_capability_registry() -> CapabilityRegistry:
    """Return a fresh frozen registry containing the bounded M3 foundation kinds."""
    return CapabilityRegistry(FOUNDATION_DEFINITIONS).freeze()


__all__ = [
    "ARMOR_DEFINITION",
    "BEHAVIOR_DEFINITION",
    "FOOD_DEFINITION",
    "ENTITY_DEFINITION",
    "MATERIAL_BLOCK_DEFINITION",
    "MATERIAL_DATA_DEFINITION",
    "TOOL_DEFINITION",
    "WEAPON_DEFINITION",
    "BLOCK_ASSETS_DEFINITION",
    "BLOCK_DEFINITION",
    "BLOCK_ITEM_DEFINITION",
    "ITEM_ASSETS_DEFINITION",
    "ITEM_DEFINITION",
    "CapabilityRegistry",
    "DuplicateCapabilityError",
    "FOUNDATION_DEFINITIONS",
    "RECIPE_DEFINITION",
    "UnsupportedCapabilityError",
    "foundation_capability_registry",
]
