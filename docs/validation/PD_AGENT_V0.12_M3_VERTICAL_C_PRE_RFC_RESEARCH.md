# PD Agent v0.12 / M3 - Vertical C Pre-RFC Research

## Status

`RESEARCH - VERTICAL C OPEN QUESTIONS ANSWERED`

This document answers the eight open technical questions of
`docs/design/PD_AGENT_V0.12_M3_VERTICAL_C_DESIGN.md` with version-specific
evidence. It records facts and recommendations for the RFC. It does not
define schemas, failure codes or a file-by-file plan, and it authorizes no
implementation.

Baseline: `f3da30d` (`docs: define v0.12 Vertical C design`).

## Evidence Method

All API facts were read with `javap` (JDK 25.0.4) directly from the mapped
Minecraft jars already materialized by the certified harness fixtures. No
network access, no model claim and no decompiled third-party source was used.

| Platform | Jar |
| --- | --- |
| 1.21.11 / Yarn `1.21.11+build.6` | `tests/fixtures/l11_minecraft_harness/.gradle/loom-cache/minecraftMaven/net/minecraft/minecraft-merged-60febaed9d/1.21.11-net.fabricmc.yarn.1_21_11.1.21.11+build.6-v2/minecraft-merged-60febaed9d-1.21.11-net.fabricmc.yarn.1_21_11.1.21.11+build.6-v2.jar` |
| 26.2 / unobfuscated | `tests/fixtures/fabric_26_2_minecraft_harness/.gradle/loom-cache/minecraftMaven/net/minecraft/minecraft-merged-043a8b3edf/26.2/minecraft-merged-043a8b3edf-26.2.jar` |

Facts marked **bytecode** were confirmed by inspecting method bodies
(`javap -c`), not only signatures.

## Q1 - 1.21.11 construction and runtime inspection

There are no `PickaxeItem` or `SwordItem` classes on 1.21.11. Tools, weapons
and armor are plain `Item` instances configured through `Item.Settings`:

| Purpose | `net.minecraft.item.Item$Settings` method |
| --- | --- |
| Tool subtypes | `pickaxe(ToolMaterial, float attackDamage, float attackSpeed)`, `axe(...)`, `shovel(...)`, `hoe(...)` |
| Weapon (sword) | `sword(ToolMaterial, float attackDamage, float attackSpeed)` |
| Armor | `armor(ArmorMaterial, EquipmentType)` |

`AxeItem`, `ShovelItem` and `HoeItem` still exist for their block
interactions (stripping, path, tilling); pickaxe and sword have no subclass.

**Bytecode.** `ToolMaterial.applyToolSettings` / `applySwordSettings` call
`applyBaseSettings`, which sets `maxDamage`, `enchantable` and
`repairable(TagKey)` from the material, then add the `TOOL` component
(`ToolComponent` rules: never-drop for `incorrectBlocksForDrops`, mine-and-drop
for the subtype block tag at the material speed), `attributeModifiers`
(attack damage / speed) and, for swords, the `WEAPON` component.

**Bytecode.** `Settings.armor` sets `maxDamage` (via
`EquipmentType.getMaxDamage(material.durability())`), `attributeModifiers`
(via `ArmorMaterial.createAttributeModifiers(type)`: armor, toughness,
knockback resistance), `enchantable`, the `EQUIPPABLE` component (slot from
`EquipmentType.getEquipmentSlot()`, equip sound, `assetId`) and
`repairable(material.repairIngredient())`.

Runtime-inspectable item default components (`DataComponentTypes`):
`MAX_DAMAGE`, `ATTRIBUTE_MODIFIERS`, `TOOL`, `WEAPON`, `ENCHANTABLE`,
`EQUIPPABLE`, `REPAIRABLE`. Useful pure reads:
`ToolComponent.getSpeed(BlockState)`, `ToolComponent.isCorrectForDrops(BlockState)`,
`EquippableComponent.slot()`, `RepairableComponent.matches(ItemStack)`,
`WeaponComponent.itemDamagePerAttack()`.

## Q2 - 26.2 construction, inspection and Armor equipment asset

26.2 is structurally identical under Mojang names:

