# PD Agent v0.12 / M3 - Vertical D RFC and Implementation Plan

## Status

`CLOSED - VERTICAL D (basic mobs / entities)`; see `docs/validation/PD_AGENT_V0.12_M3_VERTICAL_D_CLOSURE.md`.

Single document: research evidence, specification and implementation plan.
Scope comes from `docs/roadmap/PD_AGENT_ROADMAP_TO_ALPHA.md` ("Mobs /
entities": basic custom entities and mobs, health/damage/speed attributes,
drops, spawning, basic AI reusing vanilla behavior) and from the M3 design
order (Vertical D after Tools/Weapons/Armor).

## 1. Research Evidence

All facts below were read with `javap` (JDK 25.0.4) from the mapped jars
already used for Vertical C (`tests/fixtures/l11_minecraft_harness` Yarn
1.21.11+build.6 merged jar; `tests/fixtures/fabric_26_2_minecraft_harness`
26.2 merged jar) and from the Fabric API module jars in the certified Gradle
caches (1.21.11: object-builder 21.1.40, rendering 16.2.10, biome 17.1.1;
26.2: object-builder 24.1.0, rendering 25.3.2, biome 18.0.6).

| Fact | 1.21.11 (Yarn) | 26.2 (Mojang names) |
| --- | --- | --- |
| Entity type builder | `EntityType.Builder.create(EntityFactory, SpawnGroup)` | `EntityType.Builder.of(EntityFactory, MobCategory)` |
| Size / tracking | `dimensions(float,float)`, `maxTrackingRange(int)` | `sized(float,float)`, `clientTrackingRange(int)` |
| Build | `build(RegistryKey<EntityType<?>>)` | `build(ResourceKey<EntityType<?>>)` |
| Base constructors | `ZombieEntity`, `SpiderEntity`, `PigEntity`, `CowEntity` all `(EntityType<? extends Base>, World)` | `Zombie`, `Spider`, `Pig`, `Cow` all `(EntityType<? extends Base>, Level)` |
| Base attributes | `ZombieEntity.createZombieAttributes()`, `SpiderEntity.createSpiderAttributes()`, `PigEntity.createPigAttributes()` | `Zombie/Spider/Pig.createAttributes()` |
| Attribute ids | `EntityAttributes.MAX_HEALTH`, `MOVEMENT_SPEED`, `ATTACK_DAMAGE`, `ARMOR` (`RegistryEntry`) | `Attributes.MAX_HEALTH`, `MOVEMENT_SPEED`, `ATTACK_DAMAGE`, `ARMOR` (`Holder`) |
| Default attributes (Fabric API) | `FabricDefaultAttributeRegistry.register(type, builder)` | same class and signature shape |
| Renderer (Fabric API, client) | `EntityRendererRegistry.register(type, EntityRendererFactory<E>)` | same, with `EntityRendererProvider<E>` |
| Reusable renderers | `ZombieEntityRenderer`, `SpiderEntityRenderer<T extends SpiderEntity>`, `PigEntityRenderer`, `CowEntityRenderer` (ctor `(Context)`) | `ZombieRenderer`, `SpiderRenderer<T extends Spider>`, `PigRenderer`, `CowRenderer` |
| Spawn egg | `new SpawnEggItem(new Item.Settings().spawnEgg(type))` | `new SpawnEggItem(new Item.Properties().spawnEgg(type))` |
| Loot table key | `EntityType#getLootTableKey()` | `EntityType#getDefaultLootTable()` |
| Server-side creation | `EntityType#create(World, SpawnReason)` | `EntityType#create(Level, EntitySpawnReason)` |
| Natural spawning (Fabric API) | `BiomeModifications.addSpawn(Predicate<BiomeSelectionContext>, SpawnGroup, EntityType, weight, min, max)` | same with `MobCategory` |

Consequences:

1. `EntityRendererRegistry.register(EntityType<? extends E>, factory<E>)`
   accepts a subclass type with the vanilla renderer of its base. A custom
   mob that extends a vanilla base therefore renders with the vanilla model
   and texture, with no model code or model asset.
2. Attributes, renderer and natural spawning need Fabric API. PD Agent's
   product bootstrap already depends on Fabric API on both platforms
   (`bootstrap.py`, `platform_profiles.json`). The legacy
   `tests/fixtures/l11_fabric_fixture` does not, so Vertical D fails closed
   on projects without a Fabric API dependency.
