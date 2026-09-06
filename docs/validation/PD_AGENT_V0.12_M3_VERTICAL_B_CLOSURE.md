# PD Agent v0.12 / M3 - Vertical B Closure

## Milestone and scope

Vertical B covers standalone Fabric items, item assets, generalized recipes,
cross-item references, bounded runtime observations, failure reconciliation and
compatibility with Vertical A on Fabric 1.21.11 and Fabric 26.2.

- Initial Vertical B baseline: `4b58fef` (`docs: define v0.12 Vertical B design`).
- Final B13 baseline: `f8e614bfd41ceaa0c75b93f05c98680ce9d07cab`.
- Final closure commit: the commit containing this document.
- Accepted lots: B1, B2, B3, B4, B5, B6, B7, B8, B9, B10, B11, B12 and B13.

No Vertical C work is included.

## Delivered capabilities

- `fabric.item` with authoritative `CapabilityInstance` identity.
- `fabric.item_assets` tied to the referenced item instance.
- Generalized `fabric.recipe` with typed output and ingredient references.
- Multiple items, multiple recipes, cross-item references and vanilla
  references, with deterministic unresolved-reference rejection.
- Version-aware Brain selection with bounded `max_needs=8` and
  `vertical_b_resources_v1` knowledge.
- Platform-aware PRE_BUILD and required artifact-entry validation.
- One bounded runtime requirement containing item and recipe observations.
- `REGISTRY_ENTRY_PRESENT` for each item and `RECIPE_LOADED` for each recipe.
- Real `RecipeManager` load evidence; `RECIPE_MATCH` is not used by Vertical B.
- Existing failure, repair, currentness, reconciliation and CompletionGate
  authorities remain the single productive path.

## Architecture audit

Vertical B reuses the existing planner, Brain, runtime, ledger and
CompletionGate. No second planner, runtime, Brain, CompletionGate, ledger or
persistent DAG was introduced. CompletionGate remains the only completion
authority. Fabric 26.2 uses the bounded unobfuscated/no-Yarn profile; the
1.21.11 path retains its Java 21/Yarn profile.

The implementation is parameterized by capability instances and resolved
project metadata. It contains no mod-specific resolver hardcode and no
capability-specific CompletionGate workaround.

## Acceptance matrix

| ID | Requirement | Evidence | Result | Lot |
| --- | --- | --- | --- | --- |
| A | Standalone item | `test_vertical_b_profile_validates_item_model_lang_and_vanilla_recipe` | PASS | B5/B9 |
| B | Item assets | `test_vertical_b_profile_validates_item_model_lang_and_vanilla_recipe` | PASS | B5 |
| C | Multiple items | `test_vertical_b_validates_two_items_and_cross_item_recipe` | PASS | B5/B7 |
| D | Standalone recipe | `test_b8_adds_recipe_load_to_b7_runtime_requirement_without_recipe_matching` | PASS | B8 |
| E | Multiple recipes | `test_vertical_b_validates_two_items_and_cross_item_recipe` and offline integration | PASS | B5/B8/B9 |
| F | Cross-item recipe | `test_vertical_b_validates_two_items_and_cross_item_recipe` | PASS | B5/B8 |
| G | Vanilla reference | `test_vertical_b_profile_validates_item_model_lang_and_vanilla_recipe` | PASS | B5 |
| H | Unresolved reference fail-closed | Fabric planning reference rejection tests | PASS | B1-B3 |
| I | Invalid asset/texture reference fail-closed | `test_vertical_b_reports_actionable_failures` and unsafe-resource tests | PASS | B5 |
| J | Valid PRE_BUILD | `test_vertical_b_offline_chain_composes_and_completes` | PASS | B9 |
| K | Invalid PRE_BUILD | `test_vertical_b_reports_actionable_failures` | PASS | B5 |
| L | ArtifactValidator | `test_vertical_b_artifact_validator_checks_required_entries_and_allows_extra_files` | PASS | B6 |
| M | Item runtime observation | `test_vertical_b_contract_has_one_runtime_requirement_and_one_probe_per_item` | PASS | B7/B10/B11 |
| N | Recipe runtime observation | `test_b8_recipe_load_is_fail_closed_for_malformed_or_missing_evidence` | PASS | B8/B10/B11 |
| O | Aggregated runtime requirement | `test_vertical_b_runtime_aggregation_requires_all_item_observations` | PASS | B7/B8 |
| P | Runtime failure | `test_b8_recipe_failure_prevents_runtime_pass_and_reconciles_to_pass` | PASS | B8/B11 |
| Q | Recovery/reconciliation | runtime failure/reconciliation regression tests | PASS | B8/B11/B12 |
| R | CompletionGate PASS | `test_vertical_b_offline_chain_composes_and_completes` | PASS | B9/B12 |
| S | Fabric 1.21.11 live | Accepted B10 live evidence | PASS | B10 |
| T | Fabric 26.2 live | Accepted B11 live evidence | PASS | B11 |
| U | Vertical A regression | B12 focal and full regression | PASS | B12 |

## Platform evidence

B10 accepted the Fabric 1.21.11 item/recipe live path. B11 accepted the
bounded Fabric 26.2 path with Java 25, Fabric Loader 0.19.3, Fabric API
0.158.0+26.2, Loom 1.17.20 and unobfuscated/no-Yarn semantics. The accepted
26.2 evidence covers two item registry observations and two recipe-load
observations. No new Minecraft launch was required by B13 because B10 and B11
evidence remained current and the offline regression introduced no new
runtime-risk signal.

## Regression and evidence

- B13 focal regression: `129 passed, 1 warning` using the Vertical B,
  Vertical A, platform, artifact, failure/reconciliation, contract and
  CompletionGate suites.
- Full Python suite: `1508 passed, 4 skipped, 2 warnings`.
- `compileall src tests`: PASS.
- `git diff --check`: PASS.
- The intermediate full-suite run using a basetemp inside the repository
  exposed only a test-environment artifact (`test_no_git_project` saw the
  repository parent). The authoritative rerun used a basetemp outside the
  repository and passed completely.
- The canonical fixture `benchmarks/projects/v0_5_fabric_base/bin/` remained
  absent after validation.
- Vertical A closure evidence remains accepted by
  `PD_AGENT_V0.12_M3_VERTICAL_A_CLOSURE.md`.

## Bugs corrected during the lots

The accepted history includes bounded corrections for item resource
validation, required artifact entries, recipe-load materialization and offline
integration. No unreviewed production correction was made during B13.

## Exclusions and residues

- No new capability, generic datapack framework, crafting simulation, Yarn
  leakage into 26.2, or `RECIPE_MATCH` requirement was introduced.
- No API/provider request, Product Execution, benchmark or new Minecraft live
  run occurred during B13.
- The pre-existing untracked `scripts/benchmark/diagnostics/` directory is
  preserved and is the only authorized untracked path.

## Final verdict

`V0_12_M3_VERTICAL_B_CLOSED_PASS`
