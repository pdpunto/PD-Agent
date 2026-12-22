from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from pd_agent.artifacts import ArtifactValidator
from pd_agent.brain import FabricBrainOrchestrator, FabricVerticalBKnowledgeSource, KnowledgeService
from pd_agent.core import (
    ArtifactResult,
    BuildResult,
    RunState,
    TaskProgressLedger,
    artifact_identity_from_result,
    compute_source_revision,
)
from pd_agent.fabric import FabricNormalOrchestrator
from pd_agent.build import FabricBuildOrchestrator
from pd_agent.fabric.platform import knowledge_environment_from_constraints
from pd_agent.minecraft import (
    MinecraftObservationStatus,
    MinecraftObservationType,
    ObservationResult,
)
from pd_agent.product import ProductFabricTaskContractResolver
from pd_agent.validation import CompletionGate, PreBuildWorkspaceValidator, ProductiveMinecraftFunctionalValidator
from tests.fixtures.artifact_projects import write_manifest_jar
from tests.unit.test_product_fabric_execution import _records, _vertical_b_payload, _vertical_b_task


def _materialize_workspace(root: Path, contract) -> None:  # noqa: ANN001
    for validation in contract.validation_requirements:
        spec = validation.spec
        source_path = spec.get("source_path")
        if source_path:
            source = root / source_path
            source.parent.mkdir(parents=True, exist_ok=True)
            item_id = spec["item_id"]
            source.write_text(
                f'Registry.register(Registries.ITEM, Identifier.of("examplemod", "{item_id}"), '
                'new Item(new Item.Settings().maxCount(16)));',
                encoding="utf-8",
            )
        paths = spec.get("resource_paths", {})
        if "item_model" in paths:
            model = root / paths["item_model"]
            model.parent.mkdir(parents=True, exist_ok=True)
            model.write_text(json.dumps({"parent": "minecraft:item/generated"}), encoding="utf-8")
        if "item_definition" in paths:
            definition = root / paths["item_definition"]
            definition.parent.mkdir(parents=True, exist_ok=True)
            definition.write_text(json.dumps({"model": {"type": "minecraft:model", "model": f"examplemod:item/{spec['item_id']}"}}), encoding="utf-8")
        if "lang" in paths:
            lang = root / paths["lang"]
            lang.parent.mkdir(parents=True, exist_ok=True)
            current = json.loads(lang.read_text(encoding="utf-8")) if lang.exists() else {}
            current[f"item.examplemod.{spec['item_id']}"] = spec["display_name"]
            lang.write_text(json.dumps(current), encoding="utf-8")
        if "recipe" in paths:
            recipe = root / paths["recipe"]
            recipe.parent.mkdir(parents=True, exist_ok=True)
            ingredients = [item["item_id"] for item in spec.get("expected_ingredients", ())]
            recipe.write_text(
                json.dumps({
                    "type": "minecraft:crafting_shapeless",
                    "ingredients": ingredients,
                    "result": {"id": spec["expected_output_id"], "count": spec["result_count"]},
                }),
                encoding="utf-8",
            )


class _PassingRuntime:
    def run(self, spec, **kwargs):  # noqa: ANN001
        del kwargs
        observations = tuple(
            ObservationResult(
                observation_id=request.observation_id,
                observation_type=request.observation_type,
                status=MinecraftObservationStatus.PASS,
                expected=request.expected,
                actual={"present": True} if request.observation_type is MinecraftObservationType.REGISTRY_ENTRY_PRESENT else {"loaded": True},
                evidence_refs=(),
            )
            for request in spec.observation_requests
        )
        return SimpleNamespace(status="PASS", observations=observations)


