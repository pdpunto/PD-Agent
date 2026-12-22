"""Vertical G lot G4: the Brain and the contract targets serve exact behavior code."""

from __future__ import annotations

import glob
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES
from tests.unit.test_m3_vertical_c_resolver import resolve_contract
from tests.unit.test_m3_vertical_g_prebuild import _payload


def _needs(contract, platform: str):  # noqa: ANN001
    from pd_agent.brain import PreCodeKnowledgeNeedDeriver
    from tests.unit.test_m3_vertical_a_brain import LEGACY, MODERN

    task_text = " ".join((contract.goal, *(item.description for item in contract.requirements)))
    signals = [*contract.required_capabilities, *(item.query for item in contract.knowledge_signals)]
    return PreCodeKnowledgeNeedDeriver().derive(
        task_text, LEGACY if platform == "1.21.11" else MODERN,
        capability_signals=signals, metadata=contract.environment_constraints.to_dict(),
    ).needs


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_brain_serves_vertical_g_for_a_real_behavior_contract(tmp_path: Path, platform: str) -> None:
    from pd_agent.brain import FabricVerticalAKnowledgeSource
    from pd_agent.brain.models import KnowledgeRetrievalResult, KnowledgeRetrievalStatus
    from pd_agent.context.knowledge import KnowledgeContextSource, _context_bytes

    contract = resolve_contract(tmp_path, _payload(), platform=platform)
    needs = _needs(contract, platform)

    assert len(needs) == 8
    assert all(need.id.startswith("pre-code:vertical-g:") for need in needs)
    queries = [need.query for need in needs]
    assert {"behavior_hooks", "behavior_actions", "food_components", "material_block_registration", "equipment_platform_api"} <= set(queries)
    source = FabricVerticalAKnowledgeSource()
    total = 0
    served = {}
    for need in needs:
        result = source.resolve(need, offline=True)
        assert result.status.value == "SUCCESS", need.query
        served[need.query] = result.items[0].content
        total += _context_bytes(KnowledgeRetrievalResult(KnowledgeRetrievalStatus.SUCCESS, need, (result.items[0],)), result.items[0])
    assert total <= KnowledgeContextSource().max_context_bytes, total

    hooks = served["behavior_hooks"]["api"]["hooks"]
    assert set(hooks) == {"item on_use", "item on_hit", "item on_eat", "block on_step", "block on_use"}
    actions = served["behavior_actions"]["api"]["actions"]
    assert set(actions) == {"lightning", "apply_effect", "teleport_forward"}
    hit_hook = "postHit" if platform == "1.21.11" else "hurtEnemy"
    assert hit_hook in hooks["item on_hit"]
    assert "EntityTypes.LIGHTNING_BOLT" in actions["lightning"] if platform == "26.2" else "EntityType.LIGHTNING_BOLT" in actions["lightning"]


def test_material_requests_without_behaviors_stay_vertical_e(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path, {"material": {"id": "sapphire"}})

    assert all(need.id.startswith("pre-code:vertical-e:") for need in _needs(contract, "1.21.11"))


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_contract_targets_list_the_exact_methods(tmp_path: Path, platform: str) -> None:
    from pd_agent.context.sources import _contract_targets_summary

    contract = resolve_contract(tmp_path, _payload(), platform=platform)
    summary = _contract_targets_summary(contract)

    if platform == "1.21.11":
        assert "public void postHit(ItemStack stack, LivingEntity target, LivingEntity attacker)" in summary
        assert "if (server.getRandom().nextFloat() < 0.25F)" in summary
        assert "StatusEffects.NIGHT_VISION, 2400, 0" in summary
        assert "user.getItemCooldownManager().set(stack, 20);" in summary
        assert ".food(FoodComponents.GOLDEN_APPLE, ConsumableComponents.GOLDEN_APPLE)" in summary
        assert "public void onSteppedOn(" in summary
    else:
        assert "public void hurtEnemy(" in summary and "MobEffects.REGENERATION, 100, 0" in summary
        assert ".food(Foods.GOLDEN_APPLE, Consumables.GOLDEN_APPLE)" in summary
    assert "is registered as new HealingPadBlock(...)" in summary


def test_prebuild_message_carries_the_missing_method(tmp_path: Path) -> None:
    from pd_agent.validation import PreBuildWorkspaceValidator
    from tests.unit.test_m3_vertical_g_prebuild import PAD, YARN, _write_sources

    contract = resolve_contract(tmp_path / "resolve", _payload())
    sources = dict(YARN)
    sources[PAD] = sources[PAD].replace("public void onSteppedOn(", "public void onWalked(")
    _write_sources(tmp_path / "project", sources)
    result = PreBuildWorkspaceValidator().validate(tmp_path / "project", contract.to_dict())

    message = next(item.message for item in result.violations if item.code == "VERTICAL_G_HOOK_MISSING")
    assert "living.addStatusEffect(new StatusEffectInstance(StatusEffects.REGENERATION, 100, 0));" in message


# --- Compile every rendered hook and action against the real game jars -------------

