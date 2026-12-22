package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import net.fabricmc.fabric.api.entity.FakePlayer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.world.InteractionHand;
import net.minecraft.world.effect.MobEffect;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LightningBolt;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.monster.zombie.Zombie;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.Vec3;

/** Vertical G: each behavior of an item or block does what it declares when a player triggers it. */
final class BehaviorSemanticsProbe26_2 {
    // A stone floor high above the terrain: x grows along the teleport corridor.
    private static final int FLOOR_Y = 200;
    private static final BlockPos PAD = new BlockPos(0, FLOOR_Y, 0);
    private static final double STAND_X = 0.5;
    private static final double STAND_Z = 0.5;
    private static final double TARGET_X = 6.5;
    private static final int MAX_ATTEMPTS = 400;

    private record Behavior(String trigger, String action, String target, String effect, int level, int ticks, double value, double chance) {
        String label() {
            return trigger + " " + action + " " + target + ("-".equals(effect) ? "" : " " + effect);
        }
    }

    private final JsonArray checks = new JsonArray();
    private final ServerLevel world;
    private final FakePlayer player;
    private boolean pass = true;

    private BehaviorSemanticsProbe26_2(ServerLevel world) {
        this.world = world;
        this.player = FakePlayer.get(world);
    }

    static HarnessResult26_2 observe(HarnessConfig26_2 config, HarnessIdentity26_2 identity, MinecraftServer server) {
        ServerLevel world = server.overworld();
        String owner = property("pd.agent.observationBehaviorOwner");
        String ownerId = property("pd.agent.observationBehaviorOwnerId");
        List<Behavior> behaviors = parse(property("pd.agent.observationBehaviors"));
        int cooldownTicks = Integer.parseInt(property("pd.agent.observationBehaviorCooldown"));
        String food = property("pd.agent.observationBehaviorFood");
        JsonObject expected = new JsonObject();
        expected.addProperty("owner_id", ownerId);
        expected.addProperty("semantics_match", true);

        BehaviorSemanticsProbe26_2 probe = new BehaviorSemanticsProbe26_2(world);
        probe.buildArena();
        if ("item".equals(owner)) {
            Optional<Item> item = BuiltInRegistries.ITEM.getOptional(Identifier.tryParse(ownerId));
            probe.record("item_registered " + ownerId, true, item.isPresent());
            if (item.isPresent()) {
                if (!"-".equals(food)) probe.checkFood(item.get(), food);
                for (Behavior behavior : behaviors) probe.checkItemBehavior(item.get(), behavior);
                if (cooldownTicks > 0) probe.checkCooldown(item.get());
            }
        } else {
            Optional<Block> block = BuiltInRegistries.BLOCK.getOptional(Identifier.tryParse(ownerId));
            probe.record("block_registered " + ownerId, true, block.isPresent());
            if (block.isPresent()) {
                for (Behavior behavior : behaviors) probe.checkBlockBehavior(block.get(), behavior);
            }
        }

        JsonObject actual = new JsonObject();
        actual.addProperty("owner_id", ownerId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult26_2.entity(
            config, identity, probe.pass,
            probe.pass ? "every behavior works in game" : "a behavior does not work in game",
            actual.toString()
        );
    }

    // --- Arena and player ---------------------------------------------------

    private void buildArena() {
        for (int x = -3; x <= 40; x++) {
            for (int z = -3; z <= 3; z++) {
                world.setBlockAndUpdate(new BlockPos(x, FLOOR_Y, z), Blocks.STONE.defaultBlockState());
                for (int y = 1; y <= 4; y++) world.setBlockAndUpdate(new BlockPos(x, FLOOR_Y + y, z), Blocks.AIR.defaultBlockState());
            }
        }
    }

    private void resetPlayer(ItemStack held) {
        player.snapTo(STAND_X, FLOOR_Y + 1, STAND_Z, -90.0F, 0.0F);
        player.setDeltaMovement(Vec3.ZERO);
        player.removeAllEffects();
        player.setHealth(player.getMaxHealth());
        player.clearFire();
        player.getFoodData().setFoodLevel(20);
        player.getFoodData().setSaturation(5.0F);
        player.tickCount = 0;
        player.setItemInHand(InteractionHand.MAIN_HAND, held);
    }

    private Zombie spawnTarget() {
        Zombie zombie = EntityTypes.ZOMBIE.create(world, EntitySpawnReason.COMMAND);
        if (zombie == null) throw new IllegalStateException("zombie could not be created");
        zombie.snapTo(TARGET_X, FLOOR_Y + 1, STAND_Z, 90.0F, 0.0F);
        world.addFreshEntity(zombie);
        return zombie;
    }

    private void clearBolts() {
        for (LightningBolt bolt : bolts()) bolt.discard();
    }

    private List<LightningBolt> bolts() {
        return world.getEntities(EntityTypes.LIGHTNING_BOLT, new AABB(-5, FLOOR_Y - 5, -8, 45, FLOOR_Y + 10, 8), bolt -> true);
    }

    // --- Items --------------------------------------------------------------

    private void checkItemBehavior(Item item, Behavior behavior) {
        attempt(behavior, () -> {
            ItemStack stack = new ItemStack(item);
            resetPlayer(stack);
            Zombie zombie = "on_hit".equals(behavior.trigger()) || "target".equals(behavior.target()) ? spawnTarget() : null;
            LivingEntity subject = "target".equals(behavior.target()) && zombie != null ? zombie : player;
            double before = prepare(subject, behavior);
            switch (behavior.trigger()) {
                case "on_use" -> item.use(world, player, InteractionHand.MAIN_HAND);
                case "on_hit" -> item.hurtEnemy(stack, zombie, player);
                case "on_eat" -> item.finishUsingItem(stack, world, player);
                default -> throw new IllegalArgumentException("unknown item trigger " + behavior.trigger());
            }
            String observed = observed(subject, behavior, before);
            if (zombie != null) zombie.discard();
            clearBolts();
            return observed;
        });
    }

    private void checkCooldown(Item item) {
        ItemStack stack = new ItemStack(item);
        resetPlayer(stack);
        item.use(world, player, InteractionHand.MAIN_HAND);
        record("use_cooldown", true, player.getCooldowns().isOnCooldown(stack));
        clearBolts();
    }

    private void checkFood(Item item, String foodModel) {
        Optional<Item> vanilla = BuiltInRegistries.ITEM.getOptional(Identifier.tryParse(foodModel));
        record("food_model " + foodModel, true, vanilla.isPresent());
        if (vanilla.isEmpty()) return;
        ItemStack vanillaStack = new ItemStack(vanilla.get());
        ItemStack stack = new ItemStack(item);
        record("food_component", String.valueOf(vanillaStack.get(DataComponents.FOOD)), String.valueOf(stack.get(DataComponents.FOOD)));
        record("consumable_component", String.valueOf(vanillaStack.get(DataComponents.CONSUMABLE)), String.valueOf(stack.get(DataComponents.CONSUMABLE)));
        record("eaten_hunger_and_saturation", eat(vanilla.get()), eat(item));
    }

    private String eat(Item item) {
        ItemStack stack = new ItemStack(item);
        resetPlayer(stack);
        player.getFoodData().setFoodLevel(2);
        player.getFoodData().setSaturation(0.0F);
        item.finishUsingItem(stack, world, player);
        return player.getFoodData().getFoodLevel() + "/" + player.getFoodData().getSaturationLevel();
    }

    // --- Blocks -------------------------------------------------------------

    private void checkBlockBehavior(Block block, Behavior behavior) {
        BlockState state = block.defaultBlockState();
        world.setBlockAndUpdate(PAD, state);
        attempt(behavior, () -> {
            resetPlayer(ItemStack.EMPTY);
            double before = prepare(player, behavior);
            switch (behavior.trigger()) {
                case "on_step" -> block.stepOn(world, PAD, state, player);
                case "on_use" -> state.useWithoutItem(world, player, new BlockHitResult(Vec3.atCenterOf(PAD), Direction.UP, PAD, false));
                default -> throw new IllegalArgumentException("unknown block trigger " + behavior.trigger());
            }
            return observed(player, behavior, before);
        });
        world.setBlockAndUpdate(PAD, Blocks.STONE.defaultBlockState());
    }

    // --- Measuring ----------------------------------------------------------

    private interface Trial {
        String run();
    }

    /** Runs the trigger until the action shows; a chance below 1 gets enough attempts to miss once in a million. */
    private void attempt(Behavior behavior, Trial trial) {
        int attempts = behavior.chance() >= 1.0 ? 1
            : (int) Math.min(MAX_ATTEMPTS, Math.ceil(Math.log(1.0e-6) / Math.log(1.0 - behavior.chance())));
        String last = "";
        for (int index = 0; index < attempts; index++) {
            last = trial.run();
            if (last.startsWith("ok")) {
                record("behavior " + behavior.label(), "ok", "ok");
                return;
            }
        }
        record("behavior " + behavior.label(), "ok", last);
    }

    /** Puts the subject in a state where the action is measurable; returns the value to compare. */
    private double prepare(LivingEntity subject, Behavior behavior) {
        if ("heal".equals(behavior.action())) {
            subject.setHealth(4.0F);
            return 4.0;
        }
        if ("on_eat".equals(behavior.trigger())) {
            player.getFoodData().setFoodLevel(2);
        }
        return "teleport_forward".equals(behavior.action()) ? subject.getX() : subject.getHealth();
    }

    private String observed(LivingEntity subject, Behavior behavior, double before) {
        switch (behavior.action()) {
            case "apply_effect" -> {
                Optional<Holder.Reference<MobEffect>> effect = BuiltInRegistries.MOB_EFFECT.get(Identifier.tryParse(behavior.effect()));
                if (effect.isEmpty()) return "unknown effect " + behavior.effect();
                MobEffectInstance instance = subject.getEffect(effect.get());
                if (instance == null) return "effect missing";
                boolean matches = instance.getAmplifier() == behavior.level() - 1 && Math.abs(instance.getDuration() - behavior.ticks()) <= 20;
                return matches ? "ok" : "level " + (instance.getAmplifier() + 1) + " ticks " + instance.getDuration();
            }
            case "heal" -> {
                double expected = Math.min(subject.getMaxHealth(), before + behavior.value());
                return subject.getHealth() >= expected - 0.01 ? "ok" : "health " + subject.getHealth();
            }
            case "damage" -> {
                double lost = before - subject.getHealth();
                return lost >= behavior.value() - 0.01 || subject.isDeadOrDying() ? "ok" : "lost " + lost;
            }
            case "ignite" -> {
                return subject.isOnFire() || subject.getRemainingFireTicks() > 0 ? "ok" : "not burning";
            }
            case "lightning" -> {
                return bolts().isEmpty() ? "no lightning bolt" : "ok";
            }
            case "launch" -> {
                double up = subject.getDeltaMovement().y;
                return up >= behavior.value() * 0.9 ? "ok" : "upward velocity " + up;
            }
            case "teleport_forward" -> {
                double moved = subject.getX() - before;
                return moved >= behavior.value() - 1.0 ? "ok" : "moved " + moved;
            }
            default -> {
                return "unknown action " + behavior.action();
            }
        }
    }

    // --- Results ------------------------------------------------------------

    private static List<Behavior> parse(String value) {
        List<Behavior> behaviors = new ArrayList<>();
        if ("-".equals(value)) return behaviors;
        for (String item : value.split(",")) {
            String[] parts = item.split("/");
            if (parts.length != 8) throw new IllegalArgumentException("invalid behavior: " + item);
            behaviors.add(new Behavior(parts[0], parts[1], parts[2], parts[3], Integer.parseInt(parts[4]),
                Integer.parseInt(parts[5]), Double.parseDouble(parts[6]), Double.parseDouble(parts[7])));
        }
        return behaviors;
    }

    private void record(String name, Object expected, Object actual) {
        boolean matches = Objects.equals(expected, actual);
        JsonObject check = new JsonObject();
        check.addProperty("name", name);
        check.addProperty("expected", String.valueOf(expected));
        check.addProperty("actual", String.valueOf(actual));
        check.addProperty("pass", matches);
        checks.add(check);
        pass &= matches;
    }

    private static String property(String key) {
        String value = System.getProperty(key);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + key);
        return value.trim();
    }
}
