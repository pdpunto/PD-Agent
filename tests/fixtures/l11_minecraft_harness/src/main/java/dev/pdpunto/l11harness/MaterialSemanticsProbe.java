package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.TreeSet;
import net.minecraft.block.Block;
import net.minecraft.block.BlockState;
import net.minecraft.enchantment.Enchantment;
import net.minecraft.enchantment.Enchantments;
import net.minecraft.item.ItemStack;
import net.minecraft.item.Items;
import net.minecraft.registry.Registries;
import net.minecraft.registry.Registry;
import net.minecraft.registry.RegistryKeys;
import net.minecraft.registry.entry.RegistryEntry;
import net.minecraft.registry.entry.RegistryEntryList;
import net.minecraft.registry.tag.TagKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.world.ServerWorld;
import net.minecraft.util.Identifier;
import net.minecraft.util.math.BlockPos;
import net.minecraft.world.biome.Biome;
import net.minecraft.world.gen.GenerationStep;
import net.minecraft.world.gen.feature.PlacedFeature;

/** Vertical E: a material's blocks behave like their vanilla model, its ores drop right and generate. */
final class MaterialSemanticsProbe {
    // Tags that make a block mineable and set the pickaxe it needs.
    private static final String[] GAMEPLAY_TAGS = {
        "mineable/pickaxe", "needs_stone_tool", "needs_iron_tool", "needs_diamond_tool", "beacon_base_blocks",
    };

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private MaterialSemanticsProbe() {}

    static HarnessResult observe(HarnessConfig config, HarnessIdentity identity, MinecraftServer server, ServerWorld world) {
        String materialId = property("pd.agent.observationMaterialId");
        Map<String, String> blocks = parsePairs(property("pd.agent.observationMaterialBlocks"));
        Map<String, String> oreDrops = parsePairs(property("pd.agent.observationMaterialOreDrops"));
        String[] features = property("pd.agent.observationMaterialFeatures").split(",");
        String biome = property("pd.agent.observationMaterialBiome");
        JsonObject expected = new JsonObject();
        expected.addProperty("material_id", materialId);
        expected.addProperty("semantics_match", true);

        MaterialSemanticsProbe probe = new MaterialSemanticsProbe();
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
        return HarnessResult.materialSemantics(
            config, identity, expected, actual, probe.pass ? "PASS" : "FAIL",
            probe.pass ? "material matches its vanilla model" : "material does not match its vanilla model"
        );
    }

    private void compareBlock(String blockId, String vanillaId) {
        Optional<Block> block = Registries.BLOCK.getOptionalValue(Identifier.tryParse(blockId));
        Optional<Block> vanilla = Registries.BLOCK.getOptionalValue(Identifier.tryParse(vanillaId));
        record("block_registered " + blockId, true, block.isPresent());
        if (block.isEmpty() || vanilla.isEmpty()) return;
        record("block_tags " + blockId, tags(vanilla.get().getDefaultState()), tags(block.get().getDefaultState()));
    }

    private void checkOreDrops(ServerWorld world, String oreId, String dropId) {
        Optional<Block> ore = Registries.BLOCK.getOptionalValue(Identifier.tryParse(oreId));
        if (ore.isEmpty()) return;
        BlockState state = ore.get().getDefaultState();
        ItemStack pickaxe = new ItemStack(Items.DIAMOND_PICKAXE);
        record("drops_without_silk_touch " + oreId, dropId, dropIds(state, world, pickaxe));
        Registry<Enchantment> enchantments = world.getRegistryManager().getOrThrow(RegistryKeys.ENCHANTMENT);
        Optional<RegistryEntry.Reference<Enchantment>> silkTouch = enchantments.getEntry(Enchantments.SILK_TOUCH.getValue());
        if (silkTouch.isEmpty()) {
            record("silk_touch_available", true, false);
            return;
        }
        ItemStack silkPickaxe = new ItemStack(Items.DIAMOND_PICKAXE);
        silkPickaxe.addEnchantment(silkTouch.get(), 1);
        record("drops_with_silk_touch " + oreId, oreId, dropIds(state, world, silkPickaxe));
    }

    private void checkFeatures(MinecraftServer server, String[] features, String biomeId) {
        Registry<PlacedFeature> placed = server.getRegistryManager().getOrThrow(RegistryKeys.PLACED_FEATURE);
        Optional<Biome> biome = server.getRegistryManager().getOrThrow(RegistryKeys.BIOME).getOptionalValue(Identifier.tryParse(biomeId));
        record("sample_biome " + biomeId, true, biome.isPresent());
        int step = GenerationStep.Feature.UNDERGROUND_ORES.ordinal();
        for (String feature : features) {
            Identifier id = Identifier.tryParse(feature);
            record("placed_feature_registered " + feature, true, id != null && placed.containsId(id));
            boolean inBiome = false;
            if (biome.isPresent() && id != null) {
                List<RegistryEntryList<PlacedFeature>> steps = biome.get().getGenerationSettings().getFeatures();
                inBiome = steps.size() > step && steps.get(step).stream().anyMatch(entry -> entry.matchesId(id));
            }
            record("placed_feature_in_biome " + feature, true, inBiome);
        }
    }

    private static String tags(BlockState state) {
        List<String> found = new ArrayList<>();
        for (String tag : GAMEPLAY_TAGS) {
            if (state.isIn(TagKey.of(RegistryKeys.BLOCK, Identifier.ofVanilla(tag)))) found.add(tag);
        }
        return String.join(",", found);
    }

    private static String dropIds(BlockState state, ServerWorld world, ItemStack tool) {
        TreeSet<String> ids = new TreeSet<>();
        for (ItemStack stack : Block.getDroppedStacks(state, world, BlockPos.ORIGIN, null, null, tool)) {
            if (!stack.isEmpty()) ids.add(Registries.ITEM.getId(stack.getItem()).toString());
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
