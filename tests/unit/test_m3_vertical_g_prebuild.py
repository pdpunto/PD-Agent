"""Vertical G lot G3: PRE_BUILD checks for behaviors and food."""

from __future__ import annotations

from pathlib import Path

import pytest

from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES
from pd_agent.validation import PreBuildWorkspaceValidator
from tests.unit.test_m3_vertical_c_resolver import resolve_contract


SWORD = "src/main/java/examplemod/ThunderSwordItem.java"
PIE = "src/main/java/examplemod/GlowPieItem.java"
PAD = "src/main/java/examplemod/HealingPadBlock.java"
STAFF = "src/main/java/examplemod/BlinkStaffItem.java"
MAIN = "src/main/java/examplemod/ExampleMod.java"


def _payload() -> dict:
    return {
        "items": [
            {
                "declaration_key": "thunder-sword", "item_id": "thunder_sword",
                "equipment": {"family": "weapon", "subtype": "sword", "material": "diamond", "attack_damage": 3.0, "attack_speed": -2.4},
                "behaviors": [{"trigger": "on_hit", "action": "lightning"}],
            },
            {
                "declaration_key": "glow-pie", "item_id": "glow_pie",
                "food": {"model": "minecraft:golden_apple"},
                "behaviors": [{"trigger": "on_eat", "action": "apply_effect", "effect": "night_vision", "seconds": 120}],
            },
            {
                "declaration_key": "blink-staff", "item_id": "blink_staff",
                "behaviors": [{"trigger": "on_use", "action": "teleport_forward"}],
            },
        ],
        "blocks": [{
            "declaration_key": "healing-pad", "block_id": "healing_pad", "vanilla_block": "smooth_stone",
            "behaviors": [{"trigger": "on_step", "action": "apply_effect", "effect": "regeneration", "seconds": 5}],
        }],
    }


YARN = {
    SWORD: """
public class ThunderSwordItem extends Item {
    public ThunderSwordItem(Item.Settings settings) { super(settings); }
    @Override
    public void postHit(ItemStack stack, LivingEntity target, LivingEntity attacker) {
        if (target.getEntityWorld() instanceof ServerWorld world && world.getRandom().nextFloat() < 0.25f) {
            LightningEntity bolt = EntityType.LIGHTNING_BOLT.create(world, SpawnReason.TRIGGERED);
            bolt.refreshPositionAfterTeleport(target.getEntityPos());
            world.spawnEntity(bolt);
        }
    }
}
""",
    PIE: """
public class GlowPieItem extends Item {
    public static final Item GLOW_PIE = Registry.register(Registries.ITEM, KEY,
        new GlowPieItem(new Item.Settings().food(FoodComponents.GOLDEN_APPLE, ConsumableComponents.GOLDEN_APPLE).registryKey(KEY)));
    public GlowPieItem(Item.Settings settings) { super(settings); }
    @Override
    public ItemStack finishUsing(ItemStack stack, World world, LivingEntity user) {
        user.addStatusEffect(new StatusEffectInstance(StatusEffects.NIGHT_VISION, 2400, 0));
        return super.finishUsing(stack, world, user);
    }
}
""",
    STAFF: """
public class BlinkStaffItem extends Item {
    public BlinkStaffItem(Item.Settings settings) { super(settings); }
    @Override
    public ActionResult use(World world, PlayerEntity user, Hand hand) {
        Vec3d target = user.getEntityPos().add(user.getRotationVector().multiply(8));
        user.requestTeleport(target.x, target.y, target.z);
        user.getItemCooldownManager().set(user.getStackInHand(hand), 20);
        return ActionResult.SUCCESS;
    }
}
""",
    PAD: """
public class HealingPadBlock extends Block {
    public HealingPadBlock(AbstractBlock.Settings settings) { super(settings); }
    @Override
    public void onSteppedOn(World world, BlockPos pos, BlockState state, Entity entity) {
        if (entity instanceof LivingEntity living) living.addStatusEffect(new StatusEffectInstance(StatusEffects.REGENERATION, 100, 0));
        super.onSteppedOn(world, pos, state, entity);
    }
}
""",
    MAIN: """
public class ExampleMod {
    static Item sword = new ThunderSwordItem(new Item.Settings());
    static Item staff = new BlinkStaffItem(new Item.Settings());
    static Block pad = new HealingPadBlock(AbstractBlock.Settings.copyShallow(Blocks.SMOOTH_STONE));
}
""",
}

MOJANG = {
    SWORD: YARN[SWORD]
        .replace("public void postHit(", "public void hurtEnemy(").replace("ServerWorld world", "ServerLevel world")
        .replace("SpawnReason", "EntitySpawnReason").replace("world.spawnEntity", "world.addFreshEntity"),
    PIE: YARN[PIE]
        .replace("FoodComponents.GOLDEN_APPLE, ConsumableComponents.GOLDEN_APPLE", "Foods.GOLDEN_APPLE, Consumables.GOLDEN_APPLE")
        .replace("finishUsing(", "finishUsingItem(").replace("addStatusEffect", "addEffect")
        .replace("StatusEffectInstance", "MobEffectInstance").replace("StatusEffects", "MobEffects"),
    STAFF: YARN[STAFF]
        .replace("requestTeleport", "teleportTo").replace("getItemCooldownManager().set", "getCooldowns().addCooldown"),
    PAD: YARN[PAD]
        .replace("onSteppedOn", "stepOn").replace("addStatusEffect", "addEffect")
        .replace("StatusEffectInstance", "MobEffectInstance").replace("StatusEffects", "MobEffects"),
    MAIN: YARN[MAIN],
}


