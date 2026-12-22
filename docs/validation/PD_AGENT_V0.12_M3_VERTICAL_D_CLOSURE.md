# PD Agent v0.12 / M3 - Vertical D Closure

## Status

`VERTICAL D - IMPLEMENTED + RUNTIME VALIDATED + AGENT E2E COMPLETE`

Basic mobs (one vanilla base: zombie, spider, pig or cow, with declared
attributes, drops, spawn egg, natural spawn and an optional tinted texture)
are implemented per `docs/rfc/PD_AGENT_V0.12_M3_VERTICAL_D_RFC.md` on both
certified platforms. A real model (Codex CLI, `gpt-6-luna`, ChatGPT Plus
login) wrote the mob end to end through the product app and the
CompletionGate returned COMPLETE on 1.21.11 and 26.2.

## Lots

| Lot | Commit | Result |
| --- | --- | --- |
| RFC + plan | `6d28126` | single combined document |
| T tinted textures | `0099d5b`, `eca6d29` | PNG codec, dominant-hue tint, protected tool handles |
| D1 capability | `41072ee` | `fabric.entity` + per-platform `EntityApiProfile` |
| D2 resolver | `57cd7dc` | `entities` list, drops, spawn egg, tint, Fabric API preflight |
| D3 PRE_BUILD | `ace2d05` | `vertical_d_entity_v1` |
| D4 runtime | `906d76f` | `ENTITY_SEMANTICS` contract, runner, both harness probes |
| D5 Brain | `a445eb7` | eight domains, javap-verified snippets per platform |
| D6 offline chain | `a1e9766` | resolver -> textures -> Brain -> PRE_BUILD -> runtime stub -> CompletionGate |
| D7 fixes | `855c070`, `188c4ca` | entity `display_name` in the spec; knowledge budget (see below) |

## Offline Evidence

- Full suite: `1744 passed` (dummy `OPENAI_API_KEY`,
  `NoDefaultCurrentDirectoryInExePath` unset, as for earlier verticals).
- Both harnesses compile offline (1.21.11 with `~/.gradle`; 26.2 with the R119
  Gradle home that holds Loom 1.17.20).
- New tests: `test_m3_vertical_d_capabilities.py`,
  `test_vertical_d_tinted_textures.py`, `test_m3_vertical_d_resolver.py`,
  `test_m3_vertical_d_prebuild.py`, `test_m3_vertical_d_runtime.py`,
  `test_m3_vertical_d_brain.py`,
  `tests/integration/test_m3_vertical_d_offline_integration.py`.

## Live Runtime Evidence (hand-written mod, 2026-12-21)

The mod was generated from the Brain snippets (`entity_api_snippets`) over
the real resolver contract, with tinted textures written from the vanilla jar.
It was built with Gradle and probed on a real dedicated server.

| Case | 1.21.11 | 26.2 |
| --- | --- | --- |
| PRE_BUILD on the real contract | PASS | PASS |
| Gradle build (entity, spider renderer generic, client entrypoint) | PASS | PASS |
| `ruby_zombie` (zombie, 4 attributes, 2 drops, egg, overworld spawn, tint) | PASS | PASS |
| `cave_spinner` (spider, tint, no extras) | PASS | PASS |
| `calm_cow` (cow, egg) | PASS | PASS |
| vanilla `minecraft:zombie` self-check | PASS | PASS |
| negative: `ruby_zombie` declared with 99 health | FAIL as expected | FAIL as expected |

The negative case reports `attribute_max_health` expected 99.0, actual 30.0,
error `ENTITY_SEMANTICS_MISMATCH`.

## Agent End-to-End Evidence (Codex, 2026-12-21)

Request: a ruby item (diamond art tinted `#C0203A`) and a `ruby_zombie`
(zombie base, 30 health, 4 attack damage, drops 0-2 rubies, spawn egg,
overworld spawn weight 20 in groups of 1-3, tinted `#C0182A`). The projects
had the Fabric API: the 1.21.11 Yarn project with the dependency added, and
the PD Agent 26.2 bootstrap.

| Run | Platform | Result | Codex calls | Builds | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | 1.21.11 | INCOMPLETE | 14 | 3 failed | only 3 of 8 knowledge domains reached the model (`CONTEXT_BUDGET`); it invented Fabric APIs |
| 2 | 1.21.11 | COMPLETE | 10 | 1 failed, 1 ok | after `188c4ca` |
| 3 | 26.2 | COMPLETE | 8 | 1 failed, 1 ok | |

Server evidence in runs 2 and 3, all 13 checks PASS: registry entry, spawn
group MONSTER, base class, max health 30, attack damage 4, vanilla movement
speed and armor kept, loot table key and loaded table, spawn egg registered
and linked, natural spawn weight 20 and group 1-3. The jar holds the tinted
`textures/entity/ruby_zombie.png`, `textures/item/ruby.png` and
`textures/item/ruby_zombie_spawn_egg.png`.

Run 1 fix (`188c4ca`): each knowledge need now names the vanilla bases the
request uses, so only their snippets are served. The per-turn knowledge
budget also rises from 8 KB to 24 KB: eight domains render to about 17 KB.

## Manual In-Game Test and Fixes

The owner played the mods in a 1.21.11 client. That found gaps the dedicated
server cannot see, all fixed on this branch:

| Finding | Fix |
| --- | --- |
| Tools rendered purple-black | every item gets `assets/<ns>/items/<id>.json`, checked by PRE_BUILD (`e23bf3a`) |
| No item or egg in any creative tab | vanilla-like tab per item through the Fabric API event, checked by PRE_BUILD (`e23bf3a`) |
| Worn ruby helmet looked like diamond | tinted armor gets its own material (vanilla values, own equipment asset) and tinted worn textures (`6257588`) |
| Two test mods shared one mod id | test setup only; the product bootstrap already takes a mod id |

A combined `rubimod` (ruby, pickaxe, sword, helmet, ruby zombie, egg) then
exposed three runtime gaps, also fixed: one malformed Codex answer ended the
run (`3293925`, retry), mixed equipment+entity requests missed the equipment
API, and the first prompt lacked the contract file paths (`d07abcb`). The
final combined run on 1.21.11 was COMPLETE in 5 Codex calls with the first
build green. In the game client the owner confirmed: red items and worn
helmet, every item in its tab, and the zombie dropping rubies.

## Known Limitations and Follow-ups

- Item stats copy a vanilla material; the user cannot yet choose durability,
  damage or defense.
- The material cannot be obtained in survival except by recipe or drop: no
  ore, world generation or smelting yet (next vertical).
- Breeding a custom pig or cow yields a vanilla baby (non-goal).
