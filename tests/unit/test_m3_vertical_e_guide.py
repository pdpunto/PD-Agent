"""Vertical E lot E6b: the player guide delivered next to the jar."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pd_agent.fabric.material_expansion import MaterialExpansionError, expand_material
from pd_agent.product.delivery import DeliveryService
from pd_agent.product.player_guide import GUIDE_MARKER, delivered_guide, material_player_guide, write_player_guide
from tests.unit.test_m3_vertical_c_resolver import resolve_contract

_PLACED = {
    "feature": "gemmod:ore_sapphire_small",
    "placement": [
        {"type": "minecraft:count", "count": 7},
        {"type": "minecraft:height_range", "height": {
            "type": "minecraft:trapezoid", "min_inclusive": {"above_bottom": -80}, "max_inclusive": {"above_bottom": 80},
        }},
    ],
}
_PICKAXE = {
    "type": "minecraft:crafting_shaped", "key": {"#": "minecraft:stick", "X": "gemmod:sapphire"},
    "pattern": ["XXX", " # ", " # "], "result": {"id": "gemmod:sapphire_pickaxe", "count": 1},
}
_FROM_BLOCK = {
    "type": "minecraft:crafting_shapeless", "ingredients": ["gemmod:sapphire_block"],
    "result": {"id": "gemmod:sapphire", "count": 9},
}


def _goal(tmp_path: Path, request: dict) -> dict:
    contract = resolve_contract(tmp_path / "project", {"material": request})
    goal = json.loads(contract.goal)
    root = tmp_path / "mod"
    data = root / "src/main/resources/data/gemmod"
    (data / "worldgen/placed_feature").mkdir(parents=True)
    (data / "recipe").mkdir(parents=True)
    (data / "worldgen/placed_feature/ore_sapphire.json").write_text(json.dumps(_PLACED), encoding="utf-8")
    (data / "recipe/sapphire_pickaxe.json").write_text(json.dumps(_PICKAXE), encoding="utf-8")
    (data / "recipe/sapphire.json").write_text(json.dumps(_FROM_BLOCK), encoding="utf-8")
    return goal


def test_spanish_request_keeps_english_in_en_us_and_adds_es_es_names() -> None:
    expansion = expand_material({"id": "tin", "display_name": "Estaño", "language": "es"})
    english = {item["item_id"]: item["display_name"] for item in expansion.items}
    english.update({block["block_id"]: block["display_name"] for block in expansion.blocks})
    spanish = {entry["id"]: entry["name"] for entry in expansion.material_data[0]["translations"]}

    # en_us (what the agent writes) stays English, so an English game shows English names.
    assert english["tin_ingot"] == "Tin Ingot" and english["deepslate_tin_ore"] == "Deepslate Tin Ore"
    assert spanish["tin_ingot"] == "Lingote de estaño" and spanish["raw_tin"] == "Estaño en bruto"
    assert spanish["tin_pickaxe"] == "Pico de estaño" and spanish["tin_leggings"] == "Grebas de estaño"
    assert spanish["deepslate_tin_ore"] == "Mena de estaño de pizarra profunda"
    assert {entry["locale"] for entry in expansion.material_data[0]["translations"]} == {"es_es"}
    assert set(spanish) == set(english)
    assert "translations" not in expand_material({"id": "tin"}).material_data[0]
    assert expansion.decision.language == "es" and expansion.decision.display_name == "Estaño"
    with pytest.raises(MaterialExpansionError):
        expand_material({"id": "tin", "language": "fr"})


def test_spanish_guide_covers_finding_mining_smelting_recipes_and_stats(tmp_path: Path) -> None:
    goal = _goal(tmp_path, {"id": "sapphire", "display_name": "Zafiro", "language": "es"})

    guide = material_player_guide(goal, tmp_path / "mod")

    assert guide is not None and guide.startswith(GUIDE_MARKER)
    assert "# Zafiro: guía del jugador" in guide
    assert "Mena de zafiro, Mena de zafiro de pizarra profunda" in guide
    assert "Capas: desde Y -64 hasta Y 16." in guide and "Y -64" in guide
    assert "pico de hierro o mejor" in guide
    assert "Sin Toque de seda suelta Zafiro" in guide and "Con Toque de seda suelta la mena" in guide
    assert "### Pico de zafiro" in guide and "X X X\n. # .\n. # ." in guide and "`#` = Palo" in guide
    assert "En cualquier posición: 1 × Bloque de zafiro." in guide and "Da 9." in guide
    # Shown in-game: 1 + diamond bonus 3 + piece damage; 4 + piece speed.
    assert "| Espada de zafiro | 7 | 1.6 | 1561 |" in guide
    assert "| Peto de zafiro | 8 | 2 | 528 |" in guide
    # Material and blocks come before the equipment, as in the game.
    assert guide.index("### Zafiro") < guide.index("### Pico de zafiro")


def test_english_is_the_default_language(tmp_path: Path) -> None:
    guide = material_player_guide(_goal(tmp_path, {"id": "sapphire"}), tmp_path / "mod")

    assert guide is not None
    assert "# Sapphire: player guide" in guide and "Pickaxe needed: iron or better." in guide
    assert "| Sapphire Sword | 7 | 1.6 | 1561 |" in guide


def test_request_without_material_has_no_guide(tmp_path: Path) -> None:
    assert material_player_guide({"items": [], "recipes": []}, tmp_path) is None


def test_guide_is_written_next_to_the_jar_and_never_overwrites_a_foreign_readme(tmp_path: Path) -> None:
    goal = _goal(tmp_path, {"id": "sapphire"})
    jar = tmp_path / "mod/build/libs/gemmod.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"jar")

    guide = write_player_guide(goal, tmp_path / "mod", jar)
    assert guide == jar.parent / "README.md" and delivered_guide(jar) == guide

    # A later request without a material removes PD Agent's own guide only.
    assert write_player_guide({"items": []}, tmp_path / "mod", jar) is None
    assert not guide.exists()
    guide.write_text("my notes\n", encoding="utf-8")
    assert write_player_guide(goal, tmp_path / "mod", jar) is None
    assert guide.read_text(encoding="utf-8") == "my notes\n" and delivered_guide(jar) is None


def test_delivery_writes_the_guide_and_never_fails_because_of_it(tmp_path: Path) -> None:
    goal = _goal(tmp_path, {"id": "sapphire"})
    jar = tmp_path / "mod/build/libs/gemmod.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(b"jar")
    state = SimpleNamespace(task_contract=SimpleNamespace(goal=json.dumps(goal)), project_root=tmp_path / "mod")
    service = DeliveryService.__new__(DeliveryService)
    service.storage = SimpleNamespace(read_run_state=lambda run_id: state)

    service._write_guide(SimpleNamespace(run_id="run"), jar)
    assert delivered_guide(jar) is not None

    broken = SimpleNamespace(task_contract=SimpleNamespace(goal="{not json"), project_root=tmp_path / "mod")
    service.storage = SimpleNamespace(read_run_state=lambda run_id: broken)
    service._write_guide(SimpleNamespace(run_id="run"), jar)  # no exception


def test_spanish_contract_ships_an_es_es_lang_file_written_by_pd_agent(tmp_path: Path) -> None:
    from pd_agent.product.fabric import _write_translations

    contract = resolve_contract(tmp_path / "p", {"material": {"id": "sapphire", "display_name": "Zafiro", "language": "es"}})
    spec = next(item.spec for item in contract.validation_requirements if item.spec.get("profile") == "vertical_e_data_v1")
    assert "src/main/resources/assets/examplemod/lang/es_es.json" in spec["data_files"]

    root = tmp_path / "mod"
    lang = root / "src/main/resources/assets/examplemod/lang/es_es.json"
    lang.parent.mkdir(parents=True)
    lang.write_text('{"item.examplemod.other": "Otro"}', encoding="utf-8")
    _write_translations(spec["translations"], "examplemod", root)

    values = json.loads(lang.read_text(encoding="utf-8"))
    assert values["item.examplemod.other"] == "Otro"  # existing entries are kept
    assert values["item.examplemod.sapphire_pickaxe"] == "Pico de zafiro"
    assert values["block.examplemod.deepslate_sapphire_ore"] == "Mena de zafiro de pizarra profunda"