| 1.21.11 (Yarn) | 26.2 |
| --- | --- |
| `Item$Settings` | `Item$Properties` |
| `maxDamage(int)` | `durability(int)` |
| `pickaxe/axe/shovel/hoe/sword(ToolMaterial, float, float)` | same names and signatures |
| `armor(ArmorMaterial, EquipmentType)` | `humanoidArmor(ArmorMaterial, ArmorType)` |
| `attributeModifiers(...)` | `attributes(ItemAttributeModifiers)` |
| `DataComponentTypes` | `DataComponents` |
| `ToolComponent` / `WeaponComponent` | `component.Tool` / `component.Weapon` |
| `EquippableComponent` / `RepairableComponent` | `equipment.Equippable` / `enchantment.Repairable` |
| `ToolComponent.getSpeed` | `Tool.getMiningSpeed` |
| `RepairableComponent.matches` | `Repairable.isValidRepairItem` |
| `ArmorMaterials.CHAIN` | `ArmorMaterials.CHAINMAIL` |

**Bytecode.** `ToolMaterial.applyToolProperties` / `applySwordProperties`
(via `applyCommonProperties`) and `Properties.humanoidArmor` set exactly the
same components as their 1.21.11 counterparts.

**Armor equipment asset.** `ArmorMaterial.assetId()` points to an
`EquipmentAsset` key that is consumed only by client rendering. With a
**vanilla** armor material the key is a vanilla asset that ships with the
game, so no mod resource is required for functional loading on either
platform. An own `assets/<ns>/equipment/<name>.json` is only needed for a
custom armor material, which the DESIGN classifies as POST-ALPHA.

## Q3 - One Armor slot contract for all four slots

Yes. On both platforms a single method (`armor` / `humanoidArmor`) takes the
slot as an enum parameter (`HELMET`, `CHESTPLATE`, `LEGGINGS`, `BOOTS`; `BODY`
is animal armor and out of scope). Durability, defense and the equippable
slot are derived from that enum inside the same method body. There is no
per-slot class or code path. Representative live acceptance with helmet plus
offline coverage of the four enum values is technically sufficient; the
SHOULD four-slot regression remains valuable but is not a separate pipeline.

## Q4 - Smallest structured semantic probe

A server-side read of the registered item's **default components**, with no
gameplay, mining, combat or equipping simulation. Recommended evidence per
family:

| Family | Evidence (pure reads) |
| --- | --- |
| All | registry presence; `MAX_DAMAGE` value; `REPAIRABLE` matches the expected repair reference stack; `ENCHANTABLE` value (SHOULD) |
| Tool | `TOOL` present; speed on the subtype reference block equals the material speed; `isCorrectForDrops` on the subtype reference block is true; attack modifiers present |
| Weapon | `WEAPON` present; `ATTRIBUTE_MODIFIERS` contains attack damage and attack speed with the expected values |
| Armor | `EQUIPPABLE.slot` equals the expected slot; `ATTRIBUTE_MODIFIERS` contains armor (and, SHOULD, toughness / knockback resistance) for that slot with the expected values |

Subtype reference blocks are vanilla blocks in the subtype's mineable tag on
both platforms (recommended: pickaxe -> `minecraft:stone`, axe ->
`minecraft:oak_log`, shovel -> `minecraft:dirt`, hoe -> `minecraft:hay_block`).
The RFC must fix them and the material tier check.

Note: a sword also carries a `TOOL` component (cobweb / sword-efficient
rules), so `TOOL` presence alone must not classify a family.

Current harness reality: the existing `ITEM_COMPONENT_STATE` observation is a
controlled I2 profile (`harness_stack`, damage component only) and exists only
in the 1.21.11 harness; the 26.2 harness implements only
`REGISTRY_ENTRY_PRESENT`, `BLOCK_ITEM_ASSOCIATION` and `RECIPE_LOADED`.
Recommendation: one new bounded observation profile for item semantics,
implemented in both harnesses, rather than widening the I2 profile. This is
the "bounded Harness delta" the DESIGN anticipates.

## Q5 - Portable material and repair references

Identical constant sets on both platforms:

- Tool materials: `WOOD`, `STONE`, `COPPER`, `IRON`, `GOLD`, `DIAMOND`,
  `NETHERITE`.
