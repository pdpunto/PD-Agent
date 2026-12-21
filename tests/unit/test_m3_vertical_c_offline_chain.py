from __future__ import annotations

from pathlib import Path

import pytest

from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_c_resolver import resolve_contract, three_family_payload

YARN = {
    "imports": "import net.minecraft.item.Item;\nimport net.minecraft.item.ToolMaterial;\n"
               "import net.minecraft.item.equipment.ArmorMaterials;\nimport net.minecraft.item.equipment.EquipmentType;\n",
    "pickaxe": "new Item.Settings().pickaxe(ToolMaterial.IRON, 1.0F, -2.8F)",
    "sword": "new Item.Settings().sword(ToolMaterial.IRON, 3.0F, -2.4F)",
    "helmet": "new Item.Settings().armor(ArmorMaterials.IRON, EquipmentType.HELMET)",
}
MOJANG = {
    "imports": "import net.minecraft.world.item.Item;\nimport net.minecraft.world.item.ToolMaterial;\n"
               "import net.minecraft.world.item.equipment.ArmorMaterials;\nimport net.minecraft.world.item.equipment.ArmorType;\n",
    "pickaxe": "new Item.Properties().pickaxe(ToolMaterial.IRON, 1.0F, -2.8F)",
    "sword": "new Item.Properties().sword(ToolMaterial.IRON, 3.0F, -2.4F)",
    "helmet": "new Item.Properties().humanoidArmor(ArmorMaterials.IRON, ArmorType.HELMET)",
}


def _write_sources(workspace: Path, api: dict[str, str], *, helmet: str | None = None) -> None:
    for item_id, key in (("ruby_pickaxe", "pickaxe"), ("ruby_sword", "sword"), ("ruby_helmet", "helmet")):
        class_name = "".join(part.capitalize() for part in item_id.split("_"))
        call = helmet if key == "helmet" and helmet is not None else api[key]
        path = workspace / "src/main/java/examplemod" / f"{class_name}Item.java"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"package examplemod;\n{api['imports']}public final class {class_name}Item {{\n"
            f'    static final Item ITEM = Registry.register(ITEM, "examplemod:{item_id}", new Item({call}));\n}}\n',
            encoding="utf-8",
        )


def _vertical_c_codes(contract, workspace: Path) -> set[str]:
    result = PreBuildWorkspaceValidator().validate(workspace, contract.to_dict())
    return {violation.code for violation in result.violations if violation.code.startswith("VERTICAL_C_")}


@pytest.mark.parametrize(("platform", "api"), [("1.21.11", YARN), ("26.2", MOJANG)])
def test_resolved_contract_accepts_platform_correct_sources(tmp_path: Path, platform: str, api: dict[str, str]) -> None:
    contract = resolve_contract(tmp_path, three_family_payload(), platform=platform)
    workspace = tmp_path / "workspace"
    _write_sources(workspace, api)
    assert _vertical_c_codes(contract, workspace) == set()


def test_resolved_contract_rejects_sources_for_the_other_platform(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, three_family_payload(), platform="26.2")
    workspace = tmp_path / "workspace"
    _write_sources(workspace, YARN)
    codes = _vertical_c_codes(contract, workspace)
    assert {"VERTICAL_C_API_PROFILE_MISMATCH", "VERTICAL_C_EQUIPMENT_CALL_MISSING"} <= codes


def test_resolved_contract_rejects_wrong_armor_slot(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, three_family_payload())
    workspace = tmp_path / "workspace"
    _write_sources(workspace, YARN, helmet="new Item.Settings().armor(ArmorMaterials.IRON, EquipmentType.BOOTS)")
    assert _vertical_c_codes(contract, workspace) == {"VERTICAL_C_SLOT_MISMATCH"}


def test_missing_equipment_sources_fail_before_build(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, three_family_payload())
    workspace = tmp_path / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    assert _vertical_c_codes(contract, workspace) == {"VERTICAL_C_SOURCE_MISSING"}
