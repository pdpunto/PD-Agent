"""Player guide delivered next to the jar (Vertical E).

PD Agent never chats with the player. Everything a player needs to reach a
new material in survival goes into one README written deterministically from
the contract and from the data files PD Agent copied into the mod: where the
ore spawns and at which layers, the pickaxe it needs, what it drops with and
without Silk Touch, smelting, every crafting recipe and the stats.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from pd_agent.fabric.vanilla_data import EQUIPMENT_PIECES, MATERIAL_MODELS, material_names

GUIDE_FILENAME = "README.md"
# First line of every guide PD Agent writes; only such a file is ever replaced or removed.
GUIDE_MARKER = "<!-- PD Agent player guide -->"
# Overworld bounds: placed features use anchors relative to them.
_BOTTOM_Y, _TOP_Y = -64, 319

# Vanilla tier values (ToolMaterial and ArmorMaterials, 1.21.11 and 26.2).
_TOOL_TIERS = {"diamond": (1561, 3.0), "iron": (250, 2.0), "gold": (32, 0.0), "copper": (190, 1.0)}  # durability, damage bonus
_ARMOR_TIERS = {  # durability multiplier, toughness, defense per slot
    "diamond": (33, 2.0, {"helmet": 3, "chestplate": 8, "leggings": 6, "boots": 3}),
    "iron": (15, 0.0, {"helmet": 2, "chestplate": 6, "leggings": 5, "boots": 2}),
    "gold": (7, 0.0, {"helmet": 2, "chestplate": 5, "leggings": 3, "boots": 1}),
    "copper": (11, 0.0, {"helmet": 2, "chestplate": 4, "leggings": 3, "boots": 1}),
}
_ARMOR_DURABILITY_SLOT = {"helmet": 11, "chestplate": 16, "leggings": 15, "boots": 13}

_TEXT: Mapping[str, Mapping[str, str]] = {
    "en": {
        "title": "{name}: player guide",
        "intro": "This mod adds {name} and everything needed to get it in survival.",
        "where": "Where to find it",
        "blocks": "Ore blocks: {ores}. The deepslate version is the one found deep down, in deepslate (around Y 0 and below).",
        "world_overworld": "World: the Overworld, in every biome.",
        "world_mountains": "World: the Overworld, only in mountain biomes (meadows, peaks, snowy slopes, cherry groves).",
        "layers": "Layers: from Y {low} to Y {high}.",
        "peaks": "Most common around: {peaks}.",
        "mining": "How to mine it",
        "pickaxe": "Pickaxe needed: {tier} or better.",
        "no_silk": "Without Silk Touch it drops {drop} (Fortune gives more).",
        "silk": "With Silk Touch it drops the ore block itself.",
        "smelting": "Smelting",
        "smelt_gem": "The ore can also be smelted in a furnace or blast furnace to get {material}.",
        "smelt_metal": "Smelt {raw} (or the ore) in a furnace or blast furnace to get {material}.",
        "recipes": "Recipes",
        "shapeless": "Any arrangement: {ingredients}.",
        "makes": "Makes {count}.",
        "stats": "Stats",
        "same_as": "Same values as vanilla {tier} equipment.",
        "tool_header": "| Item | Attack damage | Attack speed | Durability |",
        "armor_header": "| Piece | Armor | Toughness | Durability |",
        "stick": "Stick",
        "tier_stone": "stone", "tier_iron": "iron", "tier_diamond": "diamond",
        "equipment_diamond": "diamond", "equipment_iron": "iron", "equipment_gold": "gold", "equipment_copper": "copper",
    },
    "es": {
        "title": "{name}: guía del jugador",
        "intro": "Este mod añade {name} y todo lo necesario para conseguirlo en supervivencia.",
        "where": "Dónde encontrarlo",
        "blocks": "Menas: {ores}. La de pizarra profunda es la que sale en lo hondo, dentro de la pizarra profunda (desde Y 0 aprox. hacia abajo).",
        "world_overworld": "Mundo: el Mundo normal, en todos los biomas.",
        "world_mountains": "Mundo: el Mundo normal, solo en biomas de montaña (praderas, picos, laderas nevadas y cerezales).",
        "layers": "Capas: desde Y {low} hasta Y {high}.",
        "peaks": "Más abundante cerca de: {peaks}.",
        "mining": "Cómo picarlo",
        "pickaxe": "Hace falta un pico de {tier} o mejor.",
        "no_silk": "Sin Toque de seda suelta {drop} (Fortuna da más).",
        "silk": "Con Toque de seda suelta la mena tal cual.",
        "smelting": "Fundir",
        "smelt_gem": "La mena también se puede fundir en un horno o alto horno para obtener {material}.",
        "smelt_metal": "Funde {raw} (o la mena) en un horno o alto horno para obtener {material}.",
        "recipes": "Recetas",
        "shapeless": "En cualquier posición: {ingredients}.",
        "makes": "Da {count}.",
        "stats": "Estadísticas",
        "same_as": "Los mismos valores que el equipo vanilla de {tier}.",
        "tool_header": "| Objeto | Daño | Velocidad de ataque | Durabilidad |",
        "armor_header": "| Pieza | Armadura | Dureza | Durabilidad |",
        "stick": "Palo",
        "tier_stone": "piedra", "tier_iron": "hierro", "tier_diamond": "diamante",
        "equipment_diamond": "diamante", "equipment_iron": "hierro", "equipment_gold": "oro", "equipment_copper": "cobre",
    },
}


def material_player_guide(goal: Mapping[str, Any], project_root: Path) -> str | None:
    """The README for every material of a resolved request, or None when there is none."""
    materials = [item for item in goal.get("material_data", ()) if isinstance(item.get("decision"), Mapping)]
    if not materials:
        return None
    names = _display_names(goal)
    sections = [_material_section(data, names, goal, Path(project_root)) for data in materials]
    return GUIDE_MARKER + "\n" + "\n".join(sections).rstrip() + "\n"


def write_player_guide(goal: Mapping[str, Any], project_root: Path, artifact_path: Path) -> Path | None:
    """Write the guide next to the jar; returns its path, or None when the request has no material.

    A guide left by an earlier request is removed when this one has no
    material; a README.md PD Agent did not write is never touched.
    """
    target = Path(artifact_path).parent / GUIDE_FILENAME
    ours = target.is_file() and target.read_text(encoding="utf-8", errors="replace").startswith(GUIDE_MARKER)
    if target.exists() and not ours:
        return None
    text = material_player_guide(goal, project_root)
    if text is None:
        if ours:
            target.unlink()
        return None
    target.write_text(text, encoding="utf-8")
    return target


def delivered_guide(artifact_path: Path) -> Path | None:
    """The guide next to a delivered jar, when PD Agent wrote one."""
    target = Path(artifact_path).parent / GUIDE_FILENAME
    try:
        return target if target.read_text(encoding="utf-8", errors="replace").startswith(GUIDE_MARKER) else None
    except OSError:
        return None


def _display_names(goal: Mapping[str, Any]) -> dict[str, str]:
    names = {str(item["item_id"]): str(item.get("display_name", item["item_id"])) for item in goal.get("items", ())}
    names.update({str(block["block_id"]): str(block.get("display_name", block["block_id"])) for block in goal.get("blocks", ())})
    return names


def _material_section(data: Mapping[str, Any], names: Mapping[str, str], goal: Mapping[str, Any], root: Path) -> str:
    decision = data["decision"]
    language = decision.get("language", "en") if decision.get("language") in _TEXT else "en"
    text = _TEXT[language]
    model = MATERIAL_MODELS[str(data["model"])]
    material_id = str(data["material_id"])
    ids = material_names(model, material_id)
    namespace = _namespace(goal, root, material_id)

    # The guide speaks the request language: its lang names win over the en_us ones.
    local = {
        str(entry["id"]): str(entry["name"]) for entry in data.get("translations", ())
        if isinstance(entry, Mapping) and str(entry.get("locale", "")).startswith(f"{language}_")
    }

    def name(identifier: str) -> str:
        return local.get(identifier) or names.get(identifier, identifier.replace("_", " ").title())

    material = name(ids["material"])
    title = str(decision.get("display_name") or material)
    lines = [f"# {text['title'].format(name=title)}", "", text["intro"].format(name=title), ""]

    lines += [f"## {text['where']}", ""]
    lines.append("- " + text["blocks"].format(ores=", ".join(name(ids[role]) for role in ("ore", "deepslate_ore"))))
    lines.append("- " + text["world_mountains" if model.biomes == "mountains" else "world_overworld"])
    layers = _layers(root, namespace, material_id, model)
    if layers is not None:
        low, high, peaks = layers
        lines.append("- " + text["layers"].format(low=low, high=high))
        if peaks:
            lines.append("- " + text["peaks"].format(peaks=", ".join(f"Y {peak}" for peak in peaks)))
    lines.append("")

    drop = name(ids["raw"] if "raw" in ids else ids["material"])
    lines += [f"## {text['mining']}", ""]
    lines.append("- " + text["pickaxe"].format(tier=text[f"tier_{model.tool_tier}"]))
    lines.append("- " + text["no_silk"].format(drop=drop))
    lines.append("- " + text["silk"])
    lines += ["", f"## {text['smelting']}", ""]
    if model.kind == "metal":
        lines.append(text["smelt_metal"].format(raw=name(ids["raw"]), material=material))
    else:
        lines.append(text["smelt_gem"].format(material=material))
    lines.append("")

    # Game order: material and blocks first, then tools, weapon and armor.
    order = [ids[role] for role in ("material", "raw", "nugget", "block", "raw_block") if role in ids]
    order += [f"{material_id}_{piece}" for piece in EQUIPMENT_PIECES if piece in data.get("equipment", ())]
    recipes = sorted(
        _crafting_recipes(root, namespace, set(order)),
        key=lambda item: (order.index(item[0]), item[2].get("type") != "minecraft:crafting_shaped"),
    )
    if recipes:
        lines += [f"## {text['recipes']}", ""]
        for result, count, recipe in recipes:
            lines += [f"### {name(result)}", ""]
            lines += _render_recipe(recipe, namespace, name, text)
            if count > 1:
                lines.append(text["makes"].format(count=count))
            lines.append("")

    lines += _stats(goal, material_id, name, text, str(decision.get("equipment_base", "diamond")), order)
    return "\n".join(lines)


def _namespace(goal: Mapping[str, Any], root: Path, material_id: str) -> str:
    data_root = root / "src/main/resources/data"
    for folder in sorted(data_root.glob("*/worldgen/placed_feature")) if data_root.is_dir() else ():
        if any(path.stem.startswith(f"ore_{material_id}") for path in folder.glob("*.json")):
            return folder.parent.parent.name
    return str(goal.get("namespace", "minecraft"))


def _layers(root: Path, namespace: str, material_id: str, model: Any) -> tuple[int, int, list[int]] | None:
    folder = root / f"src/main/resources/data/{namespace}/worldgen/placed_feature"
    ranges: list[tuple[int, int, str, int]] = []
    for feature in model.placed_features:
        path = folder / f"{feature.replace(f'ore_{model.name}', f'ore_{material_id}', 1)}.json"
        try:
            content = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        count = 1
        for placement in content.get("placement", ()):
            if placement.get("type") == "minecraft:count" and isinstance(placement.get("count"), int):
                count = placement["count"]
            if placement.get("type") == "minecraft:height_range":
                height = placement.get("height", {})
                low, high = _anchor(height.get("min_inclusive")), _anchor(height.get("max_inclusive"))
                if low is not None and high is not None:
                    ranges.append((low, high, str(height.get("type", "")), count))
    if not ranges:
        return None
    low = max(_BOTTOM_Y, min(item[0] for item in ranges))
    high = min(_TOP_Y, max(item[1] for item in ranges))
    peaks = sorted({
        min(_TOP_Y, max(_BOTTOM_Y, (start + end) // 2))
        for start, end, kind, _count in ranges if kind == "minecraft:trapezoid"
    })
    return low, high, peaks


def _anchor(anchor: Any) -> int | None:
    if not isinstance(anchor, Mapping) or len(anchor) != 1:
        return None
    (kind, value), = anchor.items()
    if not isinstance(value, int):
        return None
    return {"absolute": value, "above_bottom": _BOTTOM_Y + value, "below_top": _TOP_Y - value}.get(kind)


def _crafting_recipes(root: Path, namespace: str, results: set[str]) -> list[tuple[str, int, Mapping[str, Any]]]:
    folder = root / f"src/main/resources/data/{namespace}/recipe"
    found = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            recipe = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if recipe.get("type") not in {"minecraft:crafting_shaped", "minecraft:crafting_shapeless"}:
            continue
        result = recipe.get("result", {})
        result_id = str(result.get("id", "")) if isinstance(result, Mapping) else ""
        if result_id.startswith(f"{namespace}:") and result_id.split(":", 1)[1] in results:
            found.append((result_id.split(":", 1)[1], int(result.get("count", 1)), recipe))
    return found


def _ingredient_name(value: Any, namespace: str, name: Any, text: Mapping[str, str]) -> str:
    if isinstance(value, list):
        return " / ".join(_ingredient_name(item, namespace, name, text) for item in value)
    if isinstance(value, Mapping):
        value = value.get("item", value.get("tag", ""))
    value = str(value)
    if value == "minecraft:stick":
        return text["stick"]
    if value.startswith(f"{namespace}:"):
        return name(value.split(":", 1)[1])
    return value.lstrip("#").split(":", 1)[-1].replace("_", " ").replace("/", " ").title()


def _render_recipe(recipe: Mapping[str, Any], namespace: str, name: Any, text: Mapping[str, str]) -> list[str]:
    if recipe.get("type") == "minecraft:crafting_shapeless":
        counts: dict[str, int] = {}
        for ingredient in recipe.get("ingredients", ()):
            label = _ingredient_name(ingredient, namespace, name, text)
            counts[label] = counts.get(label, 0) + 1
        return [text["shapeless"].format(ingredients=", ".join(f"{count} × {label}" for label, count in counts.items()))]
    pattern = [str(row) for row in recipe.get("pattern", ())]
    width = max((len(row) for row in pattern), default=0)
    grid = ["```"] + [" ".join(char if char != " " else "." for char in row.ljust(width)) for row in pattern] + ["```"]
    legend = [
        f"- `{symbol}` = {_ingredient_name(value, namespace, name, text)}"
        for symbol, value in sorted(recipe.get("key", {}).items())
    ]
    return [*grid, "", *legend]


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def _stats(
    goal: Mapping[str, Any], material_id: str, name: Any, text: Mapping[str, str], base: str, order: list[str],
) -> list[str]:
    tools, armor = [], []
    items = [item for item in goal.get("items", ()) if item.get("item_id") in order]
    for item in sorted(items, key=lambda item: order.index(item["item_id"])):
        equipment = item.get("equipment")
        if not isinstance(equipment, Mapping) or not str(item.get("item_id", "")).startswith(f"{material_id}_"):
            continue
        tier = str(equipment.get("material", base))
        if equipment.get("family") == "armor" and tier in _ARMOR_TIERS:
            multiplier, toughness, defense = _ARMOR_TIERS[tier]
            slot = str(equipment["slot"])
            armor.append(
                f"| {name(item['item_id'])} | {defense[slot]} | {_number(toughness)} | {multiplier * _ARMOR_DURABILITY_SLOT[slot]} |"
            )
        elif tier in _TOOL_TIERS:
            durability, bonus = _TOOL_TIERS[tier]
            damage = 1.0 + bonus + float(equipment.get("attack_damage", 0.0))
            speed = 4.0 + float(equipment.get("attack_speed", 0.0))
            tools.append(f"| {name(item['item_id'])} | {_number(damage)} | {_number(speed)} | {durability} |")
    if not tools and not armor:
        return []
    lines = [f"## {text['stats']}", "", text["same_as"].format(tier=text.get(f"equipment_{base}", base)), ""]
    if tools:
        lines += [text["tool_header"], "| --- | --- | --- | --- |", *tools, ""]
    if armor:
        lines += [text["armor_header"], "| --- | --- | --- | --- |", *armor, ""]
    return lines


__all__ = ["GUIDE_FILENAME", "GUIDE_MARKER", "delivered_guide", "material_player_guide", "write_player_guide"]
