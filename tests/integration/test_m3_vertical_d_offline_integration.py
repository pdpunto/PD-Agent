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
from pd_agent.fabric.platform import knowledge_environment_from_constraints
from pd_agent.fabric.textures import materialize_derived_textures
from pd_agent.minecraft import MinecraftObservationStatus, MinecraftObservationType, ObservationResult
from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.validation import CompletionGate, PreBuildWorkspaceValidator, ProductiveMinecraftFunctionalValidator
from tests.fixtures.artifact_projects import write_manifest_jar
from tests.unit.test_m3_vertical_d_prebuild import YARN_CLIENT, YARN_ENTITY
from tests.unit.test_m3_vertical_d_resolver import ruby_zombie_payload
from tests.unit.test_product_fabric_execution import _records, _vertical_b_task


def _write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _materialize_workspace(root: Path, contract) -> None:  # noqa: ANN001
    entity = next(item.spec for item in contract.validation_requirements if item.spec.get("profile") == "vertical_d_entity_v1")
    item = next(
        item.spec for item in contract.validation_requirements
        if item.spec.get("profile") == "vertical_b_resources_v1" and item.spec.get("source_path")
    )
    _write(root, "build.gradle", 'dependencies { modImplementation "net.fabricmc.fabric-api:fabric-api:${fabric_api_version}" }')
    _write(root, item["source_path"], (
        'Item RUBY = Registry.register(Registries.ITEM, Identifier.of("examplemod", "ruby"), new Item(new Item.Settings()));\n'
        "ItemGroupEvents.modifyEntriesEvent(ItemGroups.INGREDIENTS).register(entries -> entries.add(RUBY));"
    ))
    _write(root, "src/main/resources/assets/examplemod/models/item/ruby.json", {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/iron_ingot"}})
    _write(root, "src/main/resources/assets/examplemod/items/ruby.json", {"model": {"type": "minecraft:model", "model": "examplemod:item/ruby"}})
    _write(root, entity["source_path"], YARN_ENTITY)
    _write(root, entity["client_source_path"], YARN_CLIENT)
    _write(root, "src/main/resources/fabric.mod.json", {
        "schemaVersion": 1, "id": "examplemod", "version": "1",
        "entrypoints": {"main": ["examplemod.ExamplemodMod"], "client": ["examplemod.ExamplemodClient"]},
    })
    _write(root, "src/main/resources/assets/examplemod/lang/en_us.json", {
        "item.examplemod.ruby": "Ruby",
        "entity.examplemod.ruby_zombie": "Ruby Zombie",
        "item.examplemod.ruby_zombie_spawn_egg": "Ruby Zombie Spawn Egg",
    })
    _write(root, entity["loot_table_path"], {
        "type": "minecraft:entity",
        "pools": [
            {"rolls": 1, "entries": [{"type": "minecraft:item", "name": drop["item_id"]}]}
            for drop in entity["drops"]
        ],
    })
    egg = entity["spawn_egg_texture"]
    _write(root, egg["item_model_path"], {"parent": "minecraft:item/generated", "textures": {"layer0": egg["texture_reference"]}})
    _write(root, egg["item_definition_path"], {"model": {"type": "minecraft:model", "model": "examplemod:item/ruby_zombie_spawn_egg"}})


class _PassingRuntime:
    def run(self, spec, **kwargs):  # noqa: ANN001
        del kwargs
        actual = {
            MinecraftObservationType.REGISTRY_ENTRY_PRESENT: {"present": True},
            MinecraftObservationType.ENTITY_SEMANTICS: {"semantics_match": True, "checks": []},
        }
        observations = tuple(
            ObservationResult(
                observation_id=request.observation_id,
                observation_type=request.observation_type,
                status=MinecraftObservationStatus.PASS,
                expected=request.expected,
                actual=actual[request.observation_type],
                evidence_refs=(),
            )
            for request in spec.observation_requests
        )
        return SimpleNamespace(status="PASS", observations=observations)


def test_vertical_d_offline_chain_composes_and_completes(tmp_path: Path) -> None:
    project, _task, snapshot = _records(tmp_path)
    contract = ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, ruby_zombie_payload()), snapshot)
    root = snapshot.project_root

    derived = materialize_derived_textures(contract, root, minecraft_version="1.21.11", search_roots=())
    assert sorted(item.texture_path for item in derived) == [
        "src/main/resources/assets/examplemod/textures/entity/ruby_zombie.png",
        "src/main/resources/assets/examplemod/textures/item/ruby_zombie_spawn_egg.png",
    ]
    assert all((root / item.texture_path).is_file() for item in derived)
    _materialize_workspace(root, contract)

    environment = knowledge_environment_from_constraints(contract.environment_constraints)
    brain = FabricBrainOrchestrator(
        knowledge_service=KnowledgeService((FabricVerticalAKnowledgeSource(),))
    ).prepare(contract=contract, environment=environment, brain_enabled=True)
    assert len(brain.needs) == 8
    assert all(need.id.startswith("pre-code:vertical-d:") for need in brain.needs)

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
    assert {item["observation_type"] for item in observations} == {"REGISTRY_ENTRY_PRESENT", "ENTITY_SEMANTICS"}

    completion = CompletionGate().evaluate(contract, state.progress_ledger, state)
    assert completion.complete, completion


def test_vertical_d_offline_chain_blocks_completion_on_entity_mismatch(tmp_path: Path) -> None:
    project, _task, snapshot = _records(tmp_path)
    contract = ProductFabricTaskContractResolver().resolve(project, _vertical_b_task(project, ruby_zombie_payload()), snapshot)
    _materialize_workspace(snapshot.project_root, contract)
    client = snapshot.project_root / next(
        item.spec for item in contract.validation_requirements if item.spec.get("profile") == "vertical_d_entity_v1"
    )["client_source_path"]
    client.write_text(client.read_text(encoding="utf-8").replace("ZombieEntityRenderer", "MobRenderer"), encoding="utf-8")

    prebuild = PreBuildWorkspaceValidator().validate(snapshot.project_root, contract)

    assert prebuild.status.value == "REPAIRABLE_FAIL"
    assert {violation.code for violation in prebuild.violations} == {"VERTICAL_D_RENDERER_MISSING"}
