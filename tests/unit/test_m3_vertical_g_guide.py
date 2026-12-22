"""Vertical G lot G6: the "Abilities" section of the player guide."""

from __future__ import annotations

import json
from pathlib import Path

from pd_agent.fabric.behaviors import VANILLA_EFFECTS, VANILLA_FOODS
from pd_agent.product.player_guide import (
    _ABILITY_TEXT,
    _EFFECT_NAMES,
    _FOOD_NAMES,
    GUIDE_MARKER,
    delivered_guide,
    player_guide,
    write_player_guide,
)
from tests.unit.test_m3_vertical_c_resolver import resolve_contract

_PAYLOAD = {
    "items": [
        {"declaration_key": "thunder-sword", "item_id": "thunder_sword", "display_name": "Thunder Sword",
         "equipment": {"family": "weapon", "subtype": "sword", "material": "diamond", "attack_damage": 3.0, "attack_speed": -2.4},
         "behaviors": [{"trigger": "on_hit", "action": "lightning"},
                       {"trigger": "on_hit", "action": "apply_effect", "effect": "slowness", "seconds": 5, "level": 2},
                       {"trigger": "on_eat", "action": "heal"}]},
        {"declaration_key": "blink-staff", "item_id": "blink_staff",
         "behaviors": [{"trigger": "on_use", "action": "teleport_forward", "blocks": 500}]},
        {"declaration_key": "glow-pie", "item_id": "glow_pie", "display_name": "Glow Pie", "food": {"model": "minecraft:golden_apple"},
         "behaviors": [{"trigger": "on_eat", "action": "apply_effect", "effect": "night_vision", "seconds": 120}]},
        {"declaration_key": "berry", "item_id": "frost_berry", "behaviors": [{"trigger": "on_eat", "action": "heal", "amount": 3}]},
        {"declaration_key": "rod", "item_id": "ember_rod",
         "behaviors": [{"trigger": "on_hit", "action": "ignite"}, {"trigger": "on_hit", "action": "damage", "amount": 2}]},
        {"declaration_key": "gem", "item_id": "plain_gem"},
    ],
    "blocks": [
        {"declaration_key": "healing-pad", "block_id": "healing_pad", "vanilla_block": "smooth_stone",
         "behaviors": [{"trigger": "on_step", "action": "apply_effect", "effect": "regeneration", "seconds": 5}]},
        {"declaration_key": "bounce-pad", "block_id": "bounce_pad", "vanilla_block": "stone_bricks",
         "behaviors": [{"trigger": "on_use", "action": "launch"}]},
    ],
}


def _goal(tmp_path: Path, payload: dict) -> dict:
    return json.loads(resolve_contract(tmp_path / "project", payload).goal)


def test_english_guide_explains_every_ability_with_the_contract_defaults(tmp_path: Path) -> None:
    guide = player_guide(_goal(tmp_path, _PAYLOAD), tmp_path / "mod")

    assert guide is not None and guide.startswith(GUIDE_MARKER)
    assert "# Player guide" in guide and "## Abilities" in guide
    assert "- Hit a mob: calls lightning down on the mob (25% of the time)." in guide
    assert "- Hit a mob: gives the mob Slowness II for 5 s." in guide
    # Equipment cannot be eaten: the on_eat heal of the sword is not in the guide.
    assert "### Thunder Sword\n\n- Hit a mob: calls" in guide and "Eat it: heals you 2 hearts" not in guide
    # Clamped like the contract: 500 blocks become 32; default use cooldown 1 s.
    assert "### Blink Staff\n\n- Right-click: teleports you 32 blocks forward.\n- Wait 1 s between uses." in guide
    assert "- Eat it: gives you Night Vision I for 2 min." in guide
    assert "- Food: same as Golden Apple (hunger, saturation and effects)." in guide
    assert "- It can be eaten even when you are not hungry." in guide
    # on_eat without food makes the item food; 3 health points are 1.5 hearts.
    assert "### Frost Berry\n\n- Eat it: heals you 1.5 hearts.\n- Food: same as" in guide
    assert "- Hit a mob: sets the mob on fire for 4 s." in guide
    assert "- Hit a mob: deals 1 heart of extra damage to the mob." in guide
    assert "- Stand on it: gives you Regeneration I for 5 s (once a second)." in guide
    assert "- Right-click it: launches you into the air." in guide
    assert "Plain Gem" not in guide


def test_spanish_material_request_writes_abilities_in_spanish_after_the_material(tmp_path: Path) -> None:
    payload = {**_PAYLOAD, "material": {"id": "sapphire", "display_name": "Zafiro", "language": "es"}}

    guide = player_guide(_goal(tmp_path, payload), tmp_path / "mod")

    assert guide is not None and guide.index("# Zafiro: guía del jugador") < guide.index("## Habilidades")
    assert "- Golpear a un mob: hace caer un rayo sobre el mob (el 25 % de las veces)." in guide
    assert "- Comerlo: te cura 1,5 corazones." in guide
    assert "- Comida: igual que Manzana dorada (hambre, saturación y efectos)." in guide
    assert "- Ponerse encima: te da Regeneración I durante 5 s (una vez por segundo)." in guide
    assert guide.count(GUIDE_MARKER) == 1


def test_names_cover_every_effect_food_and_both_languages() -> None:
    for language in ("en", "es"):
        assert set(_EFFECT_NAMES[language]) == set(VANILLA_EFFECTS)
        assert set(_FOOD_NAMES[language]) == set(VANILLA_FOODS)
    assert set(_ABILITY_TEXT["en"]) == set(_ABILITY_TEXT["es"])


def test_request_without_abilities_or_material_has_no_guide(tmp_path: Path) -> None:
    goal = _goal(tmp_path, {"items": [{"declaration_key": "gem", "item_id": "plain_gem"}]})
    assert player_guide(goal, tmp_path / "mod") is None


def test_ability_guide_is_written_next_to_the_jar(tmp_path: Path) -> None:
    jar = tmp_path / "mod/build/libs/gemmod.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"jar")

    guide = write_player_guide(_goal(tmp_path, _PAYLOAD), tmp_path / "mod", jar)

    assert guide == jar.parent / "README.md" and delivered_guide(jar) == guide
    assert "## Abilities" in guide.read_text(encoding="utf-8")
