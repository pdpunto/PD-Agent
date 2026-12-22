# PD Agent v0.13 M3 Vertical E: Complete Material (RFC + Plan)

Status: CLOSED; see `docs/validation/PD_AGENT_V0.13_M3_VERTICAL_E_CLOSURE.md`
Branch: `v0.13-vertical-e`
Platforms: Fabric 1.21.11 (Yarn) and Fabric 26.2 (Mojang)

## Goal

When a user asks for content made of a new material ("sapphire tools"), PD
Agent delivers everything needed to reach it in survival, the way vanilla
does for a comparable material, even if the user did not ask for it:

- the ore that spawns in the world: dimension, layers, vein size, rarity;
- which pickaxe tier mines it;
- what the ore drops, and whether the drop must be smelted;
- the material item, a storage block, and the recipes between them;
- the requested tools, weapons and armor, with their crafting recipes;
- every block and item in its creative tab, rendered and tinted.

## Principle: Copy a Vanilla Model

Each material follows one vanilla reference material. PD Agent reads that
material's data files from the game jar and renames them, so the new
material spawns, drops and smelts exactly like its model. Nothing about
worldgen is invented.

| Kind | Vanilla models | Chain |
| --- | --- | --- |
| `gem` | diamond, emerald, lapis, redstone | ore drops the gem (more with Fortune); with Silk Touch it drops the ore block itself |
| `metal` | iron, gold, copper | ore drops a raw item (more with Fortune); with Silk Touch it drops the ore block; smelting or blasting gives the ingot |

A sapphire is a gem modeled on diamond by default: same layers and rarity,
deepslate variant, iron pickaxe needed, drops 1 sapphire (or the ore block
with Silk Touch), blue tint.

Processed materials (plastics and the like) need custom chains and are a
non-goal here.

## Request

```json
{
  "material": {
    "id": "sapphire",
    "display_name": "Sapphire",
    "tint": "#2050C8",
    "include": ["tools", "weapons", "armor"]
  }
}
```

- PD Agent picks `kind` and `model` itself from what the user asked; the user
  never has to know the vanilla models. Both fields are only optional
  overrides. See "Choosing the Model".
- `include` lists the equipment families. PD Agent never asks: by default it
  delivers what a complete mod has (tools, weapons and armor).
- Stats copy the model material. Custom stats (slider form) are a later
  vertical.

## Choosing the Model

The user only names the material. PD Agent decides which vanilla material it
resembles most:

1. A curated table of known materials, deterministic and free. Examples:
   sapphire, ruby, topaz -> gem like diamond; jade, opal -> gem like
   emerald (rare, single blocks); tin, lead -> metal like copper; silver,
   platinum -> metal like gold; titanium, cobalt -> metal like iron.
2. A material missing from the table ("moon crystal") is classified by the
   model provider, which must answer one of the bounded kinds and models
   with a one-line reason.
3. PD Agent never explains or asks: the end user only asks for the mod and
   gets the `.jar`. The choice and its reason are recorded in the run's
   internal report for developers. `kind` and `model` stay optional
   overrides for developers and tests.

## Expansion

The resolver expands one material into the existing capabilities plus new
ones:

| Part | Gem (model diamond) | Metal (model iron) |
| --- | --- | --- |
| Items | `sapphire` | `raw_x`, `x_ingot` (and nugget if the model has one) |
| Ore blocks | `sapphire_ore`, `deepslate_sapphire_ore` | `x_ore`, `deepslate_x_ore` |
| Storage | `sapphire_block` | `x_block`, `raw_x_block` |
| Recipes | 9 gems <-> block; smelting/blasting ore -> gem | 9 <-> block; smelting/blasting raw and ore -> ingot |
| Equipment | Vertical C tools, weapons, armor with tinted worn look | same |

New capabilities:

- `fabric.ore_block`: block copying the model ore's settings (hardness,
  sound, XP), its block item, blockstate, models, item definition, tinted
  texture from the vanilla ore, loot table copied from the model (Silk Touch
  drops the ore block, otherwise the gem or raw item with Fortune), the
  `mineable/pickaxe` and `needs_<tier>_tool` tags, tab `natural_blocks`.
- `fabric.ore_feature`: configured and placed feature JSON copied from the
  model, and `BiomeModifications.addFeature` in the model's biomes
  (overworld; emerald only in mountains).
- `fabric.storage_block`: plain block copying the model block, tab
  `building_blocks`.
- `fabric.smelting`: smelting and blasting recipes copied from the model.

## Who Writes What

Like derived textures, PD Agent writes every data file copied from vanilla
before the model runs: worldgen features, block loot tables, tags and
smelting recipes. The model writes the Java (blocks, block items, feature
registration) and the assets that reference the contract textures. PRE_BUILD
checks both.

## Player Guide

Next to the `.jar`, PD Agent delivers a `README.md` player guide so the
player is not lost: where the ore spawns (dimension, layers, rarity), which
pickaxe mines it, what it drops with and without Silk Touch and Fortune,
smelting, every crafting recipe, and the item stats. It is generated
deterministically from the contract and the copied vanilla data, never
written by the model, and uses the language of the request.

## Lots

| Lot | Content |
| --- | --- |
| E1 | This RFC |
| E2 | Vanilla data reader: read and rename model files from the jar on both platforms |
| E3 | `fabric.ore_block` and `fabric.storage_block`: resolver, PRE_BUILD, Brain |
| E4 | `fabric.ore_feature` and `fabric.smelting`: resolver, PRE_BUILD, Brain |
| E5 | Material expander: PD Agent silently chooses kind and model (table, then provider), records the choice in the run report, and expands one `material` request into the full composition. Done: `fabric/material_expansion.py` (known-material table, then a name heuristic: `-ium`/`-ite` read as metals, the rest as gems; a provider fallback is deferred). The choice and tint travel in the `fabric.material_data` spec as `material_decision`. Gems get diamond equipment and metals their own tier, with the vanilla attack values per piece; equipment recipes are copied from the tier's vanilla recipes with the material swapped, so shapes stay vanilla |
| E6 | Runtime probes: blocks, loot, tags, feature registered and placed in the biome. Done: one `MATERIAL_SEMANTICS` observation per material, probed on both harnesses. Each new block must carry the same gameplay tags as its vanilla block (pickaxe, needed tier, beacon base); each ore must drop the material (or raw metal) with a plain diamond pickaxe and itself with Silk Touch; every placed feature must be registered and present at the underground-ores step of a sample biome (plains, or jagged peaks for mountain models) |
| E6b | Player guide: README.md generated from the contract and the copied data, delivered with the jar. Done: `product/player_guide.py` writes it next to the jar when the delivery is created (never blocking it). Layers come from the copied placed features, recipes are drawn from the copied recipe files, and stats are the in-game values of the vanilla tier. The `material` request takes `language` (`en` default, `es`), which also names every item and block vanilla style ("Pico de zafiro"). Only a README carrying PD Agent's marker is ever replaced or removed |
| E7 | Codex E2E on both platforms and a manual in-game test (find the ore, mine it with and without Silk Touch, smelt, craft). Done: COMPLETE on 1.21.11 and 26.2, accepted in game by the user; fixes and evidence in the closure document |

## Non-goals

- Custom stats and the slider form.
- Processed materials with custom machines or chains.
- Nether or End ores (the model data supports it; not exposed yet).
