package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.TreeSet;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderSet;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.tags.TagKey;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.enchantment.Enchantment;
import net.minecraft.world.item.enchantment.Enchantments;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.GenerationStep;
import net.minecraft.world.level.levelgen.placement.PlacedFeature;

/** Vertical E: a material's blocks behave like their vanilla model, its ores drop right and generate. */
final class MaterialSemanticsProbe26_2 {
    // Tags that make a block mineable and set the pickaxe it needs.
    private static final String[] GAMEPLAY_TAGS = {
        "mineable/pickaxe", "needs_stone_tool", "needs_iron_tool", "needs_diamond_tool", "beacon_base_blocks",
    };

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private MaterialSemanticsProbe26_2() {}

    static HarnessResult26_2 observe(HarnessConfig26_2 config, HarnessIdentity26_2 identity, MinecraftServer server) {
        ServerLevel world = server.overworld();
        String materialId = property("pd.agent.observationMaterialId");
        Map<String, String> blocks = parsePairs(property("pd.agent.observationMaterialBlocks"));
        Map<String, String> oreDrops = parsePairs(property("pd.agent.observationMaterialOreDrops"));
        String[] features = property("pd.agent.observationMaterialFeatures").split(",");
        String biome = property("pd.agent.observationMaterialBiome");
        JsonObject expected = new JsonObject();
        expected.addProperty("material_id", materialId);
        expected.addProperty("semantics_match", true);

        MaterialSemanticsProbe26_2 probe = new MaterialSemanticsProbe26_2();
        for (Map.Entry<String, String> block : blocks.entrySet()) {
            probe.compareBlock(block.getKey(), block.getValue());
        }
        for (Map.Entry<String, String> ore : oreDrops.entrySet()) {
            probe.checkOreDrops(world, ore.getKey(), ore.getValue());
        }
        probe.checkFeatures(server, features, biome);

        JsonObject actual = new JsonObject();
        actual.addProperty("material_id", materialId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult26_2.entity(
            config, identity, probe.pass,
            probe.pass ? "material matches its vanilla model" : "material does not match its vanilla model",
            actual.toString()
        );
    }

    private void compareBlock(String blockId, String vanillaId) {
        Optional<Block> block = BuiltInRegistries.BLOCK.getOptional(Identifier.tryParse(blockId));
        Optional<Block> vanilla = BuiltInRegistries.BLOCK.getOptional(Identifier.tryParse(vanillaId));
        record("block_registered " + blockId, true, block.isPresent());
        if (block.isEmpty() || vanilla.isEmpty()) return;
        record("block_tags " + blockId, tags(vanilla.get().defaultBlockState()), tags(block.get().defaultBlockState()));
    }

    private void checkOreDrops(ServerLevel world, String oreId, String dropId) {
        Optional<Block> ore = BuiltInRegistries.BLOCK.getOptional(Identifier.tryParse(oreId));
        if (ore.isEmpty()) return;
        BlockState state = ore.get().defaultBlockState();
        ItemStack pickaxe = new ItemStack(Items.DIAMOND_PICKAXE);
        record("drops_without_silk_touch " + oreId, dropId, dropIds(state, world, pickaxe));
        Registry<Enchantment> enchantments = world.registryAccess().lookupOrThrow(Registries.ENCHANTMENT);
        Optional<Holder.Reference<Enchantment>> silkTouch = enchantments.get(Enchantments.SILK_TOUCH.identifier());
        if (silkTouch.isEmpty()) {
            record("silk_touch_available", true, false);
            return;
        }
        ItemStack silkPickaxe = new ItemStack(Items.DIAMOND_PICKAXE);
        silkPickaxe.enchant(silkTouch.get(), 1);
        record("drops_with_silk_touch " + oreId, oreId, dropIds(state, world, silkPickaxe));
    }

    private void checkFeatures(MinecraftServer server, String[] features, String biomeId) {
        Registry<PlacedFeature> placed = server.registryAccess().lookupOrThrow(Registries.PLACED_FEATURE);
        Optional<Biome> biome = server.registryAccess().lookupOrThrow(Registries.BIOME).getOptional(Identifier.tryParse(biomeId));
        record("sample_biome " + biomeId, true, biome.isPresent());
        int step = GenerationStep.Decoration.UNDERGROUND_ORES.ordinal();
        for (String feature : features) {
            Identifier id = Identifier.tryParse(feature);
            record("placed_feature_registered " + feature, true, id != null && placed.containsKey(id));
            boolean inBiome = false;
            if (biome.isPresent() && id != null) {
                List<HolderSet<PlacedFeature>> steps = biome.get().getGenerationSettings().features();
                inBiome = steps.size() > step && steps.get(step).stream().anyMatch(entry -> entry.is(id));
            }
            record("placed_feature_in_biome " + feature, true, inBiome);
        }
    }

    private static String tags(BlockState state) {
        List<String> found = new ArrayList<>();
        for (String tag : GAMEPLAY_TAGS) {
            if (state.typeHolder().is(TagKey.create(Registries.BLOCK, Identifier.withDefaultNamespace(tag)))) found.add(tag);
        }
        return String.join(",", found);
    }

    private static String dropIds(BlockState state, ServerLevel world, ItemStack tool) {
        TreeSet<String> ids = new TreeSet<>();
        for (ItemStack stack : Block.getDrops(state, world, BlockPos.ZERO, null, null, tool)) {
            if (!stack.isEmpty()) ids.add(BuiltInRegistries.ITEM.getKey(stack.getItem()).toString());
        }
        return String.join(",", ids);
    }

    private static Map<String, String> parsePairs(String value) {
        Map<String, String> pairs = new LinkedHashMap<>();
        for (String pair : value.split(",")) {
            String[] parts = pair.split("=", 2);
            if (parts.length != 2) throw new IllegalArgumentException("invalid material pair: " + pair);
            pairs.put(parts[0], parts[1]);
        }
        return pairs;
    }

    private void record(String name, Object expected, Object actual) {
        boolean matches = expected == null ? actual == null : expected.equals(actual);
        JsonObject check = new JsonObject();
        check.addProperty("name", name);
        add(check, "expected", expected);
        add(check, "actual", actual);
        check.addProperty("pass", matches);
        checks.add(check);
        pass &= matches;
    }

    private static void add(JsonObject json, String key, Object value) {
        if (value == null) json.add(key, null);
        else if (value instanceof Boolean bool) json.addProperty(key, bool);
        else json.addProperty(key, value.toString());
    }

    private static String property(String key) {
        String value = System.getProperty(key);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + key);
        return value.trim();
    }
}