3. Default attributes, loot table key, spawn egg link and spawned instance
   are all observable from a dedicated server. Rendering is not.

## 1b. Product Decision: Tinted Vanilla Textures (2026-12-21)

The promoter decided that early versions recolor vanilla art instead of
drawing new art: a ruby is a diamond with a red hue, its tools and armor are
the diamond ones recolored, and a ruby zombie is the vanilla zombie with a
reddish tone. This adds one transversal lot (T) before Vertical D:

- request: `assets: {"texture_strategy": "DERIVE", "texture_reference":
  "minecraft:item/diamond_sword", "tint": "#C0203A"}`;
- PD Agent (not the model) reads the vanilla PNG from the platform Minecraft
  jar in the Gradle cache, shifts the hue of the dominant saturated color
  band to the tint hue (other bands such as a zombie's clothes keep their
  colors, and the exact vanilla stick palette is protected so tool handles
  stay wooden even when they outnumber the head pixels) and writes the PNG into the mod before the agent
  starts; the transformation is deterministic and needs no new dependency
  (pure-Python PNG codec);
- the model only writes the item model pointing at `<ns>:item/<item_id>`;
  PRE_BUILD checks that reference and the derived file;
- if the vanilla jar cannot be found, the request degrades to REUSE of the
  untinted vanilla texture with a warning, never a dead end;
- mobs (Vertical D) use the same derivation for `textures/entity/<id>.png`
  and a renderer subclass that returns it;
- limitation: worn armor keeps the vanilla material look (the equipment
  asset belongs to custom armor materials, POST-ALPHA); the inventory icon is
  tinted.

## 2. Request Shape

Vertical D extends the existing JSON request with an optional top-level
`entities` list. Items and recipes are unchanged and may be combined (for
example an own-task drop item).

```json
{
  "items": [{"declaration_key": "ruby", "item_id": "ruby"}],
  "entities": [
    {"declaration_key": "ruby-zombie", "entity_id": "ruby_zombie",
     "base": "zombie",
     "attributes": {"max_health": 30.0, "movement_speed": 0.25,
                    "attack_damage": 4.0, "armor": 2.0},
     "drops": [{"kind": "capability", "declaration_key": "ruby",
                "min": 0, "max": 2}],
     "spawn_egg": true,
     "tint": "#C0182A",
     "natural_spawn": {"dimension": "overworld", "weight": 20,
                       "min_group": 1, "max_group": 3}}
  ],
  "recipes": []
}
```

Resolver rules (D2): `spawn_egg: true` registers `<entity_id>_spawn_egg`
(a string picks the id); drops with `kind: capability` resolve the item
declaration key to `<ns>:<item_id>`, others take a namespaced `item_id`;
`biomes` is accepted as an alias of `dimension`; `tint` derives the entity
texture from the base vanilla texture (or `texture_source`) and, when there is
a spawn egg, also the egg texture from `minecraft:item/<base>_spawn_egg`.
Without `tint` the entity and the egg reuse the vanilla textures. Entities
need the Fabric API in the project (`VERTICAL_D_FABRIC_API_MISSING`).

## 3. Capability

Implementation decision (D1): one capability `fabric.entity` carries the
whole basic mob instead of four linked capabilities. Drops reference items
by resolved namespaced id, the same way recipe ingredients do, so no extra
planner edges are needed.

| Parameter | Vocabulary / bounds |
| --- | --- |
| `base` | `zombie`, `spider` (hostile, `MONSTER`), `pig`, `cow` (passive, `CREATURE`) |
| `attributes` | `max_health` [1, 1024], `movement_speed` [0, 1], `attack_damage` [0, 64] (hostile only), `armor` [0, 30]; omitted keys keep the vanilla base value |
| `drops` | `item_id` (namespaced, vanilla or own-task), `min`/`max` in [0, 64] |
| `spawn_egg_item_id` | optional; registers `<id>` as a spawn egg |
| `natural_spawn` | optional; `dimension` in {`overworld`, `nether`, `end`}, `weight` [1, 100], group [1, 8] |
| texture | optional `tint` (+ `texture_source`, default the base texture) through lot T |

Validation is `validate_entity_parameters` in `fabric/entities.py`, called
by the planner. Out-of-vocabulary values fail planning.

## 4. Platform Profile

One `EntityApiProfile` per platform in `fabric/entities.py`, the single table
for builder, base class, renderer, attribute and spawn-group names plus exact
imports, consumed by PRE_BUILD and the Brain (same pattern as
`EquipmentApiProfile`).

