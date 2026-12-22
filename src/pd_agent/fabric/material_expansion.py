"""Expand one material request into everything needed to reach it in survival (Vertical E).

The end user only names a material ("sapphire"). PD Agent picks the vanilla
model it resembles, without asking, and expands the request into the
material item, its ore blocks, storage blocks, world generation, smelting,
recipes and the full set of tools, weapon and armor. The choice is recorded
for the run report only.
"""

from __future__ import annotations

import colorsys
import hashlib
import re
from dataclasses import dataclass
from typing import Any, Mapping

from pd_agent.fabric.vanilla_data import (
    ARMOR_PIECES,
    DEFAULT_MODELS,
    MATERIAL_MODELS,
    TOOL_PIECES,
    WEAPON_PIECES,
    MaterialModel,
    equipment_base,
    material_names,
    vanilla_equipment_piece,
)


class MaterialExpansionError(ValueError):
    """The material request cannot be expanded."""


# Known materials: id -> (vanilla model, tint). Gems copy diamond (or emerald
# for the rare, one-block-at-a-time ones), metals copy the closest vanilla metal.
KNOWN_MATERIALS: Mapping[str, tuple[str, str]] = {
    "sapphire": ("diamond", "#1F4FD8"),
    "ruby": ("diamond", "#C0203A"),
    "topaz": ("diamond", "#E8A317"),
    "amethyst": ("diamond", "#9A5CC6"),
    "onyx": ("diamond", "#2B2B2B"),
    "garnet": ("diamond", "#8E1B2C"),
    "aquamarine": ("diamond", "#5FD3D6"),
    "citrine": ("diamond", "#E4C61A"),
    "jade": ("emerald", "#3FA36B"),
    "opal": ("emerald", "#CFE8F2"),
    "peridot": ("emerald", "#9CCB3B"),
    "turquoise": ("emerald", "#30C5C0"),
    "tin": ("copper", "#B8BCC2"),
    "lead": ("copper", "#5E6470"),
    "zinc": ("copper", "#A9B3BA"),
    "nickel": ("copper", "#C9C3A0"),
    "bronze": ("copper", "#B06F32"),
    "silver": ("gold", "#D6DCE4"),
    "platinum": ("gold", "#E5E4E2"),
    "titanium": ("iron", "#8A9AA8"),
    "cobalt": ("iron", "#2E5BBA"),
    "steel": ("iron", "#7C8792"),
    "mithril": ("iron", "#9FD3E6"),
    "adamantite": ("iron", "#7A1E3A"),
}
# Unknown words that still read as metals; anything else is a gem.
_METAL_HINTS = re.compile(r"(ium|ite|steel|metal|alloy|ingot)$")

# Vanilla attack damage and speed per tier and piece (Items.java, 1.21.11 and 26.2).
VANILLA_TOOL_STATS: Mapping[str, Mapping[str, tuple[float, float]]] = {
    tier: {
        "sword": (3.0, -2.4), "pickaxe": (1.0, -2.8), "shovel": (1.5, -3.0),
        "axe": axe, "hoe": hoe,
    }
    for tier, axe, hoe in (
        ("diamond", (5.0, -3.0), (-3.0, 0.0)),
        ("iron", (6.0, -3.1), (-2.0, -1.0)),
        ("gold", (6.0, -3.0), (0.0, -3.0)),
        ("copper", (7.0, -3.2), (-1.0, -2.0)),
    )
}
INCLUDE_GROUPS = ("tools", "weapons", "armor")
LANGUAGES = ("en", "es")
# Vanilla-style names per language; {m} is the material name.
_NAMES: Mapping[str, Mapping[str, str]] = {
    "en": {
        "ingot": "{M} Ingot", "raw": "Raw {M}", "nugget": "{M} Nugget",
        "ore": "{M} Ore", "deepslate_ore": "Deepslate {M} Ore", "block": "Block of {M}", "raw_block": "Block of Raw {M}",
        "pickaxe": "{M} Pickaxe", "axe": "{M} Axe", "shovel": "{M} Shovel", "hoe": "{M} Hoe", "sword": "{M} Sword",
        "helmet": "{M} Helmet", "chestplate": "{M} Chestplate", "leggings": "{M} Leggings", "boots": "{M} Boots",
    },
    "es": {
        "ingot": "Lingote de {m}", "raw": "{M} en bruto", "nugget": "Pepita de {m}",
        "ore": "Mena de {m}", "deepslate_ore": "Mena de {m} de pizarra profunda", "block": "Bloque de {m}",
        "raw_block": "Bloque de {m} en bruto",
        "pickaxe": "Pico de {m}", "axe": "Hacha de {m}", "shovel": "Pala de {m}", "hoe": "Azada de {m}", "sword": "Espada de {m}",
        "helmet": "Casco de {m}", "chestplate": "Peto de {m}", "leggings": "Grebas de {m}", "boots": "Botas de {m}",
    },
}


