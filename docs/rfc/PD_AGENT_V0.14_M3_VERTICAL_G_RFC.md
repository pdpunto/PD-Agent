# PD Agent v0.14 M3 Vertical G: Behavior, Food and Effects (RFC + Plan)

Status: OPEN
Branch: `v0.14-vertical-g`
Platforms: Fabric 1.21.11 (Yarn) and Fabric 26.2 (Mojang)

## Goal

Until Vertical E, PD Agent delivers content that only exists: blocks, items,
equipment, materials and basic mobs. Vertical G makes content do something:

- a sword that strikes lightning on the mob it hits;
- a staff that teleports the player a few blocks forward when used;
- a block that heals whoever stands on it;
- a food that feeds like a golden apple and gives night vision.

As in every vertical, PD Agent delivers a behavior only if it can prove it in
the game before handing over the jar.

## Principle: Bounded Triggers x Actions

A behavior is one trigger plus one action with bounded parameters. Free-form
code is not accepted: each pair has a known observable result that the
runtime probe can measure.

| Trigger | On | Vanilla hook |
| --- | --- | --- |
| `on_use` | item | right click in the air |
| `on_hit` | item | melee hit on a living entity |
| `on_eat` | item | eating finished (food) |
| `on_step` | block | an entity walks on the block |
| `on_use` | block | right click on the block |

| Action | Parameters (bounded) | Target |
| --- | --- | --- |
| `apply_effect` | vanilla effect id, `seconds` 1-600, `level` 1-5 | `self` or `target` |
| `heal` | `amount` 1-20 half hearts | `self` or `target` |
| `damage` | `amount` 1-20 half hearts | `target` |
| `ignite` | `seconds` 1-30 | `target` |
| `lightning` | none | target position |
| `launch` | `strength` 0.5-3.0 upward | `self` or `target` |
| `teleport_forward` | `blocks` 4-32, lands on a safe spot or does nothing | `self` |

Rules:

- `on_hit` targets the hit entity; `on_use` and `on_step` target the user,
  except `damage`, `ignite` and `lightning`, which need a hit target and are
  rejected for them.
- `on_use` on an item always has a cooldown (default 1 s, up to 60 s) and a
  durability cost of 1 when the item has durability.
- Up to 3 behaviors per item or block.
- `on_step` acts at most once a second while an entity stands on the block.

PD Agent fills every missing parameter with a balanced default
(`lightning` on hit: 25 % chance unless the request says always; effects:
level 1, 10 s) and never asks. Its choices go to the run report.

