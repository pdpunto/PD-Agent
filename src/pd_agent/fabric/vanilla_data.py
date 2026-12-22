"""Copy a vanilla material's data files to a new material (Vertical E).

A new material follows one vanilla model: its ore spawns, drops and smelts
exactly like the model because PD Agent reads the model's data files from the
Minecraft jar and renames every identifier of the model to the new material.
Nothing about world generation, loot or smelting is invented.
"""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping


class VanillaDataError(ValueError):
    """A model file is missing from the jar or a request is out of bounds."""


@dataclass(frozen=True, slots=True)
class MaterialModel:
    """One vanilla material a new material copies."""

    name: str
    kind: str  # gem or metal
    roles: Mapping[str, str]  # role -> vanilla item/block path
    placed_features: tuple[str, ...]
    biomes: str  # overworld or mountains
    tool_tier: str  # stone, iron or diamond: the pickaxe needed


MATERIAL_ROLES_BY_KIND: Mapping[str, tuple[str, ...]] = {
    "gem": ("material", "ore", "deepslate_ore", "block"),
    "metal": ("material", "raw", "nugget", "ore", "deepslate_ore", "block", "raw_block"),
}

MATERIAL_MODELS: Mapping[str, MaterialModel] = {
    "diamond": MaterialModel(
        "diamond", "gem",
        {"material": "diamond", "ore": "diamond_ore", "deepslate_ore": "deepslate_diamond_ore", "block": "diamond_block"},
        ("ore_diamond", "ore_diamond_medium", "ore_diamond_large", "ore_diamond_buried"), "overworld", "iron",
    ),
    "emerald": MaterialModel(
        "emerald", "gem",
        {"material": "emerald", "ore": "emerald_ore", "deepslate_ore": "deepslate_emerald_ore", "block": "emerald_block"},
        ("ore_emerald",), "mountains", "iron",
    ),
    "lapis": MaterialModel(
        "lapis", "gem",
        {"material": "lapis_lazuli", "ore": "lapis_ore", "deepslate_ore": "deepslate_lapis_ore", "block": "lapis_block"},
        ("ore_lapis", "ore_lapis_buried"), "overworld", "stone",
    ),
    "iron": MaterialModel(
        "iron", "metal",
        {
            "material": "iron_ingot", "raw": "raw_iron", "nugget": "iron_nugget", "ore": "iron_ore",
            "deepslate_ore": "deepslate_iron_ore", "block": "iron_block", "raw_block": "raw_iron_block",
        },
        ("ore_iron_upper", "ore_iron_middle", "ore_iron_small"), "overworld", "stone",
    ),
    "gold": MaterialModel(
        "gold", "metal",
        {
            "material": "gold_ingot", "raw": "raw_gold", "nugget": "gold_nugget", "ore": "gold_ore",
            "deepslate_ore": "deepslate_gold_ore", "block": "gold_block", "raw_block": "raw_gold_block",
        },
        ("ore_gold", "ore_gold_lower"), "overworld", "iron",
    ),
    "copper": MaterialModel(
        "copper", "metal",
        {
            "material": "copper_ingot", "raw": "raw_copper", "nugget": "copper_nugget", "ore": "copper_ore",
            "deepslate_ore": "deepslate_copper_ore", "block": "copper_block", "raw_block": "raw_copper_block",
        },
        ("ore_copper", "ore_copper_large"), "overworld", "stone",
    ),
}
DEFAULT_MODELS: Mapping[str, str] = {"gem": "diamond", "metal": "iron"}

# Equipment pieces a material gets, in vanilla order; every vanilla tier has all of them.
TOOL_PIECES = ("pickaxe", "axe", "shovel", "hoe")
WEAPON_PIECES = ("sword",)
ARMOR_PIECES = ("helmet", "chestplate", "leggings", "boots")
EQUIPMENT_PIECES = (*TOOL_PIECES, *WEAPON_PIECES, *ARMOR_PIECES)
# Vanilla material item of each equipment tier (the X in its recipes).
_EQUIPMENT_MATERIAL_ITEMS = {"diamond": "diamond", "iron": "iron_ingot", "gold": "gold_ingot", "copper": "copper_ingot"}


def equipment_base(model: MaterialModel) -> str:
    """Vanilla equipment tier a material copies: gems are diamond-like, metals their own."""
    return model.name if model.name in _EQUIPMENT_MATERIAL_ITEMS else "diamond"


def vanilla_equipment_piece(base: str, piece: str) -> str:
    """Vanilla item path of one piece: diamond_pickaxe, golden_helmet..."""
    return f"{'golden' if base == 'gold' else base}_{piece}"

# Vanilla tags that give a block or item its gameplay role; other tags
# (piglin behavior, decorations...) stay vanilla-only.
_BLOCK_TAGS = ("mineable/pickaxe", "needs_stone_tool", "needs_iron_tool", "needs_diamond_tool", "beacon_base_blocks")
_ITEM_TAGS = ("beacon_payment_items",)
_IDENTIFIER = re.compile(r"^[a-z0-9_]+$")