def test_vertical_b_offline_chain_composes_and_completes(tmp_path: Path) -> None:
    project, _task, snapshot = _records(tmp_path)
    payload = _vertical_b_payload(two_items=True)
    payload["recipes"] = [
        payload["recipes"][0],
        {
            "declaration_key": "recipe-shard",
            "recipe_id": "ruby_shard",
            "output": "item-a",
            "ingredients": [{"kind": "vanilla", "item_id": "minecraft:iron_ingot"}],
            "result_count": 1,
        },
    ]
    task = _vertical_b_task(project, payload)
    contract = ProductFabricTaskContractResolver().resolve(project, task, snapshot)
    item_build_specs = [
        item.spec for item in contract.validation_requirements
        if item.kind == "build" and item.spec.get("profile") == "vertical_b_resources_v1"
    ]
    assert {item["texture_reference"] for item in item_build_specs} == {"minecraft:item/iron_ingot"}
    _materialize_workspace(snapshot.project_root, contract)

    environment = knowledge_environment_from_constraints(contract.environment_constraints)
    brain = FabricBrainOrchestrator(
        knowledge_service=KnowledgeService((FabricVerticalBKnowledgeSource(),))
    ).prepare(contract=contract, environment=environment, brain_enabled=True)
    assert len(brain.needs) == 8
    assert all(need.environment == environment for need in brain.needs)

    prebuild = PreBuildWorkspaceValidator().validate(snapshot.project_root, contract)
    assert prebuild.status.value == "PASS", prebuild.violations

    required_entries = FabricBuildOrchestrator()._required_artifact_entries(contract)
    jar = write_manifest_jar(
        snapshot.project_root / "build/libs/integrated.jar",
        manifest=json.dumps({"schemaVersion": 1, "id": "examplemod", "version": "1", "environment": "*"}),
        extra_files={entry: "{}" for entry in required_entries},
        mtime=datetime.now(timezone.utc),
    )
    artifact_result = ArtifactValidator().validate(
        snapshot,
        BuildResult(attempt=1, command_display="build", cwd=snapshot.project_root, started_at=datetime.now(timezone.utc), duration_seconds=0, exit_code=0, stdout_log="", stderr_log=""),
        required_entries=required_entries,
    )
    assert artifact_result.classification == "VALID"
    assert artifact_result.path == jar

    source = compute_source_revision(snapshot.project_root)
    build = SimpleNamespace(attempt=1, success=True)
    state = RunState(
        project_root=snapshot.project_root,
        task_contract=contract,
        task=contract.task_id,
        progress_ledger=TaskProgressLedger(contract_identity=contract.identity()),
        source_revision=source,
        build_results=(build,),
        changed_files=tuple(
            item.path for item in contract.mutation_expectations
            if item.role == "source" and item.path
        ),
    )
    build_identity = artifact_identity_from_result(
        artifact_result,
        producing_build_attempt_id="build-1",
        source_revision=source.revision,
        contract_identity=contract.identity(),
    )
    state.build_identities = (SimpleNamespace(
        build_attempt_id="build-1", source_revision=source.revision,
        contract_identity=contract.identity(), result_ref="builds/1", success=True,
        is_current=lambda **kwargs: True,
    ),)
    state.artifact_identity = build_identity
    state.artifact_result = artifact_result
    FabricNormalOrchestrator(
        provider=None, build_runner=None, artifact_validator=None, context_manager=None
    )._reconcile_requirement_progress(state, contract)

    validator = ProductiveMinecraftFunctionalValidator(contract=contract, runner=_PassingRuntime())
    validator.bind_run_state(state)
    runtime = validator.validate(snapshot.project_root, artifact_result, contract, state.run_id)
    assert runtime.status.value == "PASS"
    runtime_requirements = [item for item in contract.validation_requirements if item.kind == "minecraft"]
    assert len(runtime_requirements) == 1
    assert len(runtime_requirements[0].spec["observations"]) == 4
    assert {item["observation_type"] for item in runtime_requirements[0].spec["observations"]} == {"REGISTRY_ENTRY_PRESENT", "RECIPE_LOADED"}
    assert "RECIPE_MATCH" not in json.dumps(runtime_requirements[0].spec)

    completion = CompletionGate().evaluate(contract, state.progress_ledger, state)
    assert completion.complete, completion
