package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import net.minecraft.core.Holder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.util.random.Weighted;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.EntitySpawnReason;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.entity.animal.cow.Cow;
import net.minecraft.world.entity.animal.pig.Pig;
import net.minecraft.world.entity.monster.spider.Spider;
import net.minecraft.world.entity.monster.zombie.Zombie;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.SpawnEggItem;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.MobSpawnSettings;
import net.minecraft.world.level.storage.loot.LootTable;

/** Vertical D on 26.2: compare a registered basic mob with its declared vanilla base and extras. */
final class EntitySemanticsProbe26_2 {
    private static final double TOLERANCE = 1.0E-4;

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private EntitySemanticsProbe26_2() {}

    static HarnessResult26_2 observe(HarnessConfig26_2 config, HarnessIdentity26_2 identity, MinecraftServer server) {
        String entityId = property("pd.agent.observationEntityId");
        String base = property("pd.agent.observationEntityBase");
        String spawnGroup = property("pd.agent.observationEntitySpawnGroup");
        Map<String, Double> attributes = parseAttributes(property("pd.agent.observationEntityAttributes"));
        boolean drops = Boolean.parseBoolean(property("pd.agent.observationEntityDrops"));
        String spawnEgg = property("pd.agent.observationEntitySpawnEgg");
        String spawn = property("pd.agent.observationEntitySpawn");

        Identifier identifier = Identifier.tryParse(entityId);
        Optional<EntityType<?>> type = identifier == null ? Optional.empty() : BuiltInRegistries.ENTITY_TYPE.getOptional(identifier);
        EntitySemanticsProbe26_2 probe = new EntitySemanticsProbe26_2();
        probe.record("registry_entry", true, type.isPresent());
        if (type.isPresent()) {
            probe.inspect(server, server.overworld(), identifier, type.get(), base, spawnGroup, attributes, drops, spawnEgg, spawn);
        }
        JsonObject actual = new JsonObject();
        actual.addProperty("entity_id", entityId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult26_2.entity(
            config, identity, probe.pass,
            probe.pass ? "entity matches its declared vanilla base and extras" : "entity does not match the declared semantics",
            actual.toString()
        );
    }

    private void inspect(MinecraftServer server, ServerLevel level, Identifier identifier, EntityType<?> type, String base,
            String spawnGroup, Map<String, Double> attributes, boolean drops, String spawnEgg, String spawn) {
        record("spawn_group", spawnGroup, type.getCategory().name());
        Entity entity = type.create(level, EntitySpawnReason.COMMAND);
        Entity vanilla = vanillaType(base).create(level, EntitySpawnReason.COMMAND);
        record("base_class", baseClass(base).getSimpleName(),
            baseClass(base).isInstance(entity) ? baseClass(base).getSimpleName() : entity == null ? null : entity.getClass().getName());
        if (entity instanceof LivingEntity living && vanilla instanceof LivingEntity reference) {
            for (Map.Entry<String, Holder<Attribute>> attribute : attributeTable().entrySet()) {
                String name = attribute.getKey();
                Holder<Attribute> holder = attribute.getValue();
                Double declared = attributes.get(name);
                Double vanillaValue = reference.getAttributes().hasAttribute(holder) ? reference.getAttributeBaseValue(holder) : null;
                Double actualValue = living.getAttributes().hasAttribute(holder) ? living.getAttributeBaseValue(holder) : null;
                record("attribute_" + name, declared != null ? declared : vanillaValue, actualValue);
            }
        }
        if (drops) {
            String expectedKey = identifier.getNamespace() + ":entities/" + identifier.getPath();
            Optional<ResourceKey<LootTable>> key = type.getDefaultLootTable();
            record("loot_table_key", expectedKey, key.map(value -> value.identifier().toString()).orElse(null));
            boolean loaded = key.isPresent() && server.reloadableRegistries().getLootTable(key.get()) != LootTable.EMPTY;
            record("loot_table_loaded", true, loaded);
        }
        if (!"none".equals(spawnEgg)) {
            Identifier eggId = Identifier.tryParse(spawnEgg);
            Optional<Item> egg = eggId == null ? Optional.empty() : BuiltInRegistries.ITEM.getOptional(eggId);
            record("spawn_egg_registered", true, egg.isPresent() && egg.get() instanceof SpawnEggItem);
            EntityType<?> linked = egg.isPresent() ? SpawnEggItem.getType(new ItemStack(egg.get())) : null;
            record("spawn_egg_type", identifier.toString(), linked == null ? null : BuiltInRegistries.ENTITY_TYPE.getKey(linked).toString());
        }
        if (!"none".equals(spawn)) {
            String[] parts = spawn.split(",");
            Identifier biomeId = Identifier.withDefaultNamespace(sampleBiome(parts[0]));
            Optional<Biome> biome = server.registryAccess().lookupOrThrow(Registries.BIOME).getOptional(biomeId);
            Integer weight = null;
            String group = null;
            if (biome.isPresent()) {
                for (Weighted<MobSpawnSettings.SpawnerData> entry : biome.get().getMobSettings().getMobs(type.getCategory()).unwrap()) {
                    if (entry.value().type() == type) {
                        weight = entry.weight();
                        group = entry.value().minCount() + "," + entry.value().maxCount();
                    }
                }
            }
            record("natural_spawn_weight", Integer.parseInt(parts[1]), weight);
            record("natural_spawn_group", parts[2] + "," + parts[3], group);
        }
    }

    private static Map<String, Holder<Attribute>> attributeTable() {
        Map<String, Holder<Attribute>> table = new LinkedHashMap<>();
        table.put("max_health", Attributes.MAX_HEALTH);
        table.put("movement_speed", Attributes.MOVEMENT_SPEED);
        table.put("attack_damage", Attributes.ATTACK_DAMAGE);
        table.put("armor", Attributes.ARMOR);
        return table;
    }

    private static Map<String, Double> parseAttributes(String value) {
        Map<String, Double> attributes = new LinkedHashMap<>();
        if ("none".equals(value)) return attributes;
        for (String pair : value.split(",")) {
            String[] parts = pair.split("=", 2);
            if (!attributeTable().containsKey(parts[0])) throw new IllegalArgumentException("unsupported entity attribute: " + parts[0]);
            attributes.put(parts[0], Double.parseDouble(parts[1]));
        }
        return attributes;
    }

    private static EntityType<?> vanillaType(String base) {
        return switch (base) {
            case "zombie" -> EntityTypes.ZOMBIE;
            case "spider" -> EntityTypes.SPIDER;
            case "pig" -> EntityTypes.PIG;
            case "cow" -> EntityTypes.COW;
            default -> throw new IllegalArgumentException("unsupported entity base: " + base);
        };
    }

    private static Class<?> baseClass(String base) {
        return switch (base) {
            case "zombie" -> Zombie.class;
            case "spider" -> Spider.class;
            case "pig" -> Pig.class;
            case "cow" -> Cow.class;
            default -> throw new IllegalArgumentException("unsupported entity base: " + base);
        };
    }

    private static String sampleBiome(String dimension) {
        return switch (dimension) {
            case "overworld" -> "plains";
            case "nether" -> "nether_wastes";
            case "end" -> "end_highlands";
            default -> throw new IllegalArgumentException("unsupported spawn dimension: " + dimension);
        };
    }

    private void record(String name, Object expected, Object actual) {
        boolean matches;
        if (expected instanceof Number e && actual instanceof Number a) {
            matches = Math.abs(e.doubleValue() - a.doubleValue()) <= TOLERANCE;
        } else {
            matches = expected == null ? actual == null : expected.equals(actual);
        }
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
        else if (value instanceof Number number) json.addProperty(key, number);
        else if (value instanceof Boolean bool) json.addProperty(key, bool);
        else json.addProperty(key, value.toString());
    }

    private static String property(String key) {
        String value = System.getProperty(key);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + key);
        return value.trim();
    }
}
