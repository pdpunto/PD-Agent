from __future__ import annotations

import re
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
L11 = FIXTURES / "l11_minecraft_harness"
M26 = FIXTURES / "fabric_26_2_minecraft_harness"
JAVA = Path("src/main/java/dev/pdpunto/l11harness")
FORWARDED = ("EquipmentFamily", "EquipmentVariant", "EquipmentMaterial", "AttackDamage", "AttackSpeed")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_l11_harness_routes_equipment_semantics_to_the_probe() -> None:
    assert 'OBSERVATION_ITEM_EQUIPMENT_SEMANTICS = "ITEM_EQUIPMENT_SEMANTICS"' in _read(L11 / JAVA / "HarnessConfig.java")
    assert "return EquipmentSemanticsProbe.observe(config, identity);" in _read(L11 / JAVA / "HarnessRunner.java")
    assert '"EQUIPMENT_SEMANTICS_MISMATCH"' in _read(L11 / JAVA / "HarnessResult.java")


def test_26_2_harness_routes_equipment_semantics_to_the_probe() -> None:
    assert '"ITEM_EQUIPMENT_SEMANTICS"' in _read(M26 / JAVA / "HarnessConfig26_2.java")
    assert "EquipmentSemanticsProbe26_2.observe(config, identity)" in _read(M26 / JAVA / "L262HarnessMod.java")
    assert '"EQUIPMENT_SEMANTICS_MISMATCH"' in _read(M26 / JAVA / "HarnessResult26_2.java")


@pytest.mark.parametrize("harness", [L11, M26])
def test_harness_build_forwards_every_equipment_property(harness: Path) -> None:
    build = _read(harness / "build.gradle.kts")
    for name in FORWARDED:
        assert f'"{name}"' in build
    assert "-Dpd.agent.observation$name=$it" in build


@pytest.mark.parametrize(
    ("probe", "repair_call"),
    [(L11 / JAVA / "EquipmentSemanticsProbe.java", "getTagKey()"), (M26 / JAVA / "EquipmentSemanticsProbe26_2.java", "unwrapKey()")],
)
def test_probes_compare_against_vanilla_material_objects(probe: Path, repair_call: str) -> None:
    source = _read(probe)
    for accessor in ("material.durability()", "material.enchantmentValue()", "material.speed()",
                     "material.attackDamageBonus()", "material.defense().get(type)", "material.toughness()"):
        assert accessor in source
    assert repair_call in source
    checks = set(re.findall(r'record\("([a-z_]+)"', source))
    assert checks == {
        "registry_entry", "durability", "repair_tag", "enchantable", "tool_component", "tool_speed",
        "tool_correct_for_drops", "weapon_component", "attack_damage", "attack_speed", "equip_slot",
        "armor_defense", "armor_toughness",
    }
    # No hardcoded numeric material tables: only the tolerance mantissa and a zero accumulator.
    code = re.sub(r"//[^\n]*|/\*.*?\*/", "", source, flags=re.DOTALL)
    assert set(re.findall(r"\b\d+\.\d+", code)) == {"1.0", "0.0"}


def test_probe_material_vocabularies_match_python_vocabulary() -> None:
    from pd_agent.fabric.equipment import ARMOR_MATERIALS, TOOL_MATERIALS, TOOL_REFERENCE_BLOCKS

    for probe in (L11 / JAVA / "EquipmentSemanticsProbe.java", M26 / JAVA / "EquipmentSemanticsProbe26_2.java"):
        cases = set(re.findall(r'case "([a-z]+)" ->', _read(probe)))
        assert set(TOOL_MATERIALS) | set(ARMOR_MATERIALS) | set(TOOL_REFERENCE_BLOCKS) == cases
