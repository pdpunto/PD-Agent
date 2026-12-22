"""Vertical E lot E5: one material request expands to everything needed in survival."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from pd_agent.fabric.material_expansion import (
    MaterialExpansionError,
    VANILLA_TOOL_STATS,
    choose_model,
    default_tint,
    expand_material,
)
from pd_agent.fabric.vanilla_data import EQUIPMENT_PIECES, VanillaDataError, vanilla_material_data
from pd_agent.product.fabric import ProductFabricTaskContractError
from tests.unit.test_m3_vertical_c_resolver import resolve_contract
from tests.unit.test_m3_vertical_e_vanilla_data import _fake_jar


@pytest.mark.parametrize(("material", "model", "kind"), [
    ("sapphire", "diamond", "gem"),
    ("jade", "emerald", "gem"),
    ("tin", "copper", "metal"),
    ("silver", "gold", "metal"),
    ("titanium", "iron", "metal"),
    ("orichalcium", "iron", "metal"),  # unknown, reads as a metal
    ("xyloth", "diamond", "gem"),  # unknown, copied as a gem
])
def test_pd_agent_picks_the_model_itself(material: str, model: str, kind: str) -> None:
    chosen, reason = choose_model(material)

    assert (chosen.name, chosen.kind) == (model, kind)
    assert reason


def test_declared_kind_overrides_a_known_material_of_another_kind() -> None:
    assert choose_model("ruby", "metal")[0].name == "iron"
    with pytest.raises(MaterialExpansionError):
        choose_model("ruby", "liquid")


def test_unknown_tint_is_stable_and_a_color() -> None:
    assert default_tint("xyloth") == default_tint("xyloth")
    assert default_tint("sapphire") == "#1F4FD8"
    assert default_tint("xyloth").startswith("#") and len(default_tint("xyloth")) == 7


def test_gem_expands_to_complete_material() -> None:
    expansion = expand_material({"id": "sapphire"})
    items = {item["item_id"]: item for item in expansion.items}

    assert expansion.decision.model == "diamond" and expansion.decision.include == ("tools", "weapons", "armor")
    assert set(items) == {"sapphire", *(f"sapphire_{piece}" for piece in EQUIPMENT_PIECES)}
    assert items["sapphire"]["assets"] == {"texture_strategy": "DERIVE", "texture_reference": "minecraft:item/diamond", "tint": "#1F4FD8"}
    assert items["sapphire_pickaxe"]["equipment"] == {
        "family": "tool", "subtype": "pickaxe", "material": "diamond", "attack_damage": 1.0, "attack_speed": -2.8,
    }
    assert items["sapphire_sword"]["equipment"]["family"] == "weapon"
    assert items["sapphire_boots"]["equipment"] == {"family": "armor", "slot": "boots", "material": "diamond"}
    assert {block["block_id"]: block["vanilla_block"] for block in expansion.blocks} == {
        "sapphire_ore": "diamond_ore", "deepslate_sapphire_ore": "deepslate_diamond_ore", "sapphire_block": "diamond_block",
    }
    assert expansion.material_data[0]["equipment"] == list(EQUIPMENT_PIECES)


def test_metal_expands_raw_nugget_and_its_own_tier() -> None:
    expansion = expand_material({"id": "silver", "display_name": "Silver", "include": ["tools"]})
    items = {item["item_id"]: item for item in expansion.items}

    assert {"silver_ingot", "raw_silver", "silver_nugget", "silver_pickaxe", "silver_hoe"} <= set(items)
    assert "silver_sword" not in items and "silver_helmet" not in items
    assert items["raw_silver"]["display_name"] == "Raw Silver"
    assert items["silver_axe"]["assets"]["texture_reference"] == "minecraft:item/golden_axe"
    assert items["silver_axe"]["equipment"]["attack_damage"] == VANILLA_TOOL_STATS["gold"]["axe"][0]
    assert "raw_silver_block" in {block["block_id"] for block in expansion.blocks}


@pytest.mark.parametrize("request_value", [
    {"id": "Sapphire"}, {"id": "sapphire", "tint": "blue"}, {"id": "sapphire", "include": ["shields"]},
    {"id": "sapphire", "model": "obsidian"},
])
def test_invalid_material_requests_are_rejected(request_value: dict) -> None:
    with pytest.raises(MaterialExpansionError):
        expand_material(request_value)


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_material_request_resolves_one_contract(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path, {"material": {"id": "sapphire", "display_name": "Sapphire"}}, platform=platform)
    specs = [item.spec for item in contract.validation_requirements]
    data = next(spec for spec in specs if spec.get("profile") == "vertical_e_data_v1")

    assert data["material_decision"]["model"] == "diamond"
    assert data["equipment"] == list(EQUIPMENT_PIECES)
    assert {f"sapphire_{piece}" for piece in EQUIPMENT_PIECES} <= set(data["recipe_ids"])
    assert sum(1 for spec in specs if spec.get("profile") == "vertical_e_block_v1") == 3
    observations = next(item for item in contract.validation_requirements if item.kind == "minecraft").spec["observations"]
    recipes = {item["selector"]["recipe_id"] for item in observations if item["observation_type"] == "RECIPE_LOADED"}
    assert "examplemod:sapphire_pickaxe" in recipes and "examplemod:sapphire_helmet" in recipes


def test_invalid_material_request_fails_resolution(tmp_path: Path) -> None:
    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, {"material": {"id": "sapphire", "tint": "blue"}})
    assert error.value.code == "INVALID_VERTICAL_E_REQUEST"


def test_equipment_recipes_copy_the_vanilla_shape(tmp_path: Path) -> None:
    files = vanilla_material_data("diamond", "gemmod", "sapphire", [_fake_jar(tmp_path)], ("pickaxe",))
    recipe = next(item for item in files if item.target.endswith("recipe/sapphire_pickaxe.json"))

    assert recipe.content["key"] == {"#": "gemmod:sapphire", "|": "minecraft:stick"}
    assert recipe.content["pattern"] == ["###", " | ", " | "]
    assert recipe.content["result"] == {"id": "gemmod:sapphire_pickaxe"}


def test_equipment_recipe_with_unknown_ingredient_is_refused(tmp_path: Path) -> None:
    jar = _fake_jar(tmp_path)
    with zipfile.ZipFile(jar, "a") as archive:
        archive.writestr("data/minecraft/recipe/diamond_sword.json", json.dumps({
            "type": "minecraft:crafting_shaped", "key": {"#": "minecraft:diamond", "|": "minecraft:blaze_rod"},
            "pattern": ["#", "#", "|"], "result": {"id": "minecraft:diamond_sword"},
        }))
    with pytest.raises(VanillaDataError):
        vanilla_material_data("diamond", "gemmod", "sapphire", [jar], ("sword",))


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_brain_serves_vertical_e_for_a_real_material_contract(tmp_path: Path, platform: str) -> None:
    """The runtime derives needs from the whole contract text, which also mentions
    blocks, BlockItem, recipes and models: it must still be Vertical E, not Vertical A."""
    from pd_agent.brain import FabricVerticalAKnowledgeSource, PreCodeKnowledgeNeedDeriver
    from pd_agent.brain.models import KnowledgeRetrievalResult, KnowledgeRetrievalStatus
    from pd_agent.context.knowledge import KnowledgeContextSource, _context_bytes
    from tests.unit.test_m3_vertical_a_brain import LEGACY, MODERN

    contract = resolve_contract(tmp_path, {"material": {"id": "sapphire", "display_name": "Zafiro", "language": "es"}}, platform=platform)
    task_text = " ".join((contract.goal, *(item.description for item in contract.requirements)))
    signals = [*contract.required_capabilities, *(item.query for item in contract.knowledge_signals)]
    environment = LEGACY if platform == "1.21.11" else MODERN

    needs = PreCodeKnowledgeNeedDeriver().derive(
        task_text, environment, capability_signals=signals, metadata=contract.environment_constraints.to_dict(),
    ).needs

    assert all(need.id.startswith("pre-code:vertical-e:") for need in needs)
    assert {"material_block_registration", "material_world_generation", "equipment_platform_api"} <= {need.query for need in needs}
    source = FabricVerticalAKnowledgeSource()
    total = 0
    for need in needs:
        result = source.resolve(need, offline=True)
        assert result.status.value == "SUCCESS", need.query
        total += _context_bytes(KnowledgeRetrievalResult(KnowledgeRetrievalStatus.SUCCESS, need, (result.items[0],)), result.items[0])
    assert total <= KnowledgeContextSource().max_context_bytes, total
