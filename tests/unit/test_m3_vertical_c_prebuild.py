from __future__ import annotations

from pathlib import Path

import pytest

from pd_agent.core import ValidationStatus
from pd_agent.validation import PreBuildWorkspaceValidator

SOURCE_PATH = "src/main/java/demo/RubyItem.java"

YARN_TOOL = """package demo;
import net.minecraft.item.Item;
import net.minecraft.item.ToolMaterial;
public final class RubyItem {
    public static final Item RUBY_PICKAXE = register(new Item.Settings().pickaxe(ToolMaterial.IRON, 1.0F, -2.8F));
}
"""
YARN_SWORD = """package demo;
public final class RubyItem {
    static final Item RUBY_SWORD = register(new Item.Settings().sword(ToolMaterial.DIAMOND, 3.0F, -2.4F));
}
"""
YARN_ARMOR = """package demo;
import net.minecraft.item.equipment.ArmorMaterials;
import net.minecraft.item.equipment.EquipmentType;
public final class RubyItem {
    static final Item RUBY_HELMET = register(new Item.Settings().armor(ArmorMaterials.CHAIN, EquipmentType.HELMET));
}
"""
MOJANG_ARMOR = """package demo;
import net.minecraft.world.item.equipment.ArmorMaterials;
import net.minecraft.world.item.equipment.ArmorType;
public final class RubyItem {
    static final Item RUBY_HELMET = register(new Item.Properties().humanoidArmor(ArmorMaterials.CHAINMAIL, ArmorType.HELMET));
}
"""


def _spec(family: str, api_profile: str = "yarn_1_21_11", **semantic: object) -> dict[str, object]:
    defaults: dict[str, object] = (
        {"slot": "helmet", "material": "chain"}
        if family == "armor"
        else {"subtype": "pickaxe" if family == "tool" else "sword", "material": "iron", "attack_damage": 1.0, "attack_speed": -2.8}
    )
    return {
        "profile": "vertical_c_equipment_v1",
        "family": family,
        "namespace": "demo",
        "item_id": "ruby_item",
        "api_profile": api_profile,
        "source_path": SOURCE_PATH,
        **defaults,
        **semantic,
    }


def _validate(tmp_path: Path, source: str | None, spec: dict[str, object]):
    if source is not None:
        path = tmp_path / SOURCE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    contract = {"validation_requirements": [{"kind": "build", "spec": spec}]}
    return PreBuildWorkspaceValidator().validate(tmp_path, contract)


def _codes(result) -> set[str]:
    return {violation.code for violation in result.violations}


@pytest.mark.parametrize(
    ("source", "spec"),
    [
        (YARN_TOOL, _spec("tool")),
        (YARN_SWORD, _spec("weapon", material="diamond")),
        (YARN_ARMOR, _spec("armor")),
        (MOJANG_ARMOR, _spec("armor", api_profile="mojang_26_2")),
        (YARN_TOOL.replace("Item.Settings", "Item.Properties"), _spec("tool", api_profile="mojang_26_2")),
    ],
)
def test_valid_equipment_sources_pass(tmp_path: Path, source: str, spec: dict[str, object]) -> None:
    result = _validate(tmp_path, source, spec)
    assert result.status is ValidationStatus.PASS, result.violations


@pytest.mark.parametrize(
    ("source", "spec", "code"),
    [
        (None, _spec("tool"), "VERTICAL_C_SOURCE_MISSING"),
        (YARN_TOOL, _spec("tool", subtype="axe"), "VERTICAL_C_EQUIPMENT_CALL_MISSING"),
        (YARN_TOOL, _spec("tool", material="diamond"), "VERTICAL_C_MATERIAL_MISMATCH"),
        (YARN_ARMOR, _spec("armor", slot="boots"), "VERTICAL_C_SLOT_MISMATCH"),
        (YARN_ARMOR, _spec("armor", api_profile="mojang_26_2"), "VERTICAL_C_API_PROFILE_MISMATCH"),
        (MOJANG_ARMOR, _spec("armor"), "VERTICAL_C_API_PROFILE_MISMATCH"),
        (YARN_ARMOR, _spec("armor", api_profile="mojang_26_2"), "VERTICAL_C_MATERIAL_MISMATCH"),
        (YARN_TOOL, _spec("tool", api_profile="unknown"), "VERTICAL_C_SPEC_INVALID"),
        (YARN_TOOL, _spec("tool", source_path="../outside/RubyItem.java"), "VERTICAL_C_PATH_INVALID"),
    ],
)
def test_invalid_equipment_sources_fail_closed(tmp_path: Path, source: str | None, spec: dict[str, object], code: str) -> None:
    result = _validate(tmp_path, source, spec)
    assert result.status is ValidationStatus.REPAIRABLE_FAIL
    assert code in _codes(result)


def test_semantics_only_in_comments_do_not_count(tmp_path: Path) -> None:
    source = """package demo;
// new Item.Settings().pickaxe(ToolMaterial.IRON, 1.0F, -2.8F)
/* ToolMaterial.IRON */
public final class RubyItem { static final Item RUBY = register(new Item.Settings()); }
"""
    result = _validate(tmp_path, source, _spec("tool"))
    assert {"VERTICAL_C_EQUIPMENT_CALL_MISSING", "VERTICAL_C_MATERIAL_MISMATCH"} <= _codes(result)


def test_material_constant_requires_a_word_boundary(tmp_path: Path) -> None:
    source = YARN_TOOL.replace("ToolMaterial.IRON", "ToolMaterial.IRONWOOD")
    result = _validate(tmp_path, source, _spec("tool"))
    assert "VERTICAL_C_MATERIAL_MISMATCH" in _codes(result)
