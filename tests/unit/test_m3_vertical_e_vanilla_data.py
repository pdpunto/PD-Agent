"""Vertical E: a new material copies its vanilla model's data files, renamed."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from pd_agent.fabric.vanilla_data import (
    MATERIAL_MODELS,
    VanillaDataError,
    material_names,
    materialize_vanilla_data,
    vanilla_material_data,
)

_ORE_FEATURE = {
    "type": "minecraft:ore",
    "config": {"size": 4, "targets": [
        {"state": {"Name": "minecraft:diamond_ore"}, "target": {"predicate_type": "minecraft:tag_match", "tag": "minecraft:stone_ore_replaceables"}},
        {"state": {"Name": "minecraft:deepslate_diamond_ore"}, "target": {"predicate_type": "minecraft:tag_match", "tag": "minecraft:deepslate_ore_replaceables"}},
    ]},
}
_ORE_LOOT = {
    "type": "minecraft:block",
    "pools": [{"rolls": 1.0, "entries": [{"type": "minecraft:alternatives", "children": [
        {"type": "minecraft:item", "conditions": [{"condition": "minecraft:match_tool"}], "name": "minecraft:diamond_ore"},
        {"type": "minecraft:item", "functions": [{"function": "minecraft:apply_bonus", "enchantment": "minecraft:fortune"}], "name": "minecraft:diamond"},
    ]}]}],
    "random_sequence": "minecraft:blocks/diamond_ore",
}


def _fake_jar(root: Path) -> Path:
    files: dict[str, object] = {
        "data/minecraft/worldgen/configured_feature/ore_diamond_small.json": _ORE_FEATURE,
        "data/minecraft/worldgen/configured_feature/ore_diamond_medium.json": _ORE_FEATURE,
        "data/minecraft/worldgen/configured_feature/ore_diamond_large.json": _ORE_FEATURE,
        "data/minecraft/worldgen/configured_feature/ore_diamond_buried.json": _ORE_FEATURE,
        "data/minecraft/loot_table/blocks/diamond_ore.json": _ORE_LOOT,
        "data/minecraft/loot_table/blocks/deepslate_diamond_ore.json": _ORE_LOOT,
        "data/minecraft/loot_table/blocks/diamond_block.json": {"type": "minecraft:block", "pools": [{"entries": [{"type": "minecraft:item", "name": "minecraft:diamond_block"}]}]},
        "data/minecraft/recipe/diamond_block.json": {
            "type": "minecraft:crafting_shaped", "category": "building", "group": "diamond",
            "key": {"#": "minecraft:diamond"}, "pattern": ["###", "###", "###"], "result": {"id": "minecraft:diamond_block", "count": 1},
        },
        "data/minecraft/recipe/diamond_from_smelting_deepslate_diamond_ore.json": {
            "type": "minecraft:smelting", "category": "misc", "cookingtime": 200, "experience": 1.0,
            "ingredient": "minecraft:deepslate_diamond_ore", "result": {"id": "minecraft:diamond"},
        },
        # Uses a stick: equipment recipes belong to Vertical C, never copied here.
        "data/minecraft/recipe/diamond_pickaxe.json": {
            "type": "minecraft:crafting_shaped", "key": {"#": "minecraft:diamond", "|": "minecraft:stick"},
            "pattern": ["###", " | ", " | "], "result": {"id": "minecraft:diamond_pickaxe"},
        },
        "data/minecraft/tags/block/mineable/pickaxe.json": {"values": ["minecraft:stone", "minecraft:diamond_ore", "minecraft:diamond_block"]},
        "data/minecraft/tags/block/needs_iron_tool.json": {"values": ["minecraft:diamond_ore", "minecraft:deepslate_diamond_ore"]},
        "data/minecraft/tags/block/guarded_by_piglins.json": {"values": ["minecraft:diamond_block"]},
    }
    for suffix in ("", "_medium", "_large", "_buried"):
        configured = "ore_diamond_small" if suffix == "" else f"ore_diamond{suffix}"
        files[f"data/minecraft/worldgen/placed_feature/ore_diamond{suffix}.json"] = {
            "feature": f"minecraft:{configured}", "placement": [{"type": "minecraft:count", "count": 7}],
        }
    jar = root / "minecraft-merged.jar"
    with zipfile.ZipFile(jar, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, json.dumps(content))
    return jar


def _by_target(files) -> dict[str, object]:  # noqa: ANN001
    return {item.target.split("src/main/resources/")[1]: item.content for item in files}


def test_gem_copies_worldgen_loot_recipes_and_tags_renamed(tmp_path: Path) -> None:
    files = _by_target(vanilla_material_data("diamond", "gemmod", "sapphire", (_fake_jar(tmp_path),)))

    placed = files["data/gemmod/worldgen/placed_feature/ore_sapphire.json"]
    assert placed == {"feature": "gemmod:ore_sapphire_small", "placement": [{"type": "minecraft:count", "count": 7}]}
    targets = files["data/gemmod/worldgen/configured_feature/ore_sapphire_small.json"]["config"]["targets"]
    assert [target["state"]["Name"] for target in targets] == ["gemmod:sapphire_ore", "gemmod:deepslate_sapphire_ore"]
    assert targets[0]["target"]["tag"] == "minecraft:stone_ore_replaceables"

    loot = files["data/gemmod/loot_table/blocks/sapphire_ore.json"]
    silk_touch, normal = loot["pools"][0]["entries"][0]["children"]
    assert silk_touch["name"] == "gemmod:sapphire_ore" and normal["name"] == "gemmod:sapphire"
    assert loot["random_sequence"] == "gemmod:blocks/sapphire_ore"

    assert files["data/gemmod/recipe/sapphire_block.json"]["key"] == {"#": "gemmod:sapphire"}
    assert "group" not in files["data/gemmod/recipe/sapphire_block.json"]
    smelting = files["data/gemmod/recipe/sapphire_from_smelting_deepslate_sapphire_ore.json"]
    assert smelting["ingredient"] == "gemmod:deepslate_sapphire_ore" and smelting["result"] == {"id": "gemmod:sapphire"}
    assert not any("pickaxe" in target for target in files if "/recipe/" in target)

    assert files["data/minecraft/tags/block/mineable/pickaxe.json"] == {"replace": False, "values": ["gemmod:sapphire_ore", "gemmod:sapphire_block"]}
    assert files["data/minecraft/tags/block/needs_iron_tool.json"]["values"] == ["gemmod:sapphire_ore", "gemmod:deepslate_sapphire_ore"]
    assert "data/minecraft/tags/block/guarded_by_piglins.json" not in files


def test_materialize_writes_inside_the_resources(tmp_path: Path) -> None:
    files = vanilla_material_data("diamond", "gemmod", "sapphire", (_fake_jar(tmp_path),))
    written = materialize_vanilla_data(files, tmp_path / "project")

    assert len(written) == len(files)
    loot = json.loads((tmp_path / "project/src/main/resources/data/gemmod/loot_table/blocks/sapphire_ore.json").read_text(encoding="utf-8"))
    assert loot["random_sequence"] == "gemmod:blocks/sapphire_ore"


def test_metal_names_follow_vanilla_style() -> None:
    assert material_names(MATERIAL_MODELS["iron"], "tin") == {
        "material": "tin_ingot", "raw": "raw_tin", "nugget": "tin_nugget", "ore": "tin_ore",
        "deepslate_ore": "deepslate_tin_ore", "block": "tin_block", "raw_block": "raw_tin_block",
    }
    assert material_names(MATERIAL_MODELS["lapis"], "sapphire")["material"] == "sapphire"


@pytest.mark.parametrize(("model", "namespace", "material"), [
    ("obsidian", "gemmod", "sapphire"),
    ("diamond", "Gem-Mod", "sapphire"),
    ("diamond", "gemmod", "../sapphire"),
])
def test_invalid_requests_are_rejected(tmp_path: Path, model: str, namespace: str, material: str) -> None:
    with pytest.raises(VanillaDataError):
        vanilla_material_data(model, namespace, material, (_fake_jar(tmp_path),))


def test_missing_jar_is_reported(tmp_path: Path) -> None:
    with pytest.raises(VanillaDataError, match="no Minecraft jar"):
        vanilla_material_data("diamond", "gemmod", "sapphire", (tmp_path / "missing.jar",))
