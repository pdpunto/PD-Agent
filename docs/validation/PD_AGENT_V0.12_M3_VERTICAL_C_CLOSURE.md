# PD Agent v0.12 / M3 - Vertical C Closure

## Status

`VERTICAL C - IMPLEMENTED + RUNTIME VALIDATED + AGENT E2E COMPLETE`

Tools, Weapons and Armor are implemented per
`docs/rfc/PD_AGENT_V0.12_M3_VERTICAL_C_RFC.md` on both certified platforms.
A real model wrote the equipment mod end to end through the product app and
the CompletionGate returned COMPLETE (see "Agent End-to-End Evidence").

## Lots

| Lot | Commit | Result |
| --- | --- | --- |
| Research | `ffd89d1` | eight open questions answered from the platform jars |
| RFC + plan | `fdea24a` | single combined document |
| C1 capabilities | `e560624` | `fabric.tool`, `fabric.weapon`, `fabric.armor` over `fabric.item` |
| C4 runtime contract | `da39ae6` | `ITEM_EQUIPMENT_SEMANTICS` contract, transport, normalization |
| C2 resolver | `ca4e503` | `equipment` on Vertical B items, one observation per instance |
| C3 PRE_BUILD | `3453b43` | `vertical_c_equipment_v1` |
| C6 Brain | `0cd502c` | eight domains, exact per-platform API names |
| C5 + C7 | the commit containing this document | probes in both harnesses, offline chain, closure |

## Offline Evidence

- Full suite: `1646 passed` (environment: `OPENAI_API_KEY` set to a dummy
  value and `NoDefaultCurrentDirectoryInExePath` unset, both required by
  pre-existing tests and unrelated to this vertical).
- `compileall`: PASS. `git diff --check`: PASS.
- Both harnesses compile offline (1.21.11 with `~/.gradle`; 26.2 with the R119
  Gradle home that holds Loom 1.17.20).
- New tests: `test_m3_vertical_c_capabilities.py`,
  `test_m3_vertical_c_runtime_contract.py`, `test_m3_vertical_c_resolver.py`,
  `test_m3_vertical_c_prebuild.py`, `test_m3_vertical_c_brain.py`,
  `test_m3_vertical_c_harness.py`, `test_m3_vertical_c_offline_chain.py`.

## Live Runtime Evidence (2026-12-21)

A minimal target mod per platform registers `ruby_pickaxe` (tool, iron),
`ruby_sword` (weapon, diamond) and `ruby_helmet` (armor, chain) with the exact
source shape PRE_BUILD requires. Each case ran on a real dedicated server
through `MinecraftTestRunner` and the platform harness.

| Case | 1.21.11 | 26.2 |
| --- | --- | --- |
| PRE_BUILD on target source | PASS | PASS |
| `ruby_pickaxe` semantics | PASS | PASS |
| `ruby_sword` semantics | PASS | PASS |
| `ruby_helmet` semantics | PASS | PASS |
| vanilla `minecraft:iron_sword` self-check | PASS | PASS |
| negative: iron pickaxe declared as diamond | FAIL as expected | FAIL as expected |

Negative case detail (identical on both platforms): `durability` 1561 vs
250, `repair_tag` diamond vs iron tool materials, `enchantable` 10 vs 14,
`tool_speed` 8.0 vs 6.0, `attack_damage` 4.0 vs 3.0. Error code
`EQUIPMENT_SEMANTICS_MISMATCH`. This proves the probe distinguishes the
declared semantics from the built item without any numeric table outside the
vanilla material objects.

## Agent End-to-End Evidence (2026-12-21)

Engine: Codex CLI (`PD_AGENT_PROVIDER=codex`, model `gpt-6-luna`) on a
ChatGPT subscription login, no API key (`src/pd_agent/providers/codex_cli_provider.py`).
Codex runs read-only in an empty scratch directory and only returns tool
calls; PD Agent executes every tool, build and validation itself.

Flow: `build_product_application` -> `register_project` -> `create_task`
(three-family JSON request: ruby, ruby pickaxe, ruby sword, ruby helmet and
four recipes) -> `execution_service.start`, on a clean copy of
`tests/fixtures/l11_fabric_fixture` (Fabric 1.21.11), real Gradle build,
artifact validation and the L11 Minecraft harness.

| Run | Result | Codex calls | Builds | Finding fixed in PD Agent |
| --- | --- | --- | --- | --- |
| 1 | FAILED | 7 | 0 | Engine prompt: model confused PD Agent tools with its own sandbox |
| 2 | FAILED | 12 | 0 | Recipe ingredient format not stated in Brain or PRE_BUILD feedback |
| 3 | INCOMPLETE | 13 | 4 | Runtime PASS, but a superseded compile failure stayed ACTIVE |
| 4 | FAILED | 9 | 1 | `search_text` aborted on binary files; Brain lacked equipment imports |
| 5 | INCOMPLETE | 14 | 4 | Runtime failure on 3 of 11 requirements not resolved by a full PASS |
| 6 | **COMPLETE** | 14 | 4 | Product app served an empty Brain (no curated knowledge wired) |
| 7 | **COMPLETE** | 7 | 1 | - (Brain on: first build and first runtime pass) |

Run 7: PRE_BUILD PASS, build 1 PASS, artifact VALID, runtime PASS (item
registry, recipes loaded and equipment semantics for all three families),
CompletionGate `complete=true` with no active failure, about 12 minutes.

Run 8 (Fabric 26.2, Mojang names, Java 25, clean bootstrap project, 26.2
harness): **COMPLETE** with 12 Codex calls and 4 builds in about 18 minutes.
The model repaired from compile feedback (`ResourceLocation` -> `Identifier`,
registry registration signature) and from one runtime startup failure
(`Item id not set`) before the final runtime PASS.

## Design Acceptance

| Design requirement | Result |
| --- | --- |
| Three semantic families over one `fabric.item` identity | PASS (C1, C2) |
| Four tool subtypes and four armor slots contractually | PASS (vocabulary tests; one live representative each) |
| Vanilla material and repair semantics | PASS (live) |
| Assets and recipes through existing capabilities | PASS (resolver composition) |
| Semantic PRE_BUILD | PASS (C3, offline chain) |
| Structured semantic runtime evidence, both platforms | PASS (live) |
| `max_needs = 8` unchanged | PASS (C6) |
| Negative matrix: bad material, bad tool/weapon/armor semantics, missing item, runtime mismatch | PASS (C1-C4, live negative) |
| No second planner, Brain, ledger or CompletionGate | PASS |

## Open

- **26.2 Brain registration knowledge:** the 26.2 run needed three repair
  rounds on generic item registration; exact Mojang-name registration
  guidance in the curated Brain should bring it to the one-build result
  seen on 1.21.11.
- `ArmorMaterials.TURTLE_SCUTE` / `ARMADILLO_SCUTE` and custom materials stay
  out of scope (POST-ALPHA).

`PD_AGENT_V0.12_M3_VERTICAL_C_AGENT_E2E_COMPLETE`
