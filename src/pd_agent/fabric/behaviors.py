"""Bounded Vertical G vocabulary: behaviors (trigger x action) and food.

A behavior is one trigger plus one action with bounded parameters, so the
runtime probe can measure its result. PD Agent fills missing values with
balanced defaults, clamps values out of bounds and drops what it cannot
support; every such decision is recorded for the run report, never shown to
the end user.

Vanilla food values were read with javap from FoodComponents/Foods and
ConsumableComponents/Consumables; they are identical on 1.21.11 and 26.2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any, Mapping

from .capabilities import CapabilityModelError


TRIGGERS_BY_OWNER: Mapping[str, tuple[str, ...]] = {
    "item": ("on_use", "on_hit", "on_eat"),
    "block": ("on_step", "on_use"),
}
ACTIONS = ("apply_effect", "heal", "damage", "ignite", "lightning", "launch", "teleport_forward")
# These act on the entity that was hit, so they need on_hit.
HIT_ONLY_ACTIONS = frozenset({"damage", "ignite", "lightning"})
TARGETS = ("self", "target")
MAX_BEHAVIORS = 3

# Vanilla effects with a duration, present on both platforms. Instant ones
# map to heal and damage; omens and raid effects are not item effects.
VANILLA_EFFECTS = (
    "speed", "slowness", "haste", "mining_fatigue", "strength", "jump_boost", "nausea", "regeneration",
    "resistance", "fire_resistance", "water_breathing", "invisibility", "blindness", "night_vision", "hunger",
    "weakness", "poison", "wither", "health_boost", "absorption", "glowing", "levitation", "luck", "unluck",
    "slow_falling", "conduit_power", "dolphins_grace", "darkness",
)
_INSTANT_EFFECTS = {"instant_health": "heal", "instant_damage": "damage"}

# (min, max) of each parameter; numbers outside are clamped.
BOUNDS: Mapping[str, tuple[float, float]] = {
    "seconds": (1, 600),
    "level": (1, 5),
    "amount": (1, 20),
    "ignite_seconds": (1, 30),
    "strength": (0.5, 3.0),
    "blocks": (4, 32),
    "chance": (0.05, 1.0),
    "cooldown_seconds": (0.5, 60),
}
_INTEGER_PARAMETERS = frozenset({"seconds", "level", "amount", "ignite_seconds", "blocks"})
DEFAULTS: Mapping[str, Mapping[str, Any]] = {
    "apply_effect": {"seconds": 10, "level": 1},
    "heal": {"amount": 4},
    "damage": {"amount": 4},
    "ignite": {"seconds": 4},
    "lightning": {},
    "launch": {"strength": 1.0},
    "teleport_forward": {"blocks": 8},
}
# A lightning bolt on every hit is too strong; other hit actions always apply.
DEFAULT_HIT_CHANCE: Mapping[str, float] = {"lightning": 0.25}
DEFAULT_USE_COOLDOWN_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class BehaviorPlan:
    """Normalized behaviors of one item or block, with PD Agent's decisions."""

    behaviors: tuple[Mapping[str, Any], ...]
    use_cooldown_seconds: float | None
    decisions: tuple[str, ...] = ()

    @property
    def needs_food(self) -> bool:
        return any(item["trigger"] == "on_eat" for item in self.behaviors)


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _bounded(name: str, bound: str, raw: Mapping[str, Any], default: Any, decisions: list[str], where: str) -> Any:
    value = raw.get(name)
    if value is None:
        return default
    number = _number(value)
    if number is None:
        decisions.append(f"{where}: {name} {value!r} is not a number; used {default}")
        return default
    low, high = BOUNDS[bound]
    clamped = min(max(number, low), high)
    if clamped != number:
        decisions.append(f"{where}: {name} {value!r} clamped to {clamped:g}")
    return int(round(clamped)) if bound in _INTEGER_PARAMETERS else round(clamped, 2)


