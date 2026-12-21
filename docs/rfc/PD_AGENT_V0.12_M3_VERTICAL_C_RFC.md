# PD Agent v0.12 / M3 - Vertical C RFC and Implementation Plan

## Status

`RFC + IMP - VERTICAL C`

Single combined specification and implementation plan for Tools, Weapons and
Armor. It implements `docs/design/PD_AGENT_V0.12_M3_VERTICAL_C_DESIGN.md` using
the evidence in `docs/validation/PD_AGENT_V0.12_M3_VERTICAL_C_PRE_RFC_RESEARCH.md`.
Process note: from this vertical on, RFC and IMP are one document and lots are
closed by tests and commits, with one short closure record at the end.

## 1. Request Shape

Vertical C extends the existing Vertical B JSON request. An item declaration
may carry one optional `equipment` object:

```json
{
  "items": [
    {"declaration_key": "ruby-pickaxe", "item_id": "ruby_pickaxe",
     "equipment": {"family": "tool", "subtype": "pickaxe", "material": "iron",
                   "attack_damage": 1.0, "attack_speed": -2.8},
     "assets": {"texture_reference": "minecraft:item/iron_pickaxe"}},
    {"declaration_key": "ruby-sword", "item_id": "ruby_sword",
     "equipment": {"family": "weapon", "subtype": "sword", "material": "iron",
                   "attack_damage": 3.0, "attack_speed": -2.4}},
    {"declaration_key": "ruby-helmet", "item_id": "ruby_helmet",
     "equipment": {"family": "armor", "slot": "helmet", "material": "iron"}}
  ],
  "recipes": [ ... unchanged Vertical B recipes ... ]
}
```

No new top-level request kind and no natural-language parser are introduced.

## 2. Capabilities

Three definitions are added to the foundation registry. Each has exactly one
prerequisite, the authoritative `fabric.item` instance (`item_instance_id`
or a typed `item` reference), and never registers anything itself.

| Capability | Closed vocabulary | Numeric parameters |
| --- | --- | --- |
| `fabric.tool` | subtype: `pickaxe`, `axe`, `shovel`, `hoe`; material: `wood`, `stone`, `copper`, `iron`, `gold`, `diamond`, `netherite` | `attack_damage` in [0, 64], `attack_speed` in [-4, 4] |
| `fabric.weapon` | subtype: `sword`; material: same tool set | `attack_damage` in [0, 64], `attack_speed` in [-4, 4] |
| `fabric.armor` | slot: `helmet`, `chestplate`, `leggings`, `boots`; material: `leather`, `copper`, `chain`, `iron`, `gold`, `diamond`, `netherite` | none |

Shared parameters: `namespace`, `item_id`, `source_path`, `api_profile`.
Validation is a pure function `validate_equipment_parameters` in
`fabric/capabilities.py`, called by the planner like
`validate_recipe_parameters`. Out-of-vocabulary values fail planning with
`INVALID_PARAMETERS`.

Durability, repair, enchantability, toughness and knockback resistance are
not parameters: they come from the vanilla material on both platforms
(research Q1/Q2). Custom materials remain POST-ALPHA.

## 3. Platform API Profiles

The resolver derives `api_profile` from the resolved platform:

| `platform_id` | `api_profile` | Tool/weapon call | Armor call | Tool material | Armor material |
| --- | --- | --- | --- | --- | --- |
| `fabric-minecraft-1.21.11` | `yarn_1_21_11` | `Item.Settings#<subtype>(ToolMaterial.X, dmg, speed)` | `Item.Settings#armor(ArmorMaterials.X, EquipmentType.SLOT)` | `ToolMaterial.<MAT>` | `ArmorMaterials.<MAT>` (`CHAIN`) |
| `fabric-minecraft-26.2` | `mojang_26_2` | `Item.Properties#<subtype>(ToolMaterial.X, dmg, speed)` | `Item.Properties#humanoidArmor(ArmorMaterials.X, ArmorType.SLOT)` | `ToolMaterial.<MAT>` | `ArmorMaterials.<MAT>` (`CHAINMAIL`) |

The mapping lives in one data table (`fabric/equipment.py`) used by PRE_BUILD
and Brain; it is the only place with per-platform API names.

## 4. PRE_BUILD (`vertical_c_equipment_v1`)

Each equipment capability contributes a `build` validation with profile
`vertical_c_equipment_v1`. Deterministic source checks on the item source
file of the referenced `fabric.item`:

| Code | Check |
| --- | --- |
| `VERTICAL_C_SOURCE_MISSING` | the item source exists |
| `VERTICAL_C_EQUIPMENT_CALL_MISSING` | the platform call for the family (`.pickaxe(`, `.sword(`, `.armor(` / `.humanoidArmor(`) is present |
| `VERTICAL_C_MATERIAL_MISMATCH` | the expected platform material constant is present |
| `VERTICAL_C_SLOT_MISMATCH` | armor: the expected slot constant is present |
| `VERTICAL_C_API_PROFILE_MISMATCH` | the other profile's armor call or settings class is used |

