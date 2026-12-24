"""Vertical G lot G2: behavior vocabulary, food models and resolver keys."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pd_agent.fabric.behaviors import (
    MAX_BEHAVIORS,
    VANILLA_FOODS,
    choose_food_model,
    plan_behaviors,
    plan_food,
)
from pd_agent.fabric.capabilities import CapabilityModelError
from pd_agent.product.fabric import _plain_block_files
from tests.unit.test_m3_vertical_c_resolver import resolve_contract


def _specs(contract, profile: str) -> list[dict]:
    return [dict(item.spec) for item in contract.validation_requirements if item.spec.get("profile") == profile]


def test_missing_parameters_get_balanced_defaults() -> None:
    plan = plan_behaviors("item", [
        {"trigger": "on_hit", "action": "lightning"},
        {"trigger": "on_use", "action": "apply_effect", "effect": "speed"},
    ])

    lightning, speed = plan.behaviors
    assert lightning == {"trigger": "on_hit", "action": "lightning", "target": "target", "chance": 0.25}
    assert speed == {
        "trigger": "on_use", "action": "apply_effect", "effect": "minecraft:speed", "seconds": 10, "level": 1, "target": "self",
    }
    assert plan.use_cooldown_seconds == 1.0
    assert plan.decisions == ()


def test_out_of_bounds_values_are_clamped_and_recorded() -> None:
    plan = plan_behaviors("item", [
        {"trigger": "on_use", "action": "teleport_forward", "blocks": 500, "cooldown_seconds": 0},
    ])

    assert plan.behaviors[0]["blocks"] == 32
    assert plan.use_cooldown_seconds == 0.5
    assert any("clamped to 32" in item for item in plan.decisions)


@pytest.mark.parametrize(("owner", "behavior", "reason"), [
    ("item", {"trigger": "on_use", "action": "lightning"}, "needs a hit target"),
    ("block", {"trigger": "on_step", "action": "damage"}, "needs a hit target"),
    ("block", {"trigger": "on_use", "action": "teleport_forward"}, "only works when an item is used"),
    ("item", {"trigger": "on_step", "action": "heal"}, "not supported on a item"),
    ("item", {"trigger": "on_use", "action": "explode"}, "not supported"),
    ("item", {"trigger": "on_use", "action": "apply_effect", "effect": "minecraft:bad_omen"}, "not a supported vanilla effect"),
])
def test_unsupported_behaviors_are_dropped_not_fatal(owner: str, behavior: dict, reason: str) -> None:
    plan = plan_behaviors(owner, [behavior])

    assert plan.behaviors == ()
    assert reason in plan.decisions[0]


def test_instant_effects_become_heal_and_damage() -> None:
    plan = plan_behaviors("item", [
        {"trigger": "on_use", "action": "apply_effect", "effect": "minecraft:instant_health"},
        {"trigger": "on_hit", "action": "apply_effect", "effect": "instant_damage"},
    ])

    assert [(item["action"], item["target"]) for item in plan.behaviors] == [("heal", "self"), ("damage", "target")]


def test_on_hit_effect_can_target_the_attacker() -> None:
    plan = plan_behaviors("item", [{"trigger": "on_hit", "action": "apply_effect", "effect": "strength", "target": "self"}])

    assert plan.behaviors[0]["target"] == "self"
    assert plan.behaviors[0]["chance"] == 1.0


def test_at_most_three_behaviors_and_no_duplicates() -> None:
    raw = [{"trigger": "on_hit", "action": "ignite"}] * 2 + [
        {"trigger": "on_hit", "action": "apply_effect", "effect": effect} for effect in ("slowness", "weakness", "poison")
    ]
    plan = plan_behaviors("item", raw)

    assert len(plan.behaviors) == MAX_BEHAVIORS
    assert any("duplicate" in item for item in plan.decisions)
    assert any(f"more than {MAX_BEHAVIORS}" in item for item in plan.decisions)


def test_invalid_shape_is_a_contract_error() -> None:
    with pytest.raises(CapabilityModelError):
        plan_behaviors("item", "lightning")
    with pytest.raises(CapabilityModelError):
        plan_behaviors("entity", [])


def test_vanilla_food_values_match_the_game() -> None:
    assert VANILLA_FOODS["bread"].saturation == 6.0
    assert VANILLA_FOODS["cooked_beef"].saturation == 12.8
    assert VANILLA_FOODS["golden_apple"].saturation == 9.6
    assert [(item.effect, item.seconds, item.level) for item in VANILLA_FOODS["golden_apple"].effects] == [
        ("regeneration", 5, 2), ("absorption", 120, 1),
    ]
    assert VANILLA_FOODS["dried_kelp"].eat_seconds == 0.8


@pytest.mark.parametrize(("name", "model"), [
    ("cheese_pizza", "pumpkin_pie"),
    ("golden_pear", "golden_apple"),
    ("mango", "apple"),
    ("dragon_steak", "cooked_beef"),
    ("mystery_loaf", "bread"),
])
def test_pd_agent_picks_the_food_model_from_the_name(name: str, model: str) -> None:
    assert choose_food_model(name)[0].name == model


def test_requested_food_model_wins_and_unknown_falls_back() -> None:
    food, decisions = plan_food({"model": "minecraft:cookie"}, "golden_pie")
    assert food["model"] == "minecraft:cookie" and food["nutrition"] == 2
    assert "requested" in decisions[0]

    food, decisions = plan_food({"model": "minecraft:cake"}, "golden_pie")
    assert food["model"] == "minecraft:golden_apple"
    assert "not supported" in decisions[0]


def _behavior_payload() -> dict:
    return {
        "items": [
            {
                "declaration_key": "thunder-sword",
                "item_id": "thunder_sword",
                "display_name": "Thunder Sword",
                "equipment": {"family": "weapon", "subtype": "sword", "material": "diamond", "attack_damage": 3.0, "attack_speed": -2.4},
                "behaviors": [{"trigger": "on_hit", "action": "lightning"}],
            },
            {
                "declaration_key": "glow-pie",
                "item_id": "glow_pie",
                "display_name": "Glow Pie",
                "food": {"model": "minecraft:golden_apple"},
                "behaviors": [{"trigger": "on_eat", "action": "apply_effect", "effect": "minecraft:night_vision", "seconds": 120}],
            },
            {
                "declaration_key": "berry",
                "item_id": "frost_berry",
                "behaviors": [{"trigger": "on_eat", "action": "heal"}],
            },
        ],
        "blocks": [
            {
                "declaration_key": "healing-pad",
                "block_id": "healing_pad",
                "vanilla_block": "smooth_stone",
                "behaviors": [{"trigger": "on_step", "action": "apply_effect", "effect": "regeneration", "seconds": 5}],
            },
        ],
    }


@pytest.mark.parametrize(("platform", "api_profile"), [("1.21.11", "yarn_1_21_11"), ("26.2", "mojang_26_2")])
def test_behaviors_and_food_resolve_to_capabilities(tmp_path: Path, platform: str, api_profile: str) -> None:
    contract = resolve_contract(tmp_path, _behavior_payload(), platform=platform)

    behaviors = {spec["owner_id"]: spec for spec in _specs(contract, "vertical_g_behavior_v1")}
    assert set(behaviors) == {"thunder_sword", "glow_pie", "frost_berry", "healing_pad"}
    assert behaviors["thunder_sword"]["behaviors"] == [
        {"trigger": "on_hit", "action": "lightning", "target": "target", "chance": 0.25},
    ]
    assert behaviors["thunder_sword"]["source_path"] == "src/main/java/examplemod/ThunderSwordItem.java"
    assert behaviors["healing_pad"]["owner"] == "block"
    assert behaviors["healing_pad"]["source_path"] == "src/main/java/examplemod/HealingPadBlock.java"
    assert {spec["api_profile"] for spec in behaviors.values()} == {api_profile}

    foods = {spec["item_id"]: spec for spec in _specs(contract, "vertical_g_food_v1")}
    assert set(foods) == {"glow_pie", "frost_berry"}
    assert foods["glow_pie"]["nutrition"] == 4 and foods["glow_pie"]["always_edible"] is True
    assert foods["frost_berry"]["model"] == "minecraft:apple"
    assert "on_eat needs food; the item became food" in foods["frost_berry"]["decisions"]

    items = {spec["item_id"]: spec for spec in _specs(contract, "vertical_b_resources_v1") if spec.get("creative_tab")}
    assert items["glow_pie"]["creative_tab"] == "food_and_drinks"
    assert items["thunder_sword"]["creative_tab"] == "combat"

    block = next(spec for spec in _specs(contract, "vertical_e_block_v1") if spec["block_id"] == "healing_pad")
    assert block["role"] == "plain"
    assert block["data_files"] == [
        "src/main/resources/data/examplemod/loot_table/blocks/healing_pad.json",
        "src/main/resources/data/minecraft/tags/block/mineable/pickaxe.json",
    ]


def test_equipment_cannot_be_eaten(tmp_path: Path) -> None:
    payload = _behavior_payload()
    payload["items"][0]["behaviors"].append({"trigger": "on_eat", "action": "heal"})
    contract = resolve_contract(tmp_path, payload)

    sword = next(spec for spec in _specs(contract, "vertical_g_behavior_v1") if spec["owner_id"] == "thunder_sword")
    assert [item["trigger"] for item in sword["behaviors"]] == ["on_hit"]
    assert "thunder_sword" not in {spec["item_id"] for spec in _specs(contract, "vertical_g_food_v1")}


def test_plain_block_files_drop_the_block_and_need_a_pickaxe() -> None:
    loot, tag = _plain_block_files("examplemod", "healing_pad")

    assert loot.content["pools"][0]["entries"] == [{"type": "minecraft:item", "name": "examplemod:healing_pad"}]
    assert tag.content == {"replace": False, "values": ["examplemod:healing_pad"]}
    assert json.dumps(loot.content)


def test_preparation_writes_plain_block_data_and_keeps_other_tag_values(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from pd_agent.product.fabric import FabricProductExecutionRunner

    contract = resolve_contract(tmp_path / "project", _behavior_payload())
    root = tmp_path / "workspace"
    tag = root / "src/main/resources/data/minecraft/tags/block/mineable/pickaxe.json"
    tag.parent.mkdir(parents=True)
    tag.write_text(json.dumps({"replace": False, "values": ["examplemod:sapphire_ore"]}), encoding="utf-8")

    FabricProductExecutionRunner._prepare_plain_blocks(None, contract, SimpleNamespace(project_root=root))

    loot = json.loads((root / "src/main/resources/data/examplemod/loot_table/blocks/healing_pad.json").read_text(encoding="utf-8"))
    assert loot["pools"][0]["entries"][0]["name"] == "examplemod:healing_pad"
    assert json.loads(tag.read_text(encoding="utf-8"))["values"] == ["examplemod:sapphire_ore", "examplemod:healing_pad"]


@pytest.mark.parametrize(("item", "texture"), [
    ({"item_id": "glow_pie", "food": {"model": "minecraft:golden_apple"}}, "minecraft:item/golden_apple"),
    ({"item_id": "frost_berry", "behaviors": [{"trigger": "on_eat", "action": "heal"}]}, "minecraft:item/apple"),
    ({"item_id": "thunder_sword", "equipment": {"family": "weapon", "subtype": "sword", "material": "diamond",
                                                "attack_damage": 3.0, "attack_speed": -2.4}}, "minecraft:item/diamond_sword"),
    ({"item_id": "blink_staff", "behaviors": [{"trigger": "on_use", "action": "teleport_forward"}]}, "minecraft:item/blaze_rod"),
    ({"item_id": "mystery_thing"}, "minecraft:item/iron_ingot"),
])
def test_items_without_a_look_get_a_vanilla_texture(tmp_path: Path, item: dict, texture: str) -> None:
    contract = resolve_contract(tmp_path, {"items": [{"declaration_key": "one", **item}]})

    spec = next(spec for spec in _specs(contract, "vertical_b_resources_v1") if "texture_strategy" in spec)
    assert spec["texture_strategy"] == "REUSE"
    assert spec["texture_reference"] == texture