_LOCALES = {"en": "en_us", "es": "es_es"}


def _object_names(
    kind: str, names: Mapping[str, str], pieces: list[str], material_id: str, language: str, display: str,
) -> dict[str, str]:
    """Every new item and block id -> its name in one language, vanilla style."""
    result = {names["material"]: display if kind == "gem" else localized_name(language, "ingot", display)}
    for role in ("raw", "nugget", "ore", "deepslate_ore", "block", "raw_block"):
        if role in names:
            result[names[role]] = localized_name(language, role, display)
    for piece in pieces:
        result[f"{material_id}_{piece}"] = localized_name(language, piece, display)
    return result


def localized_name(language: str, key: str, display: str) -> str:
    """A derived item or block name in the request language (vanilla style)."""
    return _NAMES[language][key].format(M=display, m=display.lower() if language == "es" else display)


@dataclass(frozen=True, slots=True)
class MaterialDecision:
    """What PD Agent chose and why; goes to the run report, never to the user."""

    material_id: str
    model: str
    kind: str
    equipment_base: str
    tint: str
    include: tuple[str, ...]
    reason: str
    language: str = "en"
    display_name: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_id": self.material_id, "model": self.model, "kind": self.kind,
            "equipment_base": self.equipment_base, "tint": self.tint,
            "include": list(self.include), "reason": self.reason, "language": self.language,
            "display_name": self.display_name,
        }


@dataclass(frozen=True, slots=True)
class MaterialExpansion:
    decision: MaterialDecision
    items: tuple[dict[str, Any], ...]
    blocks: tuple[dict[str, Any], ...]
    material_data: tuple[dict[str, Any], ...]
    pieces: tuple[str, ...]


def choose_model(material_id: str, kind: str | None = None) -> tuple[MaterialModel, str]:
    """The vanilla model a material resembles, and the reason for the choice."""
    known = KNOWN_MATERIALS.get(material_id)
    if kind is not None and kind not in DEFAULT_MODELS:
        raise MaterialExpansionError(f"material kind must be one of: {', '.join(DEFAULT_MODELS)}")
    if known is not None and (kind is None or MATERIAL_MODELS[known[0]].kind == kind):
        return MATERIAL_MODELS[known[0]], f"known material, copies {known[0]}"
    if kind is not None:
        return MATERIAL_MODELS[DEFAULT_MODELS[kind]], f"declared {kind}, copies {DEFAULT_MODELS[kind]}"
    if _METAL_HINTS.search(material_id):
        return MATERIAL_MODELS["iron"], "name reads as a metal, copies iron"
    return MATERIAL_MODELS["diamond"], "unknown material, copied as a gem like diamond"


def default_tint(material_id: str) -> str:
    """Known tint, or a stable saturated color derived from the name."""
    known = KNOWN_MATERIALS.get(material_id)
    if known is not None:
        return known[1]
    digest = hashlib.sha256(material_id.encode("utf-8")).digest()
    hue = digest[0] / 255
    # Strong saturation and value, so the tint reads as a color.
    red, green, blue = colorsys.hsv_to_rgb(hue, 0.75, 0.85)
    return "#{:02X}{:02X}{:02X}".format(round(red * 255), round(green * 255), round(blue * 255))