def _effect_id(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    name = value.strip().lower()
    if name.startswith("minecraft:"):
        name = name.split(":", 1)[1]
    return name or None


def plan_behaviors(owner: str, raw_behaviors: Any) -> BehaviorPlan:
    """Normalize one owner's behaviors; never raises for content, only records."""
    if owner not in TRIGGERS_BY_OWNER:
        raise CapabilityModelError(f"behavior owner must be one of: {', '.join(TRIGGERS_BY_OWNER)}")
    if raw_behaviors is None:
        return BehaviorPlan((), None)
    if isinstance(raw_behaviors, Mapping):
        raw_behaviors = (raw_behaviors,)
    if not isinstance(raw_behaviors, (list, tuple)):
        raise CapabilityModelError("behaviors must be a list of objects")
    decisions: list[str] = []
    behaviors: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    cooldowns: list[float] = []
    for index, raw in enumerate(raw_behaviors):
        where = f"behavior {index + 1}"
        if not isinstance(raw, Mapping):
            decisions.append(f"{where}: not an object; dropped")
            continue
        trigger = raw.get("trigger")
        action = raw.get("action")
        effect = None
        if action == "apply_effect":
            effect = _effect_id(raw.get("effect"))
            if effect in _INSTANT_EFFECTS:
                decisions.append(f"{where}: instant effect {effect} applied as {_INSTANT_EFFECTS[effect]}")
                action = _INSTANT_EFFECTS[effect]
                effect = None
        if trigger not in TRIGGERS_BY_OWNER[owner]:
            decisions.append(f"{where}: trigger {trigger!r} is not supported on a {owner}; dropped")
            continue
        if action not in ACTIONS:
            decisions.append(f"{where}: action {action!r} is not supported; dropped")
            continue
        if action in HIT_ONLY_ACTIONS and trigger != "on_hit":
            decisions.append(f"{where}: {action} needs a hit target, not {trigger}; dropped")
            continue
        if action == "teleport_forward" and (owner, trigger) != ("item", "on_use"):
            decisions.append(f"{where}: teleport_forward only works when an item is used; dropped")
            continue
        if action == "apply_effect" and effect not in VANILLA_EFFECTS:
            decisions.append(f"{where}: effect {raw.get('effect')!r} is not a supported vanilla effect; dropped")
            continue
        if len(behaviors) == MAX_BEHAVIORS:
            decisions.append(f"{where}: more than {MAX_BEHAVIORS} behaviors; dropped")
            continue
        behavior: dict[str, Any] = {"trigger": trigger, "action": action}
        if action == "apply_effect":
            behavior["effect"] = f"minecraft:{effect}"
            behavior["seconds"] = _bounded("seconds", "seconds", raw, DEFAULTS[action]["seconds"], decisions, where)
            behavior["level"] = _bounded("level", "level", raw, DEFAULTS[action]["level"], decisions, where)
        elif action in {"heal", "damage"}:
            behavior["amount"] = _bounded("amount", "amount", raw, DEFAULTS[action]["amount"], decisions, where)
        elif action == "ignite":
            behavior["seconds"] = _bounded("seconds", "ignite_seconds", raw, DEFAULTS[action]["seconds"], decisions, where)
        elif action == "launch":
            behavior["strength"] = _bounded("strength", "strength", raw, DEFAULTS[action]["strength"], decisions, where)
        elif action == "teleport_forward":
            behavior["blocks"] = _bounded("blocks", "blocks", raw, DEFAULTS[action]["blocks"], decisions, where)
        behavior["target"] = _target(trigger, action, raw.get("target"), decisions, where)
        if trigger == "on_hit":
            behavior["chance"] = _bounded("chance", "chance", raw, DEFAULT_HIT_CHANCE.get(action, 1.0), decisions, where)
        identity = tuple(sorted((key, str(value)) for key, value in behavior.items() if key in {"trigger", "action", "effect", "target"}))
        if identity in seen:
            decisions.append(f"{where}: duplicate of an earlier behavior; dropped")
            continue
        seen.add(identity)
        if trigger == "on_use":
            cooldowns.append(_bounded(
                "cooldown_seconds", "cooldown_seconds", raw, DEFAULT_USE_COOLDOWN_SECONDS, decisions, where
            ))
        behaviors.append(behavior)
    use_cooldown = max(cooldowns) if cooldowns and owner == "item" else None
    return BehaviorPlan(tuple(behaviors), use_cooldown, tuple(decisions))


def _target(trigger: str, action: str, requested: Any, decisions: list[str], where: str) -> str:
    if trigger != "on_hit" or action in HIT_ONLY_ACTIONS:
        fixed = "target" if trigger == "on_hit" else "self"
        if requested not in (None, fixed):
            decisions.append(f"{where}: target {requested!r} not possible for {action} on {trigger}; used {fixed}")
        return fixed
    if requested in TARGETS:
        return str(requested)
    if requested is not None:
        decisions.append(f"{where}: target {requested!r} unknown; used target")
    return "target"


# --- Food -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FoodEffect:
    effect: str
    seconds: int
    level: int
    chance: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {"effect": f"minecraft:{self.effect}", "seconds": self.seconds, "level": self.level, "chance": self.chance}


@dataclass(frozen=True, slots=True)
class VanillaFood:
    name: str
    kind: str
    nutrition: int
    saturation_modifier: float
    always_edible: bool = False
    eat_seconds: float = 1.6
    effects: tuple[FoodEffect, ...] = field(default=())

    @property
    def saturation(self) -> float:
        """Saturation points the food gives, as the game computes them."""
        return round(self.nutrition * self.saturation_modifier * 2.0, 2)


# Plain edible items only: no bowls or bottles left behind, no plantable
# items, no harmful foods.
VANILLA_FOODS: Mapping[str, VanillaFood] = {food.name: food for food in (
    VanillaFood("cookie", "snack", 2, 0.1),
    VanillaFood("apple", "snack", 4, 0.3),
    VanillaFood("melon_slice", "snack", 2, 0.3),
    VanillaFood("dried_kelp", "snack", 1, 0.3, eat_seconds=0.8),
    VanillaFood("bread", "meal", 5, 0.6),
    VanillaFood("baked_potato", "meal", 5, 0.6),
    VanillaFood("pumpkin_pie", "meal", 8, 0.3),
    VanillaFood("cooked_beef", "meal", 8, 0.8),
    VanillaFood("cooked_porkchop", "meal", 8, 0.8),
    VanillaFood("cooked_chicken", "meal", 6, 0.6),
    VanillaFood("cooked_mutton", "meal", 6, 0.8),
    VanillaFood("cooked_salmon", "meal", 6, 0.8),
    VanillaFood("cooked_cod", "meal", 5, 0.6),
    VanillaFood("golden_carrot", "magic", 6, 1.2),
    VanillaFood("golden_apple", "magic", 4, 1.2, always_edible=True, effects=(
        FoodEffect("regeneration", 5, 2), FoodEffect("absorption", 120, 1),
    )),
    VanillaFood("enchanted_golden_apple", "magic", 4, 1.2, always_edible=True, effects=(
        FoodEffect("regeneration", 20, 2), FoodEffect("resistance", 300, 1),
        FoodEffect("fire_resistance", 300, 1), FoodEffect("absorption", 120, 4),
    )),
)}
DEFAULT_FOOD = "bread"

# Words in a food's id or name -> the vanilla food it resembles.
_FOOD_HINTS: tuple[tuple[str, str], ...] = (
    (r"enchant|divine|legendary|celestial", "enchanted_golden_apple"),
    (r"gold|golden|magic|elixir|ambrosia", "golden_apple"),
    (r"pie|cake|pizza|tart|pastry", "pumpkin_pie"),
    (r"steak|beef|burger|meat|ham|bacon|pork|sausage", "cooked_beef"),
    (r"chicken|wing|nugget", "cooked_chicken"),
    (r"fish|salmon|sushi|tuna|cod", "cooked_salmon"),
    (r"cookie|candy|chocolate|sweet|biscuit|donut|muffin", "cookie"),
    (r"apple|pear|peach|cherry|berry|orange|banana|mango|grape|plum|fruit|lemon", "apple"),
    (r"melon|watermelon", "melon_slice"),
    (r"potato|fries", "baked_potato"),
    (r"kelp|seaweed|snack|chip", "dried_kelp"),
    (r"bread|sandwich|toast|bun|bagel", "bread"),
)


def choose_food_model(*names: str) -> tuple[VanillaFood, str]:
    """The vanilla food a new food resembles, with the reason for the report."""
    text = " ".join(name.lower().replace("_", " ") for name in names if isinstance(name, str))
    for pattern, food in _FOOD_HINTS:
        if re.search(pattern, text):
            return VANILLA_FOODS[food], f"name matches {food}"
    return VANILLA_FOODS[DEFAULT_FOOD], f"no hint in the name; default {DEFAULT_FOOD}"


def plan_food(raw_food: Any, *names: str) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Food parameters copied from the chosen vanilla food, plus decisions."""
    decisions: list[str] = []
    requested = raw_food.get("model") if isinstance(raw_food, Mapping) else None
    model_name = _effect_id(requested)
    if model_name in VANILLA_FOODS:
        food = VANILLA_FOODS[str(model_name)]
        decisions.append(f"food copies {food.name} (requested)")
    else:
        if requested is not None:
            decisions.append(f"food model {requested!r} is not supported")
        food, reason = choose_food_model(*names)
        decisions.append(f"food copies {food.name} ({reason})")
    parameters = {
        "model": f"minecraft:{food.name}",
        "nutrition": food.nutrition,
        "saturation": food.saturation,
        "saturation_modifier": food.saturation_modifier,
        "always_edible": food.always_edible,
        "eat_seconds": food.eat_seconds,
        "effects": [effect.to_dict() for effect in food.effects],
    }
    return parameters, tuple(decisions)


# --- Per-platform source API (verified with javap on both jars) ------------


@dataclass(frozen=True, slots=True)
class BehaviorApiProfile:
    """Names one certified platform uses for behavior hooks, actions and food."""

    api_profile: str
    platform_id: str
    # (owner, trigger) -> overridden method name
    hooks: Mapping[tuple[str, str], str]
    effect_class: str
    effect_instance: str
    add_effect: str
    # action -> call that performs it
    action_calls: Mapping[str, str]
    cooldown_call: str
    velocity_flag: str
    food_class: str
    consumable_class: str
    # vanilla food -> its consumable constant; other foods use the default one
    consumables: Mapping[str, str]
    # Names that only exist on the other platform's mappings.
    foreign_names: tuple[str, ...]
    # (owner, trigger) -> whole overriding method; <BODY> receives the actions
    # and a server world variable named `server` is in scope there.
    hook_templates: Mapping[tuple[str, str], str] = field(default_factory=dict)
    # action -> statements; <E> is the entity acted on, <N> the action value.
    action_templates: Mapping[str, str] = field(default_factory=dict)
    chance_template: str = ""
    imports: tuple[str, ...] = ()

    def render_action(self, behavior: Mapping[str, Any], entity: str) -> str:
        action = str(behavior["action"])
        value = {
            "apply_effect": f"{self.effect_constant(str(behavior.get('effect', 'speed')))}, "
                            f"{int(behavior.get('seconds', 10)) * 20}, {int(behavior.get('level', 1)) - 1}",
            "heal": f"{float(behavior.get('amount', 4)):g}F",
            "damage": f"{float(behavior.get('amount', 4)):g}F",
            "ignite": f"{float(behavior.get('seconds', 4)):g}F",
            "launch": f"{float(behavior.get('strength', 1.0))}",
            "teleport_forward": str(int(behavior.get("blocks", 8))),
        }.get(action, "")
        code = self.action_templates[action].replace("<E>", entity).replace("<N>", value)
        chance = behavior.get("chance")
        if isinstance(chance, (int, float)) and chance < 1.0:
            code = self.chance_template.replace("<CHANCE>", f"{float(chance):g}F").replace("<BODY>", code)
        return "{ " + code + " }"

    def render_hook(
        self, owner: str, trigger: str, behaviors: Any, cooldown_seconds: float | None = None,
    ) -> str:
        """The whole overriding method that runs every behavior of one trigger."""
        template = self.hook_templates[(owner, trigger)]
        statements = []
        for behavior in behaviors:
            if behavior.get("trigger") != trigger:
                continue
            entity = _HOOK_VARIABLES[(owner, trigger)]["target" if behavior.get("target") == "target" else "self"]
            statements.append(self.render_action(behavior, entity))
        ticks = int(round((cooldown_seconds or DEFAULT_USE_COOLDOWN_SECONDS) * 20))
        return template.replace("<BODY>", "\n        ".join(statements)).replace("<COOLDOWN_TICKS>", str(ticks))

    def effect_constant(self, effect: str) -> str:
        return f"{self.effect_class}.{effect.split(':', 1)[-1].upper()}"

    def food_call(self, model: str) -> str:
        """The settings call that copies a vanilla food and its consumable."""
        name = model.split(":", 1)[-1]
        food = f"{self.food_class}.{name.upper()}"
        consumable = self.consumables.get(name)
        if consumable is None:
            return f".food({food})"
        return f".food({food}, {self.consumable_class}.{consumable})"


# Entity variables in scope in each hook template.
_HOOK_VARIABLES: Mapping[tuple[str, str], Mapping[str, str]] = {
    ("item", "on_use"): {"self": "user", "target": "user"},
    ("item", "on_hit"): {"self": "attacker", "target": "target"},
    ("item", "on_eat"): {"self": "user", "target": "user"},
    ("block", "on_step"): {"self": "living", "target": "living"},
    ("block", "on_use"): {"self": "player", "target": "player"},
}

_YARN_HOOKS: Mapping[tuple[str, str], str] = {
    ("item", "on_use"): """@Override
public ActionResult use(World world, PlayerEntity user, Hand hand) {
    ItemStack stack = user.getStackInHand(hand);
    if (world instanceof ServerWorld server) {
        <BODY>
        user.getItemCooldownManager().set(stack, <COOLDOWN_TICKS>);
        if (stack.isDamageable()) stack.damage(1, user, hand);
    }
    return ActionResult.SUCCESS;
}""",
    ("item", "on_hit"): """@Override
public void postHit(ItemStack stack, LivingEntity target, LivingEntity attacker) {
    if (target.getEntityWorld() instanceof ServerWorld server) {
        <BODY>
    }
    super.postHit(stack, target, attacker);
}""",
    ("item", "on_eat"): """@Override
public ItemStack finishUsing(ItemStack stack, World world, LivingEntity user) {
    if (world instanceof ServerWorld server) {
        <BODY>
    }
    return super.finishUsing(stack, world, user);
}""",
    ("block", "on_step"): """@Override
public void onSteppedOn(World world, BlockPos pos, BlockState state, Entity entity) {
    // Once a second while an entity stands on the block.
    if (world instanceof ServerWorld server && entity instanceof LivingEntity living && server.getTime() % 20 == 0) {
        <BODY>
    }
    super.onSteppedOn(world, pos, state, entity);
}""",
    ("block", "on_use"): """@Override
protected ActionResult onUse(BlockState state, World world, BlockPos pos, PlayerEntity player, BlockHitResult hit) {
    if (world instanceof ServerWorld server) {
        <BODY>
    }
    return ActionResult.SUCCESS;
}""",
}

_YARN_ACTIONS: Mapping[str, str] = {
    "apply_effect": "<E>.addStatusEffect(new StatusEffectInstance(<N>));",
    "heal": "<E>.heal(<N>);",
    "damage": "<E>.damage(server, server.getDamageSources().magic(), <N>);",
    "ignite": "<E>.setOnFireFor(<N>);",
    "lightning": (
        "LightningEntity bolt = EntityType.LIGHTNING_BOLT.create(server, SpawnReason.TRIGGERED); "
        "if (bolt != null) { bolt.refreshPositionAfterTeleport(<E>.getEntityPos()); server.spawnEntity(bolt); }"
    ),
    "launch": "<E>.addVelocity(0.0, <N>, 0.0); <E>.knockedBack = true;",
    "teleport_forward": (
        "Vec3d look = <E>.getRotationVector(); Vec3d flat = new Vec3d(look.x, 0.0, look.z).normalize(); "
        "for (int distance = <N>; distance >= 1; distance--) { "
        "Vec3d spot = <E>.getEntityPos().add(flat.multiply(distance)); BlockPos feet = BlockPos.ofFloored(spot); "
        "if (server.isAir(feet) && server.isAir(feet.up())) { <E>.requestTeleport(spot.x, feet.getY(), spot.z); break; } }"
    ),
}

_MOJANG_HOOKS: Mapping[tuple[str, str], str] = {
    ("item", "on_use"): """@Override
public InteractionResult use(Level world, Player user, InteractionHand hand) {
    ItemStack stack = user.getItemInHand(hand);
    if (world instanceof ServerLevel server) {
        <BODY>
        user.getCooldowns().addCooldown(stack, <COOLDOWN_TICKS>);
        if (stack.isDamageableItem()) stack.hurtAndBreak(1, user, hand);
    }
    return InteractionResult.SUCCESS;
}""",
    ("item", "on_hit"): """@Override
public void hurtEnemy(ItemStack stack, LivingEntity target, LivingEntity attacker) {
    if (target.level() instanceof ServerLevel server) {
        <BODY>
    }
    super.hurtEnemy(stack, target, attacker);
}""",
    ("item", "on_eat"): """@Override
public ItemStack finishUsingItem(ItemStack stack, Level world, LivingEntity user) {
    if (world instanceof ServerLevel server) {
        <BODY>
    }
    return super.finishUsingItem(stack, world, user);
}""",
    ("block", "on_step"): """@Override
public void stepOn(Level world, BlockPos pos, BlockState state, Entity entity) {
    // Once a second while an entity stands on the block.
    if (world instanceof ServerLevel server && entity instanceof LivingEntity living && server.getGameTime() % 20 == 0) {
        <BODY>
    }
    super.stepOn(world, pos, state, entity);
}""",
    ("block", "on_use"): """@Override
protected InteractionResult useWithoutItem(BlockState state, Level world, BlockPos pos, Player player, BlockHitResult hit) {
    if (world instanceof ServerLevel server) {
        <BODY>
    }
    return InteractionResult.SUCCESS;
}""",
}

_MOJANG_ACTIONS: Mapping[str, str] = {
    "apply_effect": "<E>.addEffect(new MobEffectInstance(<N>));",
    "heal": "<E>.heal(<N>);",
    "damage": "<E>.hurtServer(server, server.damageSources().magic(), <N>);",
    "ignite": "<E>.igniteForSeconds(<N>);",
    "lightning": (
        "LightningBolt bolt = EntityTypes.LIGHTNING_BOLT.create(server, EntitySpawnReason.TRIGGERED); "
        "if (bolt != null) { bolt.snapTo(<E>.position()); server.addFreshEntity(bolt); }"
    ),
    "launch": "<E>.push(0.0, <N>, 0.0); <E>.hurtMarked = true;",
    "teleport_forward": (
        "Vec3 look = <E>.getLookAngle(); Vec3 flat = new Vec3(look.x, 0.0, look.z).normalize(); "
        "for (int distance = <N>; distance >= 1; distance--) { "
        "Vec3 spot = <E>.position().add(flat.scale(distance)); BlockPos feet = BlockPos.containing(spot); "
        "if (server.isEmptyBlock(feet) && server.isEmptyBlock(feet.above())) { <E>.teleportTo(spot.x, feet.getY(), spot.z); break; } }"
    ),
}

BEHAVIOR_API_PROFILES: Mapping[str, BehaviorApiProfile] = {
    "yarn_1_21_11": BehaviorApiProfile(
        api_profile="yarn_1_21_11",
        platform_id="fabric-minecraft-1.21.11",
        hooks={
            ("item", "on_use"): "use",
            ("item", "on_hit"): "postHit",
            ("item", "on_eat"): "finishUsing",
            ("block", "on_step"): "onSteppedOn",
            ("block", "on_use"): "onUse",
        },
        effect_class="StatusEffects",
        effect_instance="StatusEffectInstance",
        add_effect="addStatusEffect",
        action_calls={
            "apply_effect": "addStatusEffect",
            "heal": "heal",
            "damage": "damage",
            "ignite": "setOnFireFor",
            "lightning": "LIGHTNING_BOLT",
            "launch": "addVelocity",
            "teleport_forward": "requestTeleport",
        },
        cooldown_call="getItemCooldownManager",
        velocity_flag="knockedBack",
        food_class="FoodComponents",
        consumable_class="ConsumableComponents",
        consumables={"golden_apple": "GOLDEN_APPLE", "enchanted_golden_apple": "ENCHANTED_GOLDEN_APPLE", "dried_kelp": "DRIED_KELP"},
        foreign_names=(
            "MobEffects", "MobEffectInstance", "hurtEnemy", "stepOn", "finishUsingItem", "useWithoutItem",
            "getCooldowns", "igniteForSeconds", "hurtServer", "Foods", "Consumables",
        ),
        hook_templates=_YARN_HOOKS,
        action_templates=_YARN_ACTIONS,
        chance_template="if (server.getRandom().nextFloat() < <CHANCE>) { <BODY> }",
        imports=(
            "net.minecraft.block.AbstractBlock", "net.minecraft.block.Block", "net.minecraft.block.BlockState",
            "net.minecraft.component.type.ConsumableComponents", "net.minecraft.component.type.FoodComponents",
            "net.minecraft.entity.Entity", "net.minecraft.entity.EntityType", "net.minecraft.entity.LightningEntity",
            "net.minecraft.entity.LivingEntity", "net.minecraft.entity.SpawnReason",
            "net.minecraft.entity.effect.StatusEffectInstance", "net.minecraft.entity.effect.StatusEffects",
            "net.minecraft.entity.player.PlayerEntity", "net.minecraft.item.Item", "net.minecraft.item.ItemStack",
            "net.minecraft.server.world.ServerWorld", "net.minecraft.util.ActionResult", "net.minecraft.util.Hand",
            "net.minecraft.util.hit.BlockHitResult", "net.minecraft.util.math.BlockPos", "net.minecraft.util.math.Vec3d",
            "net.minecraft.world.World",
        ),
    ),
    "mojang_26_2": BehaviorApiProfile(
        api_profile="mojang_26_2",
        platform_id="fabric-minecraft-26.2",
        hooks={
            ("item", "on_use"): "use",
            ("item", "on_hit"): "hurtEnemy",
            ("item", "on_eat"): "finishUsingItem",
            ("block", "on_step"): "stepOn",
            ("block", "on_use"): "useWithoutItem",
        },
        effect_class="MobEffects",
        effect_instance="MobEffectInstance",
        add_effect="addEffect",
        action_calls={
            "apply_effect": "addEffect",
            "heal": "heal",
            "damage": "hurtServer",
            "ignite": "igniteForSeconds",
            "lightning": "LIGHTNING_BOLT",
            "launch": "push",
            "teleport_forward": "teleportTo",
        },
        cooldown_call="getCooldowns",
        velocity_flag="hurtMarked",
        food_class="Foods",
        consumable_class="Consumables",
        consumables={"golden_apple": "GOLDEN_APPLE", "enchanted_golden_apple": "ENCHANTED_GOLDEN_APPLE", "dried_kelp": "DRIED_KELP"},
        foreign_names=(
            "StatusEffects", "StatusEffectInstance", "postHit", "onSteppedOn", "finishUsing",
            "getItemCooldownManager", "setOnFireFor", "addStatusEffect", "FoodComponents", "ConsumableComponents",
        ),
        hook_templates=_MOJANG_HOOKS,
        action_templates=_MOJANG_ACTIONS,
        chance_template="if (server.getRandom().nextFloat() < <CHANCE>) { <BODY> }",
        imports=(
            "net.minecraft.core.BlockPos", "net.minecraft.server.level.ServerLevel", "net.minecraft.world.InteractionHand",
            "net.minecraft.world.InteractionResult", "net.minecraft.world.effect.MobEffectInstance",
            "net.minecraft.world.effect.MobEffects", "net.minecraft.world.entity.Entity",
            "net.minecraft.world.entity.EntitySpawnReason", "net.minecraft.world.entity.EntityTypes",
            "net.minecraft.world.entity.LightningBolt", "net.minecraft.world.entity.LivingEntity",
            "net.minecraft.world.entity.player.Player", "net.minecraft.world.food.Foods", "net.minecraft.world.item.Item",
            "net.minecraft.world.item.ItemStack", "net.minecraft.world.item.component.Consumables",
            "net.minecraft.world.level.Level", "net.minecraft.world.level.block.Block",
            "net.minecraft.world.level.block.state.BlockBehaviour", "net.minecraft.world.level.block.state.BlockState",
            "net.minecraft.world.phys.BlockHitResult", "net.minecraft.world.phys.Vec3",
        ),
    ),
}


def behavior_api_profile_for_platform(platform_id: str) -> BehaviorApiProfile:
    for profile in BEHAVIOR_API_PROFILES.values():
        if profile.platform_id == platform_id:
            return profile
    raise CapabilityModelError(f"no behavior API profile for platform: {platform_id}")


__all__ = [
    "ACTIONS",
    "BEHAVIOR_API_PROFILES",
    "BOUNDS",
    "BehaviorApiProfile",
    "BehaviorPlan",
    "behavior_api_profile_for_platform",
    "DEFAULTS",
    "DEFAULT_FOOD",
    "DEFAULT_HIT_CHANCE",
    "DEFAULT_USE_COOLDOWN_SECONDS",
    "FoodEffect",
    "HIT_ONLY_ACTIONS",
    "MAX_BEHAVIORS",
    "TARGETS",
    "TRIGGERS_BY_OWNER",
    "VANILLA_EFFECTS",
    "VANILLA_FOODS",
    "VanillaFood",
    "choose_food_model",
    "plan_behaviors",
    "plan_food",
]