Effective component values remain compiler/runtime authority.

## 5. Runtime Observation `ITEM_EQUIPMENT_SEMANTICS`

New `MinecraftObservationType.ITEM_EQUIPMENT_SEMANTICS`, profile
`equipment_semantics`, implemented in both certified harnesses.

- selector: `{"kind": "item", "item_id": "<ns>:<id>"}`
- parameters: `family`, `subtype` or `slot`, `material`, and for tool/weapon
  `attack_damage`, `attack_speed`
- expected: `{"semantics_match": true}`

The harness reads the registered item's default components and compares them
with the **vanilla material object itself** (no Python-side numeric tables):

| Check | Families | Expected |
| --- | --- | --- |
| `durability` | all | tool/weapon: `material.durability()`; armor: slot max damage from `material.durability()` |
| `repair_tag` | all | `REPAIRABLE` holder set is the material repair tag |
| `enchantable` | all | `material.enchantmentValue()` |
| `tool_speed` | tool | mining speed on the subtype reference block equals `material.speed()` |
| `tool_correct_for_drops` | tool | true on the subtype reference block |
| `weapon_component` | weapon | `WEAPON` component present |
| `attack_damage` | tool, weapon | main-hand attack damage modifier equals `attack_damage + material.attackDamageBonus()` |
| `attack_speed` | tool, weapon | main-hand attack speed modifier equals `attack_speed` |
| `equip_slot` | armor | `EQUIPPABLE.slot` equals the slot |
| `armor_defense` | armor | armor modifier equals `material.defense()[slot]` |
| `armor_toughness` | armor | toughness modifier equals `material.toughness()` (SHOULD; reported, required only when > 0) |

Subtype reference blocks: pickaxe `minecraft:stone`, axe `minecraft:oak_log`,
shovel `minecraft:dirt`, hoe `minecraft:hay_block`. Float comparison uses an
absolute tolerance of `1e-4`.

The result carries every check with `expected`, `actual` and `pass`, so a
failure names the exact property. A vanilla self-check
(`minecraft:iron_pickaxe`, `minecraft:iron_sword`, `minecraft:iron_helmet`)
must PASS in both harnesses; it proves the probe without a target mod.

The product resolver adds one `ITEM_EQUIPMENT_SEMANTICS` observation per
equipment instance to the existing single Vertical B runtime requirement,
correlated to that instance's requirement IDs.

## 6. Brain

`_VERTICAL_C_DOMAINS` (exactly eight) in `brain/precode.py`, served by the
curated source in `brain/vertical_a.py` with per-profile text generated from
the section 3 table: composition, item registration/settings, tool semantics,
weapon semantics, armor semantics, material and repair references, item assets
and recipes, platform versioning. Detection: a Vertical B request containing
`fabric.tool`, `fabric.weapon`, `fabric.armor` or an `equipment` object.
`max_needs = 8` is unchanged and asserted by tests.

## 7. Failure and Repair

No new failure path. PRE_BUILD violations and `ITEM_EQUIPMENT_SEMANTICS` FAIL
results flow through the existing FailureFact normalization, Semantic Repair,
FailureReconciler, ledger and CompletionGate. The observation error code is
`EQUIPMENT_SEMANTICS_MISMATCH`.

## 8. Lots

| Lot | Scope | Done when |
| --- | --- | --- |
| C1 | equipment vocabulary, `validate_equipment_parameters`, `fabric/equipment.py`, three registry definitions, planner hook | unit tests for valid/invalid parameters and planning composition pass |
| C2 | product resolver: `equipment` parsing, candidates, `api_profile`, runtime observations | resolver tests produce one coherent contract for the three-family request on both platforms |
| C3 | PRE_BUILD `vertical_c_equipment_v1` | positive and negative source tests per code |
| C4 | contracts/runner support for `ITEM_EQUIPMENT_SEMANTICS` | contract, launch-property and result-parsing tests |
| C5 | harness probe in 1.21.11 and 26.2 harnesses + vanilla self-check | both harnesses compile; live vanilla self-check PASS on both |
| C6 | Brain eight domains | precode tests incl. `max_needs = 8` |
| C7 | offline integration + live three-family acceptance + negative matrix | design positive and negative acceptance met; closure record |

Full test suite, `compileall` and `git diff --check` run at the end of every
lot.

## 9. Non-goals

Unchanged from the DESIGN: no custom materials, no equipment asset framework,
no simulation, no second item identity, planner, Brain or CompletionGate, no
platform other than 1.21.11 and 26.2.