## 5. Mutations

- `source_path`: entity class + registration (main source set).
- `client_source_path`: client entrypoint class that registers the renderer;
  `fabric.mod.json` gains a `client` entrypoint.
- `data/<ns>/loot_table/entities/<entity_id>.json` when drops are declared.
- spawn egg: `assets/<ns>/models/item/<egg>.json`,
  `assets/<ns>/items/<egg>.json` and the `item.<ns>.<egg>` language entry;
  `entity.<ns>.<entity_id>` language entry for the entity.
- tinted textures (`textures/entity/<id>.png`, `textures/item/<egg>.png`) are
  written by PD Agent before the agent runs (lot T), not by the agent.

## 6. PRE_BUILD (`vertical_d_entity_v1`)

- Fabric API dependency present in the build script (else
  `VERTICAL_D_FABRIC_API_MISSING`).
- Entity source exists, extends the profile base class, builds the type with
  the profile builder and registers it under `<ns>:<entity_id>`.
- `FabricDefaultAttributeRegistry.register` present; each declared attribute
  constant present.
- Client source registers the profile renderer through
  `EntityRendererRegistry.register`; `fabric.mod.json` lists it as `client`.
- Loot table JSON valid: `minecraft:entity` type, entries match declared
  drops (vanilla ids or own-task ids).
- Spawn egg uses the profile `spawnEgg(` settings call.
- Natural spawn uses `BiomeModifications.addSpawn` with the declared weight.

## 7. Runtime Observation `ENTITY_SEMANTICS`

One observation per entity, run by both harnesses on a dedicated server:

- type registered under the expected id, spawn group as declared;
- `create(world, reason)` yields an instance of the vanilla base class;
- default attributes exist and each declared attribute base value matches
  (tolerance 1e-4); undeclared ones match the vanilla base;
- loot table key resolves to a loaded loot table when drops are declared;
- spawn egg item registered and linked to the type when declared;
- natural spawn entry present with the declared weight in a sampled biome of
  the selected dimension when declared.

Failure code `ENTITY_SEMANTICS_MISMATCH` with per-check expected/actual, like
`ITEM_EQUIPMENT_SEMANTICS`. Rendering is outside runtime evidence and is
covered by PRE_BUILD only; this limitation is recorded in the closure.

## 8. Brain

New curated domains (bounded by `max_needs = 8`): `vertical_d_composition`,
`entity_registration`, `entity_attributes`, `entity_rendering`,
`entity_drops`, `spawn_egg`, `natural_spawn`, `entity_platform_api`. API
domains carry the platform profile snippets and imports, verified by the live
probes before closure.

## 9. Lots

| Lot | Content | Closed by |
| --- | --- | --- |
| T | PNG codec + dominant-hue tint, resolver DERIVE+tint, workspace preparation step, PRE_BUILD reference check | unit tests + live Codex run with a tinted ruby set |
| D1 | `fabric/entities.py` profiles + vocabulary; four capabilities in registry/planner | unit tests |
| D2 | Request resolver: `entities` list -> capabilities, mutations, observations; Fabric API preflight | unit tests |
| D3 | PRE_BUILD `vertical_d_entity_v1` | unit tests |
| D4 | Runtime contract + runner + both harness probes `ENTITY_SEMANTICS` | harness compile + unit tests |
| D5 | Brain domains | unit tests |
| D6 | Offline chain test (resolver -> PRE_BUILD -> runtime stub -> CompletionGate) | integration test |
| D7 | Live probes on both platforms with a hand-written mod, then Codex agent E2E on both platforms | live runs + closure |

## 10. Non-goals

Custom models, hand-drawn textures (Vertical F), custom AI goals
(Vertical E), projectiles, non-living entities, boss bars, breeding rules,
entity block interactions and custom spawn restrictions.

## 11. Lot T Evidence (2026-12-21)

- PNG codec: all 1443 vanilla item and entity textures of the 1.21.11 jar
  decode and re-encode losslessly.
- Visual check on diamond, all diamond tools and armor icons, iron and gold
  tools and the zombie skin: the material recolors, handles stay wooden,
  zombie clothes keep their colors.
- Live Codex run (1.21.11, ruby set derived from diamond with `#C0203A`):
  COMPLETE with 7 Codex calls, 1 build and the first runtime PASS; the
  built jar contains the four tinted textures and every item model points
  at `pdagentl11:item/<id>`. This run exposed the pickaxe handle problem
  fixed by the protected stick palette.
