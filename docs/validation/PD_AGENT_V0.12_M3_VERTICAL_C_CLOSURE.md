# PD Agent v0.12 / M3 - Vertical C Closure

## Status

`VERTICAL C - IMPLEMENTED + RUNTIME VALIDATED`

Tools, Weapons and Armor are implemented per
`docs/rfc/PD_AGENT_V0.12_M3_VERTICAL_C_RFC.md` on both certified platforms.
One acceptance item remains open: an end-to-end product run where a real model
writes the source (see "Open").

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

- **Agent end-to-end run:** a product execution where a real model writes the
  equipment source from the JSON request, followed by build, artifact,
  runtime and CompletionGate. It needs a provider API key and a small paid
  budget, so it requires user authorization.
- `ArmorMaterials.TURTLE_SCUTE` / `ARMADILLO_SCUTE` and custom materials stay
  out of scope (POST-ALPHA).

`PD_AGENT_V0.12_M3_VERTICAL_C_IMPLEMENTED_RUNTIME_VALIDATED`