- Armor materials: `LEATHER`, `COPPER`, `CHAIN`/`CHAINMAIL`, `IRON`, `GOLD`,
  `DIAMOND`, `NETHERITE` (plus `TURTLE_SCUTE` and `ARMADILLO_SCUTE`, which are
  special-purpose and should stay out of the Alpha set).
- Repair item tags: `*_TOOL_MATERIALS` (wooden, stone, copper, iron, gold,
  diamond, netherite) and `REPAIRS_*_ARMOR` (leather, chain, copper, iron,
  gold, diamond, netherite) exist with the same names on both.

The product contract should use a platform-neutral material vocabulary and
map `chain` to the per-platform constant name. Because the material already
sets the repair tag (bytecode, Q1/Q2), "repair reference when
platform-required" is satisfied by choosing a supported material. An
own-task repair item would need `repairable(Item)` after the material call;
the API exists on both platforms (`repairable(Item)` overload), so it is
technically possible, but it is a SHOULD, not a MUST.

## Q6 - ArtifactValidator without becoming a second authority

With vanilla materials, Vertical C adds no new mandatory resource kind: it
needs the item model, language entry and texture already handled by
`fabric.item_assets`, and recipes through `fabric.recipe`. ArtifactValidator
therefore only needs the existing required-entry mechanism for those item
resources. Semantic properties are not jar-inspectable facts and belong to
runtime evidence, keeping CompletionGate the only completion authority.

## Q7 - Three-family knowledge within `max_needs = 8`

The precode deriver selects a fixed domain tuple per vertical
(`src/pd_agent/brain/precode.py`, eight domains for Vertical A and for
Vertical B), served by the curated version-aware
`FabricVerticalAKnowledgeSource` (`src/pd_agent/brain/vertical_a.py`).

The frozen Knowledge Pack (104978 records) holds 1.21.11 knowledge only for
this area: FTS hits for `ToolMaterial` 26, `ArmorMaterial` 19,
`EquipmentType` 14, but `ArmorType` 0 and `humanoidArmor` 0. 26.2 knowledge
must therefore come from the curated source, as for Vertical B.

A semantically complete eight-domain set fits:

1. Vertical C composition (family over `fabric.item`);
2. item registration and settings/properties;
3. tool semantics (subtypes, material, mining rules);
4. weapon semantics (sword, attack damage/speed);
5. armor semantics (slot enum, material, defense);
6. material and repair references (portable set, tags);
7. item assets and recipe references;
8. platform versioning (Yarn vs unobfuscated names, table in Q2).

No escalation to Direction is needed. The RFC must keep the bound unchanged
and the tests must assert the eight-need ceiling.

## Q8 - Deterministic PRE_BUILD versus compiler/runtime

Deterministic before compilation (from the declared product contract):

- family and subtype / slot in the closed vocabulary;
- material in the portable set for the family (tool vs armor materials);
- required numeric properties present, finite and in range;
- referenced `fabric.item` exists and is unique per family instance;
- asset and recipe references resolve to declared or vanilla items;
- per-platform API choice consistent with the resolved platform profile.

Must remain compiler or runtime responsibility:

- that generated source actually calls the correct settings method
  (compiler and runtime evidence);
- effective component values after Minecraft applies material defaults
  (runtime probe);
- tag membership resolution of repair items (runtime, data-driven).

## Consequences for the RFC

- No custom material or equipment asset framework is needed for Alpha.
- Durability, repair, enchantability, toughness and knockback resistance are
  supplied by vanilla materials on both platforms; the SHOULD items in the
  DESIGN property table become cheap to observe and can be promoted to
  observed properties without new construction work.
- One new bounded runtime observation profile, implemented in both certified
  harnesses, is the main new technical surface.
- Brain needs eight curated, version-aware Vertical C domains; the frozen
  pack is not sufficient for 26.2.

## Change Matrix

| Area | Changed by this lot |
| --- | --- |
| Research evidence | YES - this document only |
| DESIGN / RFC / IMP | NO |
| Product code | NO |
| Tests | NO |
| Fixtures/caches | NO |

`PD_AGENT_V0.12_M3_VERTICAL_C_PRE_RFC_RESEARCH_COMPLETE`
