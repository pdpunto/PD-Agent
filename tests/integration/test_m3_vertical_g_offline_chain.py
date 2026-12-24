"""Vertical G lot G7: offline chain from the request to the completion gate."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from pd_agent.artifacts import ArtifactValidator
from pd_agent.brain import FabricBrainOrchestrator, FabricVerticalAKnowledgeSource, KnowledgeService
from pd_agent.build import FabricBuildOrchestrator
from pd_agent.core import (
    BuildResult,
    RunState,
    TaskProgressLedger,
    artifact_identity_from_result,
    compute_source_revision,
)
from pd_agent.fabric import FabricNormalOrchestrator
from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES
from pd_agent.fabric.material_blocks import MATERIAL_BLOCK_API_PROFILES
from pd_agent.fabric.platform import knowledge_environment_from_constraints
from pd_agent.minecraft import MinecraftObservationStatus, MinecraftObservationType, ObservationResult
from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.product.fabric import _plain_block_files
from pd_agent.product.player_guide import player_guide
from pd_agent.validation import CompletionGate, PreBuildWorkspaceValidator, ProductiveMinecraftFunctionalValidator
from tests.fixtures.artifact_projects import write_manifest_jar
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task

PAYLOAD = {
    "items": [{
        "declaration_key": "glow-pie", "item_id": "glow_pie", "display_name": "Glow Pie",
        "assets": {"texture_strategy": "REUSE", "texture_reference": "minecraft:item/pumpkin_pie"},
        "food": {"model": "minecraft:golden_apple"},
        "behaviors": [{"trigger": "on_eat", "action": "apply_effect", "effect": "night_vision", "seconds": 120}],
    }],
    "blocks": [{
        "declaration_key": "healing-pad", "block_id": "healing_pad", "display_name": "Healing Pad", "vanilla_block": "smooth_stone",
        "behaviors": [{"trigger": "on_step", "action": "apply_effect", "effect": "regeneration", "seconds": 5}],
    }],
}


def _write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _specs(contract, profile: str) -> list[dict]:  # noqa: ANN001
    return [dict(item.spec) for item in contract.validation_requirements if item.spec.get("profile") == profile]


def _materialize_workspace(root: Path, contract) -> None:  # noqa: ANN001
    """What a correct agent writes: the rendered hooks, the food call and the registrations."""
    behavior = BEHAVIOR_API_PROFILES["yarn_1_21_11"]
    behaviors = {spec["owner_id"]: spec for spec in _specs(contract, "vertical_g_behavior_v1")}
    food = _specs(contract, "vertical_g_food_v1")[0]
    item = next(spec for spec in _specs(contract, "vertical_b_resources_v1") if spec.get("source_path"))
    block = _specs(contract, "vertical_e_block_v1")[0]
    _write(root, "build.gradle", 'dependencies { modImplementation "net.fabricmc.fabric-api:fabric-api:${fabric_api_version}" }')

    pie_hook = behavior.render_hook("item", "on_eat", behaviors["glow_pie"]["behaviors"], None)
    _write(root, item["source_path"], "\n".join([
        "public class GlowPieItem extends Item {",
        '    public static final RegistryKey<Item> KEY = RegistryKey.of(RegistryKeys.ITEM, Identifier.of("examplemod", "glow_pie"));',
        "    public static final Item GLOW_PIE = Registry.register(Registries.ITEM, KEY, new GlowPieItem(new Item.Settings()"
        f"{behavior.food_call(food['model'])}.registryKey(KEY)));",
        "    public GlowPieItem(Item.Settings settings) { super(settings); }",
        pie_hook,
        "    public static void init() {",
        "        ItemGroupEvents.modifyEntriesEvent(ItemGroups.FOOD_AND_DRINK).register(entries -> entries.add(GLOW_PIE));",
        "    }",
        "}",
    ]))
    _write(root, "src/main/resources/assets/examplemod/models/item/glow_pie.json", {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/pumpkin_pie"}})
    _write(root, "src/main/resources/assets/examplemod/items/glow_pie.json", {"model": {"type": "minecraft:model", "model": "examplemod:item/glow_pie"}})

    snippet = MATERIAL_BLOCK_API_PROFILES[block["api_profile"]].snippet("plain", "examplemod", "healing_pad", "smooth_stone")
    _write(root, block["source_path"], "\n".join([
        "public class HealingPadBlock extends Block {",
        snippet.replace("new Block(", "new HealingPadBlock(", 1),
        "    public HealingPadBlock(AbstractBlock.Settings settings) { super(settings); }",
        behavior.render_hook("block", "on_step", behaviors["healing_pad"]["behaviors"], None),
        "    public static void init() {",
        "        ItemGroupEvents.modifyEntriesEvent(ItemGroups.BUILDING_BLOCKS).register(entries -> entries.add(HEALING_PAD_ITEM));",
        "    }",
        "}",
    ]))
    paths = block["resource_paths"]
    model = "examplemod:block/healing_pad"
    _write(root, paths["blockstate"], {"variants": {"": {"model": model}}})
    _write(root, paths["block_model"], {"parent": "minecraft:block/cube_all", "textures": {"all": block["texture_reference"]}})
    _write(root, paths["item_definition"], {"model": {"type": "minecraft:model", "model": model}})
    if block.get("texture_path"):
        _write(root, block["texture_path"], b"png")
    for data in _plain_block_files("examplemod", "healing_pad"):
        target = data.target if data.target.startswith("src/") else f"src/main/resources/{data.target}"
        _write(root, target, data.content)
    _write(root, "src/main/resources/assets/examplemod/lang/en_us.json", {
        "item.examplemod.glow_pie": "Glow Pie", "block.examplemod.healing_pad": "Healing Pad",
    })
    _write(root, "src/main/resources/fabric.mod.json", {
        "schemaVersion": 1, "id": "examplemod", "version": "1", "entrypoints": {"main": ["examplemod.ExampleMod"]},
    })
    _write(root, "src/main/java/examplemod/ExampleMod.java", "\n".join([
        "public final class ExampleMod implements ModInitializer {",
        "    public void onInitialize() { GlowPieItem.init(); HealingPadBlock.init(); }",
        "}",
    ]))


class _PassingRuntime:
    def run(self, spec, **kwargs):  # noqa: ANN001
        del kwargs
        actual = {
            MinecraftObservationType.REGISTRY_ENTRY_PRESENT: {"present": True},
            MinecraftObservationType.BEHAVIOR_SEMANTICS: {"semantics_match": True, "checks": []},
        }
        observations = tuple(
            ObservationResult(
                observation_id=request.observation_id,
                observation_type=request.observation_type,
                status=MinecraftObservationStatus.PASS,
                expected=request.expected,
                actual=actual.get(request.observation_type, {"present": True}),
                evidence_refs=(),
            )
            for request in spec.observation_requests
        )
        return SimpleNamespace(status="PASS", observations=observations)


def _contract(tmp_path: Path):  # noqa: ANN202
    project, _task, snapshot = _records(tmp_path)
    contract = ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, PAYLOAD), snapshot)
    return contract, snapshot


def test_vertical_g_offline_chain_composes_and_completes(tmp_path: Path) -> None:
    contract, snapshot = _contract(tmp_path)
    root = snapshot.project_root
    _materialize_workspace(root, contract)

    environment = knowledge_environment_from_constraints(contract.environment_constraints)
    brain = FabricBrainOrchestrator(
        knowledge_service=KnowledgeService((FabricVerticalAKnowledgeSource(),))
    ).prepare(contract=contract, environment=environment, brain_enabled=True)
    assert all(need.id.startswith("pre-code:vertical-g:") for need in brain.needs)

    prebuild = PreBuildWorkspaceValidator().validate(root, contract)
    assert prebuild.status.value == "PASS", prebuild.violations

    required_entries = FabricBuildOrchestrator()._required_artifact_entries(contract)
    jar = write_manifest_jar(
        root / "build/libs/integrated.jar",
        manifest=json.dumps({"schemaVersion": 1, "id": "examplemod", "version": "1", "environment": "*"}),
        extra_files={entry: "{}" for entry in required_entries},
        mtime=datetime.now(timezone.utc),
    )
    artifact_result = ArtifactValidator().validate(
        snapshot,
        BuildResult(attempt=1, command_display="build", cwd=root, started_at=datetime.now(timezone.utc), duration_seconds=0, exit_code=0, stdout_log="", stderr_log=""),
        required_entries=required_entries,
    )
    assert artifact_result.classification == "VALID"
    assert artifact_result.path == jar

    source = compute_source_revision(root)
    state = RunState(
        project_root=root,
        task_contract=contract,
        task=contract.task_id,
        progress_ledger=TaskProgressLedger(contract_identity=contract.identity()),
        source_revision=source,
        build_results=(SimpleNamespace(attempt=1, success=True),),
        changed_files=tuple(item.path for item in contract.mutation_expectations if item.role == "source" and item.path),
    )
    state.build_identities = (SimpleNamespace(
        build_attempt_id="build-1", source_revision=source.revision,
        contract_identity=contract.identity(), result_ref="builds/1", success=True,
        is_current=lambda **kwargs: True,
    ),)
    state.artifact_identity = artifact_identity_from_result(
        artifact_result,
        producing_build_attempt_id="build-1",
        source_revision=source.revision,
        contract_identity=contract.identity(),
    )
    state.artifact_result = artifact_result
    FabricNormalOrchestrator(
        provider=None, build_runner=None, artifact_validator=None, context_manager=None
    )._reconcile_requirement_progress(state, contract)

    validator = ProductiveMinecraftFunctionalValidator(contract=contract, runner=_PassingRuntime())
    validator.bind_run_state(state)
    runtime = validator.validate(root, artifact_result, contract, state.run_id)
    assert runtime.status.value == "PASS"
    observations = next(item for item in contract.validation_requirements if item.kind == "minecraft").spec["observations"]
    behavior_ids = sorted(item["selector"]["owner_id"] for item in observations if item["observation_type"] == "BEHAVIOR_SEMANTICS")
    assert behavior_ids == ["examplemod:glow_pie", "examplemod:healing_pad"]

    completion = CompletionGate().evaluate(contract, state.progress_ledger, state)
    assert completion.complete, completion

    guide = player_guide(json.loads(contract.goal), root)
    assert guide is not None and "- Eat it: gives you Night Vision I for 2 min." in guide


def test_vertical_g_offline_chain_reports_a_missing_hook(tmp_path: Path) -> None:
    contract, snapshot = _contract(tmp_path)
    _materialize_workspace(snapshot.project_root, contract)
    pad = snapshot.project_root / _specs(contract, "vertical_e_block_v1")[0]["source_path"]
    pad.write_text(pad.read_text(encoding="utf-8").replace("onSteppedOn", "onLanded"), encoding="utf-8")

    prebuild = PreBuildWorkspaceValidator().validate(snapshot.project_root, contract)

    assert prebuild.status.value == "REPAIRABLE_FAIL"
    assert {violation.code for violation in prebuild.violations} == {"VERTICAL_G_HOOK_MISSING"}
