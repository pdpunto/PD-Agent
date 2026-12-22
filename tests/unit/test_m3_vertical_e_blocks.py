"""Vertical E lot E3: ore and storage blocks copying a vanilla block."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pd_agent.brain import FabricVerticalAKnowledgeSource, PreCodeKnowledgeNeedDeriver
from pd_agent.fabric.material_blocks import MATERIAL_BLOCK_API_PROFILES
from pd_agent.product.fabric import ProductFabricTaskContractError
from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_a_brain import LEGACY, MODERN
from tests.unit.test_m3_vertical_c_resolver import resolve_contract, three_family_payload

API = {"1.21.11": "yarn_1_21_11", "26.2": "mojang_26_2"}


def sapphire_payload() -> dict:
    return {
        "items": [{"declaration_key": "sapphire", "item_id": "sapphire", "assets": {"texture_strategy": "REUSE"}}],
        "blocks": [
            {"declaration_key": "sapphire-ore", "block_id": "sapphire_ore", "vanilla_block": "diamond_ore", "tint": "#2050C8"},
            {"declaration_key": "deepslate-sapphire-ore", "block_id": "deepslate_sapphire_ore", "vanilla_block": "deepslate_diamond_ore", "tint": "#2050C8"},
            {"declaration_key": "sapphire-block", "block_id": "sapphire_block", "vanilla_block": "diamond_block", "tint": "#2050C8"},
        ],
    }


def _block_specs(contract) -> dict[str, dict]:  # noqa: ANN001
    return {
        item.spec["block_id"]: item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_e_block_v1"
    }


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_blocks_resolve_with_role_tab_texture_and_paths(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path, sapphire_payload(), platform=platform)
    specs = _block_specs(contract)

    assert {block: spec["role"] for block, spec in specs.items()} == {
        "sapphire_ore": "ore", "deepslate_sapphire_ore": "ore", "sapphire_block": "storage",
    }
    assert {block: spec["creative_tab"] for block, spec in specs.items()} == {
        "sapphire_ore": "natural_blocks", "deepslate_sapphire_ore": "natural_blocks", "sapphire_block": "building_blocks",
    }
    ore = specs["sapphire_ore"]
    assert ore["api_profile"] == API[platform]
    assert ore["source_path"] == "src/main/java/examplemod/SapphireOreBlock.java"
    assert ore["texture_source"] == "minecraft:block/diamond_ore"
    assert ore["texture_reference"] == "examplemod:block/sapphire_ore"
    assert ore["resource_paths"]["item_definition"] == "src/main/resources/assets/examplemod/items/sapphire_ore.json"

    observations = next(item for item in contract.validation_requirements if item.kind == "minecraft").spec["observations"]
    ids = {item["observation_id"] for item in observations}
    assert {"vertical-e-block-registry-sapphire_ore", "vertical-e-item-registry-sapphire_ore", "vertical-e-block-item-sapphire_ore"} <= ids


@pytest.mark.parametrize(("block", "code"), [
    ({"declaration_key": "x", "block_id": "x", "vanilla_block": "stone"}, "INVALID_MATERIAL_BLOCK"),
    ({"declaration_key": "x", "block_id": "sapphire", "vanilla_block": "diamond_ore"}, "DUPLICATE_BLOCK_ID"),
])
def test_invalid_blocks_are_rejected(tmp_path: Path, block: dict, code: str) -> None:
    payload = sapphire_payload()
    payload["blocks"] = [block]
    with pytest.raises(ProductFabricTaskContractError) as error:
        resolve_contract(tmp_path, payload)
    assert error.value.code == code


def _write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _complete_block(root: Path, spec: dict) -> None:
    profile = MATERIAL_BLOCK_API_PROFILES[spec["api_profile"]]
    snippet = profile.snippet(spec["role"], spec["namespace"], spec["block_id"], spec["vanilla_block"])
    tab = "ItemGroups.NATURAL" if spec["role"] == "ore" else "ItemGroups.BUILDING_BLOCKS"
    name = spec["block_id"].upper()
    _write(root, spec["source_path"], f"{snippet}\nItemGroupEvents.modifyEntriesEvent({tab}).register(entries -> entries.add({name}_ITEM));\n")
    paths = spec["resource_paths"]
    model = f"examplemod:block/{spec['block_id']}"
    _write(root, paths["blockstate"], {"variants": {"": {"model": model}}})
    _write(root, paths["block_model"], {"parent": "minecraft:block/cube_all", "textures": {"all": spec["texture_reference"]}})
    _write(root, paths["item_definition"], {"model": {"type": "minecraft:model", "model": model}})
    lang = root / paths["lang"]
    current = json.loads(lang.read_text(encoding="utf-8")) if lang.exists() else {}
    _write(root, paths["lang"], {**current, f"block.examplemod.{spec['block_id']}": spec["display_name"]})
    _write(root, spec["texture_path"], b"png")


def _codes(root: Path, contract) -> set[str]:  # noqa: ANN001
    result = PreBuildWorkspaceValidator().validate(root, contract.to_dict())
    return {violation.code for violation in result.violations if violation.code.startswith("VERTICAL_E_")}


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_complete_blocks_pass_and_defects_are_reported(tmp_path: Path, platform: str) -> None:
    contract = resolve_contract(tmp_path / "resolve", sapphire_payload(), platform=platform)
    root = tmp_path / "project"
    _write(root, "build.gradle", 'dependencies { modImplementation "net.fabricmc.fabric-api:fabric-api:1" }')
    specs = _block_specs(contract)
    for spec in specs.values():
        _complete_block(root, spec)
    if platform == "26.2":
        for spec in specs.values():
            path = root / spec["source_path"]
            text = path.read_text(encoding="utf-8").replace("ItemGroupEvents.modifyEntriesEvent", "CreativeModeTabEvents.modifyOutputEvent")
            text = text.replace("ItemGroups.NATURAL", "CreativeModeTabs.NATURAL_BLOCKS").replace("ItemGroups.BUILDING_BLOCKS", "CreativeModeTabs.BUILDING_BLOCKS")
            path.write_text(text.replace("entries -> entries.add", "output -> output.accept"), encoding="utf-8")

    assert _codes(root, contract) == set()

    ore = specs["sapphire_ore"]
    source = root / ore["source_path"]
    full = "AbstractBlock.Settings.copy(" if platform == "1.21.11" else "BlockBehaviour.Properties.ofFullCopy("
    shallow = "AbstractBlock.Settings.copyShallow(" if platform == "1.21.11" else "BlockBehaviour.Properties.ofLegacyCopy("
    source.write_text(source.read_text(encoding="utf-8").replace(shallow, full), encoding="utf-8")
    (root / ore["resource_paths"]["item_definition"]).unlink()
    _write(root, ore["resource_paths"]["block_model"], {"parent": "minecraft:block/cube_all", "textures": {"all": "minecraft:block/diamond_ore"}})

    assert _codes(root, contract) == {
        "VERTICAL_E_FULL_COPY", "VERTICAL_E_REGISTRATION_MISSING",
        "VERTICAL_E_ITEM_DEFINITION_INVALID", "VERTICAL_E_BLOCK_MODEL_INVALID",
    }


def test_snippets_carry_vanilla_experience_per_platform() -> None:
    yarn = MATERIAL_BLOCK_API_PROFILES["yarn_1_21_11"]
    mojang = MATERIAL_BLOCK_API_PROFILES["mojang_26_2"]
    assert "new ExperienceDroppingBlock(UniformIntProvider.create(3, 7)" in yarn.snippet("ore", "m", "sapphire_ore", "diamond_ore")
    assert "new DropExperienceBlock(ConstantInt.of(0)" in mojang.snippet("ore", "m", "tin_ore", "iron_ore")
    assert ".useBlockDescriptionPrefix().setId(" in mojang.snippet("storage", "m", "tin_block", "iron_block")


def _needs(environment, payload):  # noqa: ANN001
    return PreCodeKnowledgeNeedDeriver().derive(json.dumps(payload), environment).needs


def test_brain_serves_vertical_e_domains_within_budget() -> None:
    from pd_agent.brain.models import KnowledgeRetrievalResult, KnowledgeRetrievalStatus
    from pd_agent.context.knowledge import KnowledgeContextSource, _context_bytes

    payload = sapphire_payload()
    payload["items"] += three_family_payload()["items"][1:]
    budget = KnowledgeContextSource().max_context_bytes
    for environment in (LEGACY, MODERN):
        needs = _needs(environment, payload)
        assert len(needs) == 8
        assert {"vertical_e_composition", "material_block_registration", "equipment_platform_api"} <= {need.query for need in needs}
        source = FabricVerticalAKnowledgeSource()
        total = 0
        for need in needs:
            result = source.resolve(need, offline=True)
            assert result.status.value == "SUCCESS", need.query
            item = result.items[0]
            total += _context_bytes(KnowledgeRetrievalResult(KnowledgeRetrievalStatus.SUCCESS, need, (item,)), item)
            if need.query == "material_block_registration":
                assert set(item.content["api"]["examples"]) == {"diamond_ore", "deepslate_diamond_ore", "diamond_block"}
        assert total <= budget, (environment.minecraft_version, total)