def material_names(model: MaterialModel, material_id: str) -> dict[str, str]:
    """Role -> new item/block path, vanilla style (sapphire_ore, raw_x, x_ingot...)."""
    if not _IDENTIFIER.fullmatch(material_id):
        raise VanillaDataError(f"material id must be a lowercase identifier: {material_id!r}")
    base = material_id
    if model.kind == "gem":
        names = {"material": base, "ore": f"{base}_ore", "deepslate_ore": f"deepslate_{base}_ore", "block": f"{base}_block"}
    else:
        names = {
            "material": f"{base}_ingot", "raw": f"raw_{base}", "nugget": f"{base}_nugget", "ore": f"{base}_ore",
            "deepslate_ore": f"deepslate_{base}_ore", "block": f"{base}_block", "raw_block": f"raw_{base}_block",
        }
    return {role: names[role] for role in model.roles}


@dataclass(frozen=True, slots=True)
class VanillaDataFile:
    """One renamed data file PD Agent writes into the mod."""

    source: str  # path inside the Minecraft jar
    target: str  # path inside the project, under src/main/resources
    content: Any


class _Renamer:
    """Rename whole identifiers of the model; tags and other vanilla ids stay."""

    def __init__(self, model: MaterialModel, namespace: str, material_id: str) -> None:
        names = material_names(model, material_id)
        self.paths = {model.roles[role]: names[role] for role in model.roles}
        features = {feature: feature.replace(f"ore_{model.name}", f"ore_{material_id}", 1) for feature in model.placed_features}
        self.ids = {f"minecraft:{old}": f"{namespace}:{new}" for old, new in self.paths.items()}
        self.ids.update({f"minecraft:blocks/{old}": f"{namespace}:blocks/{new}" for old, new in self.paths.items()})
        self.features = features
        self.namespace = namespace
        # Longest vanilla names first so deepslate_diamond_ore wins over diamond.
        self._file_pattern = re.compile(
            r"(?<![a-z])(" + "|".join(re.escape(name) for name in sorted(self.paths, key=len, reverse=True)) + r")(?![a-z])"
        )

    def mentions_model(self, name: str) -> bool:
        return bool(self._file_pattern.search(name))

    def file_name(self, name: str) -> str:
        return self._file_pattern.sub(lambda match: self.paths[match.group(1)], name)

    def value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.ids.get(value, value)
        if isinstance(value, list):
            return [self.value(item) for item in value]
        if isinstance(value, Mapping):
            return {key: self.value(item) for key, item in value.items() if key != "group"}
        return value

    def references_only_model(self, value: Any) -> bool:
        """Every vanilla item/block id in a recipe belongs to the model."""
        found = [item for item in _strings(value) if item.startswith("minecraft:") and item != value.get("type")]
        found = [item for item in found if not item.startswith(("minecraft:crafting", "minecraft:smelting", "minecraft:blasting"))]
        return bool(found) and all(item in self.ids for item in found)