def _write_sources(root: Path, sources: dict[str, str]) -> None:
    for path, text in sources.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def _codes(root: Path, contract) -> list[str]:  # noqa: ANN001
    result = PreBuildWorkspaceValidator().validate(root, contract.to_dict())
    return sorted(item.code for item in result.violations if item.code.startswith("VERTICAL_G_"))


@pytest.mark.parametrize(("platform", "sources"), [("1.21.11", YARN), ("26.2", MOJANG)])
def test_complete_behaviors_and_food_pass(tmp_path: Path, platform: str, sources: dict[str, str]) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload(), platform=platform)
    root = tmp_path / "project"
    _write_sources(root, sources)

    assert _codes(root, contract) == []


@pytest.mark.parametrize(("change", "code"), [
    ((SWORD, "public void postHit(", "public void onHit("), "VERTICAL_G_HOOK_MISSING"),
    ((SWORD, "LIGHTNING_BOLT", "ZOMBIE"), "VERTICAL_G_ACTION_MISSING"),
    ((SWORD, "world.getRandom().nextFloat() < 0.25f", "true"), "VERTICAL_G_CHANCE_MISSING"),
    ((STAFF, "user.getItemCooldownManager().set(user.getStackInHand(hand), 20);", ""), "VERTICAL_G_COOLDOWN_MISSING"),
    ((PAD, "StatusEffects.REGENERATION", "StatusEffects.SPEED"), "VERTICAL_G_ACTION_MISSING"),
    ((PIE, "return super.finishUsing(stack, world, user);", "return stack;"), "VERTICAL_G_HOOK_MISSING"),
    ((PIE, "ConsumableComponents.GOLDEN_APPLE", "ConsumableComponents.FOOD"), "VERTICAL_G_FOOD_MISSING"),
    ((MAIN, "new BlinkStaffItem(", "new Item("), "VERTICAL_G_CLASS_NOT_USED"),
    ((PAD, "StatusEffects.REGENERATION", "MobEffects.REGENERATION"), "VERTICAL_G_WRONG_MAPPINGS"),
])
def test_each_defect_is_reported(tmp_path: Path, change: tuple[str, str, str], code: str) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload())
    path, old, new = change
    sources = dict(YARN)
    assert old in sources[path]
    sources[path] = sources[path].replace(old, new)
    root = tmp_path / "project"
    _write_sources(root, sources)

    assert code in _codes(root, contract)


def test_missing_behavior_class_is_reported(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload())
    sources = {path: text for path, text in YARN.items() if path != PAD}
    root = tmp_path / "project"
    _write_sources(root, sources)

    assert "VERTICAL_G_SOURCE_MISSING" in _codes(root, contract)


def test_commented_out_code_does_not_count(tmp_path: Path) -> None:
    contract = resolve_contract(tmp_path / "resolve", _payload())
    sources = dict(YARN)
    sources[SWORD] = sources[SWORD].replace("LightningEntity bolt", "// LIGHTNING_BOLT\n LightningEntity bolt").replace(
        "EntityType.LIGHTNING_BOLT", "EntityType.ZOMBIE"
    )
    root = tmp_path / "project"
    _write_sources(root, sources)

    assert "VERTICAL_G_ACTION_MISSING" in _codes(root, contract)


@pytest.mark.parametrize("model", ["minecraft:bread", "minecraft:golden_apple"])
def test_food_call_copies_the_vanilla_constants(model: str) -> None:
    yarn, mojang = BEHAVIOR_API_PROFILES["yarn_1_21_11"], BEHAVIOR_API_PROFILES["mojang_26_2"]
    if model == "minecraft:bread":
        assert yarn.food_call(model) == ".food(FoodComponents.BREAD)"
        assert mojang.food_call(model) == ".food(Foods.BREAD)"
    else:
        assert yarn.food_call(model) == ".food(FoodComponents.GOLDEN_APPLE, ConsumableComponents.GOLDEN_APPLE)"
        assert mojang.food_call(model) == ".food(Foods.GOLDEN_APPLE, Consumables.GOLDEN_APPLE)"


def test_plain_block_data_files_must_stay(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from pd_agent.product.fabric import FabricProductExecutionRunner

    contract = resolve_contract(tmp_path / "resolve", _payload())
    root = tmp_path / "project"
    _write_sources(root, YARN)

    def data_codes() -> list[str]:
        result = PreBuildWorkspaceValidator().validate(root, contract.to_dict())
        return [item.requirement for item in result.violations if item.code == "VERTICAL_E_DATA_MISSING"]

    assert len(data_codes()) == 2
    FabricProductExecutionRunner._prepare_plain_blocks(None, contract, SimpleNamespace(project_root=root))
    assert data_codes() == []
