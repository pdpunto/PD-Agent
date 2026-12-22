# PD Agent v0.13 / M3 - Vertical E Closure

## Status

`VERTICAL E - IMPLEMENTED + RUNTIME VALIDATED + AGENT E2E COMPLETE + IN-GAME ACCEPTED`

A single material request (`{"material": {"id": "sapphire", "display_name":
"Zafiro", "language": "es"}}`) expands into everything needed to reach the
material in survival, copied from a vanilla model that PD Agent chooses
itself: ores with vanilla-like generation, mining tier, Silk Touch and Fortune
drops, smelting, storage block, tools, weapons, armor, recipes, vanilla stats,
creative tabs, English `en_us` names plus a PD Agent `es_es` lang file, and a
README player guide next to the jar. PD Agent does not ask or explain anything
to the end user; its decisions go to the run report only. See
`docs/rfc/PD_AGENT_V0.13_M3_VERTICAL_E_RFC.md`.

## Lots

| Lot | Commit | Result |
| --- | --- | --- |
| RFC + plan | `02fc972`, `06832d8`, `d83ff28`, `1dec86f`, `dd5d5fa` | single combined document |
| E2 vanilla data copy | `60de27d` | recipes, loot tables, tags copied and renamed |
| E3 blocks | `49891c7` | ore and storage blocks copying a vanilla block |
| E4 world generation | `19eb1e7` | configured and placed features, biome modification |
| E5 material expander | `97f417c` | model choice, tint, equipment and its recipes, vanilla stats |
| E6 runtime | `2b5344b` | `MATERIAL_SEMANTICS` contract, runner, both harness probes |
| E6b player guide | `0518867` | README next to the jar, localized names |
| E7 fixes | `618d9eb`, `689284b`, `82da4dd`, `8d3e37f` | see below |

## E7 Findings and Fixes

- The loose Vertical A heuristic matched the material contract text, so the
  Brain served Vertical A knowledge and Codex wrote Yarn names on 26.2. The
  precode order now checks E, D and C first (`618d9eb`). The same commit
  nudges a repair answer without tool calls once before failing, and
  compresses repeated validation feedback.
- Items showed Spanish names in an English game. `en_us` now always holds
  English names and PD Agent writes `es_es` itself (`689284b`).
- Codex registered content in classes that were never loaded (empty
  `onInitialize`). PRE_BUILD now follows the main entrypoints and reports the
  missing `Class.initialize();` calls (`82da4dd`).
- `write_file` on a new path was a fatal rejection that ended a run as
  "tool rejected". It is now a recoverable `file_missing` rejection that
  points to `create_file`, symmetric to `file_exists` (`8d3e37f`).

## Offline Evidence

- Full suite: `1845 passed` (dummy `OPENAI_API_KEY`,
  `NoDefaultCurrentDirectoryInExePath` unset).
- Both harnesses compile offline (1.21.11 with `~/.gradle`; 26.2 with the R119
  Gradle home that holds Loom 1.17.20).

## Agent E2E Evidence (Codex CLI, `gpt-6-luna`, ChatGPT Plus login)

| Platform | Result | Time | Codex calls | Builds | Runtime |
| --- | --- | --- | --- | --- | --- |
| 1.21.11 | COMPLETE | 29.8 min | 9 | pass first try | PRE_BUILD and RUNTIME PASS |
| 26.2 | COMPLETE | 28.3 min | 9 | pass first try | 43/43 observations PASS |

An earlier 1.21.11 run (before the localization fix) was COMPLETE with 43/43
runtime observations, including all 19 `MATERIAL_SEMANTICS` checks. One 26.2
run was BLOCKED by a Fabric bundler timeout under CPU load from a concurrent
test suite; the solo rerun above was COMPLETE.

## In-Game Acceptance (manual, 1.21.11)

The user played the delivered sapphire mod: ore found and mined with and
without Silk Touch, smelting, crafting, tools and armor all worked. After the
localization fix, the names show in English in an English game.

## Non-goals Kept

Custom stats and the slider form, processed materials with machines, Nether
and End ores, hand-drawn textures.