def expand_material(request: Mapping[str, Any]) -> MaterialExpansion:
    """Material request -> items, blocks and material data in the Vertical B/C/E shapes."""
    material_id = request.get("id")
    if not isinstance(material_id, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", material_id):
        raise MaterialExpansionError("material id must be a lowercase identifier")
    model_name = request.get("model")
    if model_name is not None:
        if model_name not in MATERIAL_MODELS:
            raise MaterialExpansionError(f"material model must be one of: {', '.join(MATERIAL_MODELS)}")
        model, reason = MATERIAL_MODELS[model_name], f"model {model_name} given by the request"
    else:
        model, reason = choose_model(material_id, request.get("kind"))
    tint = request.get("tint") or default_tint(material_id)
    if not isinstance(tint, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", tint):
        raise MaterialExpansionError("material tint must be #RRGGBB")
    tint = tint.upper()
    # Complete by default: tools, weapon and armor unless the request narrows it.
    requested = request.get("include", INCLUDE_GROUPS)
    if isinstance(requested, str):
        requested = (requested,)
    if not isinstance(requested, (list, tuple)) or set(requested) - set(INCLUDE_GROUPS):
        raise MaterialExpansionError(f"material include must be among: {', '.join(INCLUDE_GROUPS)}")
    include = tuple(group for group in INCLUDE_GROUPS if group in requested)
    language = request.get("language", "en")
    if language not in LANGUAGES:
        raise MaterialExpansionError(f"material language must be one of: {', '.join(LANGUAGES)}")
    display = request.get("display_name") or material_id.replace("_", " ").title()
    # en_us always carries English names (the game falls back to it); another
    # request language gets its own lang file, written by PD Agent.
    english = display if language == "en" else str(request.get("english_name") or material_id.replace("_", " ").title())
    base = equipment_base(model)
    decision = MaterialDecision(material_id, model.name, model.kind, base, tint, include, reason, language, display)

    names = material_names(model, material_id)
    pieces: list[str] = []
    if "tools" in include:
        pieces.extend(TOOL_PIECES)
    if "weapons" in include:
        pieces.extend(WEAPON_PIECES)
    if "armor" in include:
        pieces.extend(ARMOR_PIECES)
    english_names = _object_names(model.kind, names, pieces, material_id, "en", english)

    items: list[dict[str, Any]] = []
    for role in ("material", "raw", "nugget"):
        if role in names:
            items.append(_item(names[role], english_names[names[role]], f"minecraft:item/{model.roles[role]}", tint))
    for piece in pieces:
        item_id = f"{material_id}_{piece}"
        item = _item(item_id, english_names[item_id], f"minecraft:item/{vanilla_equipment_piece(base, piece)}", tint)
        item["equipment"] = _equipment(base, piece)
        items.append(item)

    block_roles = tuple(role for role in ("ore", "deepslate_ore", "block", "raw_block") if role in names)
    blocks = tuple(
        {
            "declaration_key": names[role], "block_id": names[role], "vanilla_block": model.roles[role],
            "display_name": english_names[names[role]], "tint": tint,
        }
        for role in block_roles
    )
    material_data: dict[str, Any] = {
        "declaration_key": f"{material_id}-data", "material_id": material_id, "model": model.name,
        "equipment": list(pieces),
    }
    if language != "en":
        block_ids = {names[role] for role in block_roles}
        material_data["translations"] = [
            {"locale": _LOCALES[language], "kind": "block" if object_id in block_ids else "item", "id": object_id, "name": name}
            for object_id, name in _object_names(model.kind, names, pieces, material_id, language, display).items()
        ]
    data = (material_data,)
    return MaterialExpansion(decision, tuple(items), blocks, data, tuple(pieces))


def _item(item_id: str, display_name: str, texture: str, tint: str) -> dict[str, Any]:
    return {
        "declaration_key": item_id, "item_id": item_id, "display_name": display_name,
        "assets": {"texture_strategy": "DERIVE", "texture_reference": texture, "tint": tint},
    }


def _equipment(base: str, piece: str) -> dict[str, Any]:
    if piece in ARMOR_PIECES:
        return {"family": "armor", "slot": piece, "material": base}
    damage, speed = VANILLA_TOOL_STATS[base][piece]
    family = "weapon" if piece in WEAPON_PIECES else "tool"
    return {"family": family, "subtype": piece, "material": base, "attack_damage": damage, "attack_speed": speed}


__all__ = [
    "INCLUDE_GROUPS",
    "KNOWN_MATERIALS",
    "LANGUAGES",
    "MaterialDecision",
    "MaterialExpansion",
    "MaterialExpansionError",
    "VANILLA_TOOL_STATS",
    "choose_model",
    "default_tint",
    "expand_material",
    "localized_name",
]