_ROOT = Path(__file__).resolve().parents[2]
_R119 = Path("C:/dev/pruebas/pd-agent-r119-gradle-home-final-335e8c91702b485c9138f0645f3d5845")
_PLATFORMS = {
    "yarn_1_21_11": {
        "jar": _ROOT / "tests/fixtures/l11_minecraft_harness/.gradle/loom-cache/minecraftMaven/net/minecraft",
        "libs": Path.home() / ".gradle/caches/modules-2/files-2.1",
        "fabric": _ROOT / "tests/fixtures/l11_minecraft_harness/.gradle/loom-cache/remapped_mods",
        "javac": Path("C:/Program Files/Eclipse Adoptium/jdk-21.0.11.10-hotspot/bin/javac.exe"),
        "settings": "Item.Settings", "block_settings": "AbstractBlock.Settings",
    },
    "mojang_26_2": {
        "jar": _ROOT / "tests/fixtures/fabric_26_2_minecraft_harness/.gradle/loom-cache/minecraftMaven/net/minecraft",
        "libs": _R119 / "caches/modules-2/files-2.1",
        "fabric": _R119 / "caches/modules-2/files-2.1/net.fabricmc.fabric-api",
        "javac": Path("C:/Program Files/Eclipse Adoptium/jdk-25.0.4.101-hotspot/bin/javac.exe"),
        "settings": "Item.Properties", "block_settings": "BlockBehaviour.Properties",
    },
}
_LIBRARY_GROUPS = (
    "com.mojang", "com.google.guava", "it.unimi.dsi", "com.google.code.gson", "org.joml", "org.slf4j",
    "io.netty", "org.apache.logging.log4j", "org.jspecify", "org.jetbrains", "org.apache.commons",
)


def _jars(root: Path, pattern: str) -> list[str]:
    return [path for path in glob.glob(str(root / pattern), recursive=True) if not path.endswith("-sources.jar")]


@pytest.mark.parametrize("api_profile", sorted(_PLATFORMS))
def test_every_rendered_hook_and_action_compiles_against_the_game(tmp_path: Path, api_profile: str) -> None:
    platform = _PLATFORMS[api_profile]
    game = [path for path in _jars(platform["jar"], "**/minecraft-merged-*.jar") if ".backup" not in path]
    if not game or not Path(platform["javac"]).is_file() or not platform["libs"].is_dir():
        pytest.skip("game jars or JDK not available on this machine")
    libs = [jar for group in _LIBRARY_GROUPS for jar in _jars(platform["libs"], f"{group}/**/*.jar")]
    libs += _jars(platform["fabric"], "**/*.jar")
    profile = BEHAVIOR_API_PROFILES[api_profile]
    every = [
        {"action": "apply_effect", "effect": "minecraft:night_vision", "seconds": 30, "level": 2, "target": "self"},
        {"action": "heal", "amount": 4, "target": "self"},
        {"action": "launch", "strength": 1.5, "target": "self"},
    ]
    hit = [
        *every[:2],
        {"action": "apply_effect", "effect": "minecraft:poison", "seconds": 5, "level": 1, "target": "target", "chance": 0.5},
        {"action": "damage", "amount": 6, "target": "target"},
        {"action": "ignite", "seconds": 4, "target": "target"},
        {"action": "lightning", "target": "target", "chance": 0.25},
        {"action": "launch", "strength": 1.0, "target": "target"},
    ]

    def tagged(items: list[dict], trigger: str) -> list[dict]:
        return [{**item, "trigger": trigger} for item in items]

    item_hooks = "\n".join((
        profile.render_hook("item", "on_use", tagged([*every, {"action": "teleport_forward", "blocks": 8}], "on_use"), 2.0),
        profile.render_hook("item", "on_hit", tagged(hit, "on_hit")),
        profile.render_hook("item", "on_eat", tagged(every, "on_eat")),
    ))
    block_hooks = "\n".join((
        profile.render_hook("block", "on_step", tagged(every, "on_step")),
        profile.render_hook("block", "on_use", tagged(every, "on_use")),
    ))
    imports = "\n".join(f"import {name};" for name in profile.imports)
    settings = platform["settings"]
    source = tmp_path / "probe"
    source.mkdir()
    (source / "ProbeItem.java").write_text(
        f"package probe;\n{imports}\npublic class ProbeItem extends Item {{\n"
        f"public ProbeItem({settings} settings) {{ super(settings); }}\n"
        f"static {settings} APPLE = new {settings}(){profile.food_call('minecraft:golden_apple')};\n"
        f"static {settings} BREAD = new {settings}(){profile.food_call('minecraft:bread')};\n{item_hooks}\n}}\n",
        encoding="utf-8",
    )
    (source / "ProbeBlock.java").write_text(
        f"package probe;\n{imports}\npublic class ProbeBlock extends Block {{\n"
        f"public ProbeBlock({platform['block_settings']} settings) {{ super(settings); }}\n{block_hooks}\n}}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [str(platform["javac"]), "-nowarn", "-proc:none", "-cp", os.pathsep.join([game[0], *libs]),
         "-d", str(tmp_path / "classes"), str(source / "ProbeItem.java"), str(source / "ProbeBlock.java")],
        capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stderr[-4000:]
    shutil.rmtree(tmp_path / "classes", ignore_errors=True)