def _strings(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if key not in {"category", "group"}:
                yield from _strings(item)


def _read_json(archive: zipfile.ZipFile, entry: str) -> Any:
    try:
        return json.loads(archive.read(entry).decode("utf-8"))
    except KeyError:
        raise VanillaDataError(f"vanilla data file is missing from the jar: {entry}") from None


def _open_data_jar(jars: Iterable[Path]) -> zipfile.ZipFile:
    for jar in jars:
        try:
            archive = zipfile.ZipFile(jar)
        except (OSError, zipfile.BadZipFile):
            continue
        if "data/minecraft/worldgen/placed_feature/ore_diamond.json" in archive.namelist():
            return archive
        archive.close()
    raise VanillaDataError("no Minecraft jar with vanilla data files was found")


def vanilla_material_data(
    model_name: str, namespace: str, material_id: str, jars: Iterable[Path], equipment: Iterable[str] = (),
) -> tuple[VanillaDataFile, ...]:
    """Every model data file renamed to the new material: worldgen, loot, recipes, tags.

    `equipment` names the pieces (pickaxe, helmet...) whose vanilla recipe is
    copied with the new material in place of the tier's material.
    """
    model = MATERIAL_MODELS.get(model_name)
    if model is None:
        raise VanillaDataError(f"material model must be one of: {', '.join(MATERIAL_MODELS)}")
    if not _IDENTIFIER.fullmatch(namespace):
        raise VanillaDataError(f"namespace must be a lowercase identifier: {namespace!r}")
    renamer = _Renamer(model, namespace, material_id)
    data = f"src/main/resources/data/{namespace}"
    files: list[VanillaDataFile] = []
    with _open_data_jar(jars) as archive:
        names = set(archive.namelist())
        configured: list[str] = []
        for placed in model.placed_features:
            source = f"data/minecraft/worldgen/placed_feature/{placed}.json"
            content = _read_json(archive, source)
            feature = str(content.get("feature", ""))
            configured_name = feature.removeprefix("minecraft:")
            if configured_name not in configured:
                configured.append(configured_name)
            content = {**renamer.value(content), "feature": f"{namespace}:{_rename_feature(configured_name, model, material_id)}"}
            files.append(VanillaDataFile(source, f"{data}/worldgen/placed_feature/{renamer.features[placed]}.json", content))
        for configured_name in configured:
            source = f"data/minecraft/worldgen/configured_feature/{configured_name}.json"
            files.append(VanillaDataFile(
                source,
                f"{data}/worldgen/configured_feature/{_rename_feature(configured_name, model, material_id)}.json",
                renamer.value(_read_json(archive, source)),
            ))
        for role in ("ore", "deepslate_ore", "block", "raw_block"):
            if role in model.roles:
                source = f"data/minecraft/loot_table/blocks/{model.roles[role]}.json"
                files.append(VanillaDataFile(
                    source, f"{data}/loot_table/blocks/{renamer.paths[model.roles[role]]}.json",
                    renamer.value(_read_json(archive, source)),
                ))
        for entry in sorted(name for name in names if name.startswith("data/minecraft/recipe/") and name.endswith(".json")):
            stem = entry.removeprefix("data/minecraft/recipe/").removesuffix(".json")
            if not renamer.mentions_model(stem):
                continue
            content = _read_json(archive, entry)
            if isinstance(content, Mapping) and renamer.references_only_model(content):
                files.append(VanillaDataFile(entry, f"{data}/recipe/{renamer.file_name(stem)}.json", renamer.value(content)))
        files.extend(_equipment_recipes(archive, model, namespace, material_id, equipment, data))
        for folder, tags in (("block", _BLOCK_TAGS), ("item", _ITEM_TAGS)):
            for tag in tags:
                source = f"data/minecraft/tags/{folder}/{tag}.json"
                if source not in names:
                    continue
                values = [renamer.ids[value] for value in _read_json(archive, source).get("values", ()) if value in renamer.ids]
                if values:
                    files.append(VanillaDataFile(
                        source, f"src/main/resources/data/minecraft/tags/{folder}/{tag}.json",
                        {"replace": False, "values": values},
                    ))
    return tuple(files)


def _equipment_recipes(
    archive: zipfile.ZipFile, model: MaterialModel, namespace: str, material_id: str, pieces: Iterable[str], data: str,
) -> list[VanillaDataFile]:
    """Vanilla shapes of the tier's equipment, crafted from the new material."""
    base = equipment_base(model)
    material = f"{namespace}:{material_names(model, material_id)['material']}"
    files = []
    for piece in pieces:
        if piece not in EQUIPMENT_PIECES:
            raise VanillaDataError(f"equipment piece must be one of: {', '.join(EQUIPMENT_PIECES)}")
        vanilla = vanilla_equipment_piece(base, piece)
        replacements = {
            f"#minecraft:{base}_tool_materials": material,
            f"minecraft:{_EQUIPMENT_MATERIAL_ITEMS[base]}": material,
            f"minecraft:{vanilla}": f"{namespace}:{material_id}_{piece}",
        }
        source = f"data/minecraft/recipe/{vanilla}.json"
        content = _replace_strings(_read_json(archive, source), replacements)
        leftover = [
            value for value in _strings(content)
            if value.startswith(("minecraft:", "#minecraft:"))
            and value not in {"minecraft:stick", content.get("type")}
        ]
        if leftover:
            raise VanillaDataError(f"{source} uses ingredients PD Agent does not rename: {', '.join(leftover)}")
        files.append(VanillaDataFile(source, f"{data}/recipe/{material_id}_{piece}.json", content))
    return files


def _replace_strings(value: Any, replacements: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return replacements.get(value, value)
    if isinstance(value, list):
        return [_replace_strings(item, replacements) for item in value]
    if isinstance(value, Mapping):
        return {key: _replace_strings(item, replacements) for key, item in value.items() if key != "group"}
    return value


def _rename_feature(name: str, model: MaterialModel, material_id: str) -> str:
    return name.replace(f"ore_{model.name}", f"ore_{material_id}", 1)


def materialize_vanilla_data(files: Iterable[VanillaDataFile], project_root: Path) -> tuple[str, ...]:
    """Write the renamed files; returns their project-relative paths."""
    written = []
    for item in files:
        relative = item.target.replace("\\", "/")
        if relative.startswith("/") or ".." in relative.split("/") or not relative.startswith("src/main/resources/"):
            raise VanillaDataError(f"unsafe vanilla data target: {relative}")
        target = Path(project_root) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(item.content, indent=2) + "\n", encoding="utf-8")
        written.append(relative)
    return tuple(written)


__all__ = [
    "ARMOR_PIECES",
    "DEFAULT_MODELS",
    "EQUIPMENT_PIECES",
    "MATERIAL_MODELS",
    "MATERIAL_ROLES_BY_KIND",
    "MaterialModel",
    "VanillaDataError",
    "TOOL_PIECES",
    "VanillaDataFile",
    "WEAPON_PIECES",
    "equipment_base",
    "material_names",
    "materialize_vanilla_data",
    "vanilla_equipment_piece",
    "vanilla_material_data",
]
