from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pd_agent.build import BuildFailureNormalizer
from pd_agent.core import (
    FabricRequirement,
    FabricTaskContract,
    FabricValidationRequirement,
    FailureFact,
    FailureFactStatus,
    RunState,
    RunStatus,
    TaskProgressLedger,
)
from tests.unit.test_l9_runtime import ScriptedProvider, _runtime_project, _runtime
from pd_agent.core import AgentResponse, ExecutionLimits, ToolCall


class CountingNormalizer(BuildFailureNormalizer):
    def __init__(self) -> None:
        self.calls = 0
        self.requirement_ids = ()

    def normalize(self, result, **kwargs):  # noqa: ANN001
        self.calls += 1
        self.requirement_ids = kwargs.get("requirement_ids", ())
        return super().normalize(result, **kwargs)


def _build_contract() -> FabricTaskContract:
    return FabricTaskContract(
        task_id="lot4",
        revision="1",
        goal="build",
        requirements=(
            FabricRequirement(requirement_id="requirement:source", description="source"),
            FabricRequirement(requirement_id="requirement:artifact", description="artifact"),
        ),
        validation_requirements=(FabricValidationRequirement(
            validation_requirement_id="validation:build",
            requirement_ids=("requirement:source", "requirement:artifact"),
            kind="build",
        ),),
    )


def test_agent_runtime_normalizes_failed_build_once_and_exposes_structured_feedback(tmp_path: Path) -> None:
    root = _runtime_project(tmp_path / "failure", build_state="fail")
    provider = ScriptedProvider([
        AgentResponse(
            assistant_message="plan",
            tool_calls=(ToolCall(call_id="1", tool_name="write_file", arguments={
                "path": "src/main/java/com/example/ExampleMod.java",
                "content": "package com.example; class ExampleMod { int x = 1; }\n",
            }),),
        ),
        AgentResponse(assistant_message="diagnose", tool_calls=()),
    ])
    normalizer = CountingNormalizer()
    runtime, _storage, snapshot = _runtime(root, provider)
    runtime.build_failure_normalizer = normalizer
    state = RunState(
        project_root=root,
        state=RunStatus.INSPECTING,
        task_contract=_build_contract(),
        progress_ledger=TaskProgressLedger(contract_identity=_build_contract().identity()),
    )

    result, _report = runtime.run(
        run_state=state,
        project_snapshot=snapshot,
        task="build",
        limits=ExecutionLimits(max_agent_steps=4, max_tool_calls=4, max_build_attempts=2),
    )

    assert result.build_attempt_count == 1
    assert normalizer.calls == 1
    assert normalizer.requirement_ids == ("requirement:source", "requirement:artifact")
    assert result.progress_ledger is not None
    assert len(result.progress_ledger.failures) == 1
    failure = result.progress_ledger.failures[0]
    assert failure.requirement_ids == ("requirement:source", "requirement:artifact")
    assert all(not item.startswith("validation:") for item in failure.requirement_ids)
    assert provider.requests[1].messages
    assert any("normalized_build_failure" in message.content for message in provider.requests[1].messages)
    assert result.build_results[0].stderr_log == "BUILD FAILED: fail\n"


def test_agent_runtime_success_does_not_normalize(tmp_path: Path) -> None:
    root = _runtime_project(tmp_path / "success", build_state="pass")
    provider = ScriptedProvider([AgentResponse(assistant_message="plan", tool_calls=(ToolCall(
        call_id="1", tool_name="write_file", arguments={
            "path": "src/main/java/com/example/ExampleMod.java",
            "content": "package com.example; class ExampleMod { int x = 1; }\n",
        },
    ),))])
    normalizer = CountingNormalizer()
    runtime, _storage, snapshot = _runtime(root, provider)
    runtime.build_failure_normalizer = normalizer

    result, _report = runtime.run(
        run_state=RunState(project_root=root, state=RunStatus.INSPECTING),
        project_snapshot=snapshot,
        task="build",
        limits=ExecutionLimits(max_agent_steps=100, max_tool_calls=120, max_build_attempts=2),
    )

    assert result.state.value == "COMPLETED", result.termination_reason
    assert normalizer.calls == 0
    assert result.progress_ledger is None or not result.progress_ledger.failures


def _failure(failure_id: str, category: str) -> FailureFact:
    return FailureFact(
        failure_id=failure_id,
        status=FailureFactStatus.ACTIVE,
        requirement_ids=("requirement:source",),
        code=f"{category}_CODE",
        category=category,
    )


def _state_with_failures(root: Path, *, artifact_contract) -> RunState:  # noqa: ANN001
    contract = _build_contract()
    state = RunState(
        project_root=root,
        state=RunStatus.VALIDATING_ARTIFACT,
        task_contract=contract,
        progress_ledger=TaskProgressLedger(
            contract_identity=contract.identity(),
            failures=(_failure("build-failure-1", "MISSING_SYMBOL"), _failure("runtime-failure-1", "RUNTIME")),
        ),
    )
    state.build_identities = (SimpleNamespace(result_ref="builds/2"),)
    state.artifact_identity = SimpleNamespace(artifact_identity="artifact-2", contract_identity=artifact_contract)
    return state


def test_later_valid_artifact_resolves_earlier_compile_failure_only(tmp_path: Path) -> None:
    root = _runtime_project(tmp_path / "superseded", build_state="pass")
    runtime, _storage, _snapshot = _runtime(root, ScriptedProvider([]))
    state = _state_with_failures(root, artifact_contract=_build_contract().identity())

    runtime._resolve_build_failures_superseded_by_artifact(state)

    resolved = [item for item in state.progress_ledger.failures if item.status is FailureFactStatus.RESOLVED]
    assert [item.failure_id for item in resolved] == ["build-failure-1"]
    assert resolved[0].resolution_evidence_refs == ("builds/2", "artifact-2")


def test_artifact_for_another_contract_resolves_nothing(tmp_path: Path) -> None:
    root = _runtime_project(tmp_path / "other", build_state="pass")
    runtime, _storage, _snapshot = _runtime(root, ScriptedProvider([]))
    state = _state_with_failures(root, artifact_contract=("other", "1", "x"))

    runtime._resolve_build_failures_superseded_by_artifact(state)

    assert all(item.status is FailureFactStatus.ACTIVE for item in state.progress_ledger.failures)