A request outside the vocabulary (for example "explodes and destroys the
area") is mapped to the closest supported action when one is clearly close;
otherwise that behavior is dropped and the drop is recorded in the run report.
The rest of the mod is still delivered.

## Food: Copy a Vanilla Model

Food follows the Vertical E principle: PD Agent picks the closest vanilla
food and copies its nutrition, saturation, eating time and effects from the
game jar, so it is balanced like the game.

| Kind | Vanilla models |
| --- | --- |
| snack | cookie, apple, sweet berries |
| meal | bread, baked potato, cooked beef |
| magic | golden apple, enchanted golden apple, honey bottle |

`on_eat` behaviors add effects on top of the model. Food is an item with
the food and consumable components; it does not need behavior Java.

## Request

```json
{
  "items": [
    {
      "item_id": "thunder_sword",
      "display_name": "Thunder Sword",
      "equipment": {"family": "weapon", "subtype": "sword", "material": "diamond"},
      "behaviors": [{"trigger": "on_hit", "action": "lightning"}]
    },
    {
      "item_id": "glow_berry_pie",
      "display_name": "Glow Pie",
      "food": {"model": "minecraft:golden_apple"},
      "behaviors": [
        {"trigger": "on_eat", "action": "apply_effect", "effect": "minecraft:night_vision", "seconds": 120}
      ]
    }
  ],
  "blocks": [
    {
      "block_id": "healing_pad",
      "vanilla_block": "minecraft:smooth_stone",
      "behaviors": [
        {"trigger": "on_step", "action": "apply_effect", "effect": "minecraft:regeneration", "seconds": 5}
      ]
    }
  ]
}
```

`behaviors` and `food` are new optional keys on the existing item and block
declarations, so behaviors combine with Verticals A-E (a sapphire sword can
strike lightning).

## Who Writes What

- PD Agent: the contract with every behavior and its parameters, food values
  copied from the vanilla model, lang names, and the player guide.
- The model: the Java item and block classes that override the vanilla hook
  and run the action, using per-platform snippets from the Brain.
- PRE_BUILD `vertical_g_behavior_v1`: each behavior's class overrides the
  right hook, uses the declared effect ids, and is loaded at startup (the
  Vertical E reachability check); food items declare both components.

## Runtime Proof: `BEHAVIOR_SEMANTICS`

One observation per behavior. The harness probe creates a Fabric API
`FakePlayer` (available on both platforms) on a safe platform in the
overworld, triggers the behavior for real and measures the result:

| Action | Setup | Pass when |
| --- | --- | --- |
| `apply_effect` | none | target has the effect at the declared level, duration within one second |
| `heal` | target health set low | health rose by the amount |
| `damage` | spawned zombie | health fell by the amount (plus weapon damage for `on_hit`) |
| `ignite` | spawned zombie | target is on fire |
| `lightning` | spawned zombie, chance forced to 100 % | a lightning bolt exists at the target |
| `launch` | none | upward velocity at least the strength |
| `teleport_forward` | clear corridor ahead | position moved forward by the distance, within one block |
| cooldown | use twice | second use has no effect and the cooldown is active |
| food | hunger set low | nutrition and saturation match the model, plus the declared effects |

Chances are tested with a forced roll so the probe is deterministic.

## Player Guide

The README next to the jar gains an "Abilities" section in the request
language: for each item and block, what it does, when, and its cooldown;
for food, the hunger it restores and its effects.

## Lots

| Lot | Content |
| --- | --- |
| G1 | This RFC |
| G2 | Behavior vocabulary, defaults and bounds; `fabric.behavior` and `fabric.food` capabilities; resolver keys `behaviors` and `food`; vanilla food reader (both jars). Done: `fabric/behaviors.py` normalizes behaviors (defaults, clamping, drops recorded in `decisions`) and picks the food model from the name. Food values and effects were read with javap and are identical on both jars. Food items go to the new `food_and_drinks` tab. Blocks gain the `plain` role (stone-like full cubes), whose self-drop loot table and pickaxe tag PD Agent writes |
| G3 | PRE_BUILD `vertical_g_behavior_v1`. Done: `vertical_g_behavior_v1` checks per behavior the hook override, the action call and the effect constant, `getRandom` for a hit chance, the cooldown call for item use, `super` in the eating hook, that the class is registered (`new Class(`), and no names of the other mappings. `vertical_g_food_v1` checks that the settings copy the vanilla food and consumable constants. Per-platform names live in `BEHAVIOR_API_PROFILES` and were verified with javap on both jars (in Yarn 1.21.11 the velocity sync flag is `knockedBack`, in Mojang `hurtMarked`). Plain blocks report missing PD Agent data files |
| G4 | Brain domains: per-platform snippets for each hook and action, verified with `javap` on both jars. Done: `BEHAVIOR_API_PROFILES` holds hook and action templates; `render_hook` writes the whole overriding method of one owner and trigger. The contract targets give Codex that exact method per item or block and the exact food call, and PRE_BUILD repeats it when the hook is missing. Vertical G is detected before the other verticals and serves up to eight domains (hooks, actions, item registration, platform, then food, blocks or equipment as the request needs). A unit test compiles every rendered hook and action with javac against the 1.21.11 and 26.2 game jars (skipped where the jars are absent). On 26.2 the lightning bolt type is `EntityTypes.LIGHTNING_BOLT` |
| G5 | Runtime contract `BEHAVIOR_SEMANTICS`, runner, both harness probes with `FakePlayer`; live probe with a hand-written mod on both platforms. Done: the resolver adds one observation per item or block with behaviors or food. The runner passes owner, behaviors (`trigger/action/target/effect/level/ticks/value/chance`, comma-separated), cooldown and food model as shell-safe properties. Each probe builds a stone arena high above the spawn, puts a `FakePlayer` and a zombie target in it, and calls the real hooks (`use`, `postHit`/`hurtEnemy`, `finishUsing`, `onSteppedOn`/`stepOn`, block use). It measures each action: effect and level, health gained or lost, fire, a lightning bolt near the target, upward speed, forward distance. A behavior with a chance is retried until a miss is less likely than one in a million (at most 400 tries). It also checks the use cooldown, and that the food and consumable components match the vanilla food and feed the same. The `on_step` hook now acts when `age`/`tickCount` is a multiple of 20 (once a second, no world time needed). Live check on 1.21.11 and 26.2 with a hand-written mod (sword with lightning and slowness, rod with fire and damage, staff with teleport and speed, golden-apple pie with night vision, berry that heals, regeneration pad, launch pad): all seven owners PASS, and two negative cases (a missing lightning, a wrong food model) FAIL as they should |
| G6 | Player guide "Abilities" section. Done: `player_guide` writes the README next to the jar for materials, abilities or both. Each item and block with behaviors or food gets one line per ability ("Hit a mob: calls lightning down on the mob (25% of the time).") planned with the same `plan_behaviors`/`plan_food` as the contract, so defaults, clamped values, the dropped `on_eat` of equipment and the food chosen for `on_eat` match the jar. Food says which vanilla food it copies and whether it can be eaten when full; items used with right-click show the wait between uses. Effect and food names come from the game's en_us and es_es files. The guide is in Spanish when a material of the request is, otherwise in English |
| G7 | Offline chain test, Codex E2E on both platforms, manual in-game test (hit a mob with the thunder sword, eat the pie, stand on the pad) |

## Non-goals

- New status effects (custom icons and logic); only vanilla effects for now.
- Explosions that break blocks, projectiles and thrown items.
- Machines with interfaces, block entities with timers or inventories.
- New enchantments.
- Mob AI changes.
- Free-form behavior code outside the vocabulary.
