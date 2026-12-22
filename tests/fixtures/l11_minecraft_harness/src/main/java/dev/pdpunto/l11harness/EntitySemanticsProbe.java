package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Optional;
import net.minecraft.entity.Entity;
import net.minecraft.entity.EntityType;
import net.minecraft.entity.LivingEntity;
import net.minecraft.entity.SpawnReason;
import net.minecraft.entity.attribute.EntityAttribute;
import net.minecraft.entity.attribute.EntityAttributes;
import net.minecraft.entity.mob.SpiderEntity;
import net.minecraft.entity.mob.ZombieEntity;
import net.minecraft.entity.passive.CowEntity;
import net.minecraft.entity.passive.PigEntity;
import net.minecraft.item.Item;
import net.minecraft.item.SpawnEggItem;
import net.minecraft.loot.LootTable;
import net.minecraft.registry.Registries;
import net.minecraft.registry.RegistryKey;
import net.minecraft.registry.RegistryKeys;
import net.minecraft.registry.entry.RegistryEntry;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.world.ServerWorld;
import net.minecraft.util.Identifier;
import net.minecraft.util.collection.Weighted;
import net.minecraft.world.biome.Biome;
import net.minecraft.world.biome.SpawnSettings;

/** Vertical D: compare a registered basic mob with its declared vanilla base and extras. */
final class EntitySemanticsProbe {
    private static final double TOLERANCE = 1.0E-4;

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private EntitySemanticsProbe() {}

    static HarnessResult observe(HarnessConfig config, HarnessIdentity identity, MinecraftServer server, ServerWorld world) {
        String entityId = property("pd.agent.observationEntityId");
        String base = property("pd.agent.observationEntityBase");
        String spawnGroup = property("pd.agent.observationEntitySpawnGroup");
        Map<String, Double> attributes = parseAttributes(property("pd.agent.observationEntityAttributes"));
        boolean drops = Boolean.parseBoolean(property("pd.agent.observationEntityDrops"));
        String spawnEgg = property("pd.agent.observationEntitySpawnEgg");
        String spawn = property("pd.agent.observationEntitySpawn");
        JsonObject expected = new JsonObject();
        expected.addProperty("entity_id", entityId);
        expected.addProperty("base", base);
        expected.addProperty("semantics_match", true);

        Identifier identifier = Identifier.tryParse(entityId);
        Optional<EntityType<?>> type = identifier == null ? Optional.empty() : Registries.ENTITY_TYPE.getOptionalValue(identifier);
        EntitySemanticsProbe probe = new EntitySemanticsProbe();
        probe.record("registry_entry", true, type.isPresent());
        if (type.isPresent()) {
            probe.inspect(server, world, identifier, type.get(), base, spawnGroup, attributes, drops, spawnEgg, spawn);
        }
        JsonObject actual = new JsonObject();
        actual.addProperty("entity_id", entityId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult.entitySemantics(
            config, identity, expected, actual, probe.pass ? "PASS" : "FAIL",
            probe.pass ? "entity matches its declared vanilla base and extras" : "entity does not match the declared semantics"
        );
    }

    private void inspect(MinecraftServer server, ServerWorld world, Identifier identifier, EntityType<?> type, String base,
            String spawnGroup, Map<String, Double> attributes, boolean drops, String spawnEgg, String spawn) {
        record("spawn_group", spawnGroup, type.getSpawnGroup().name());
        Entity entity = type.create(world, SpawnReason.COMMAND);
        Entity vanilla = vanillaType(base).create(world, SpawnReason.COMMAND);
        record("base_class", baseClass(base).getSimpleName(),
            baseClass(base).isInstance(entity) ? baseClass(base).getSimpleName() : entity == null ? null : entity.getClass().getName());
        if (entity instanceof LivingEntity living && vanilla instanceof LivingEntity reference) {
            for (Map.Entry<String, RegistryEntry<EntityAttribute>> attribute : attributeTable().entrySet()) {
                String name = attribute.getKey();
                RegistryEntry<EntityAttribute> entry = attribute.getValue();
                Double declared = attributes.get(name);
                Double vanillaValue = reference.getAttributes().hasAttribute(entry) ? reference.getAttributeBaseValue(entry) : null;
                Double actualValue = living.getAttributes().hasAttribute(entry) ? living.getAttributeBaseValue(entry) : null;
                record("attribute_" + name, declared != null ? declared : vanillaValue, actualValue);
            }
        }
        if (drops) {
            String expectedKey = identifier.getNamespace() + ":entities/" + identifier.getPath();
            Optional<RegistryKey<LootTable>> key = type.getLootTableKey();
            record("loot_table_key", expectedKey, key.map(value -> value.getValue().toString()).orElse(null));
            boolean loaded = key.isPresent() && server.getReloadableRegistries().getLootTable(key.get()) != LootTable.EMPTY;
            record("loot_table_loaded", true, loaded);
        }
        if (!"none".equals(spawnEgg)) {
            Identifier eggId = Identifier.tryParse(spawnEgg);
            Optional<Item> egg = eggId == null ? Optional.empty() : Registries.ITEM.getOptionalValue(eggId);
            record("spawn_egg_registered", true, egg.isPresent() && egg.get() instanceof SpawnEggItem);
            SpawnEggItem linked = SpawnEggItem.forEntity(type);
            record("spawn_egg_type", spawnEgg, linked == null ? null : Registries.ITEM.getId(linked).toString());
        }
        if (!"none".equals(spawn)) {
            String[] parts = spawn.split(",");
            Identifier biomeId = Identifier.of("minecraft", sampleBiome(parts[0]));
            Optional<Biome> biome = server.getRegistryManager().getOrThrow(RegistryKeys.BIOME).getOptionalValue(biomeId);
            Integer weight = null;
            String group = null;
            if (biome.isPresent()) {
                for (Weighted<SpawnSettings.SpawnEntry> entry : biome.get().getSpawnSettings().getSpawnEntries(type.getSpawnGroup()).getEntries()) {
                    if (entry.value().type() == type) {
                        weight = entry.weight();
                        group = entry.value().minGroupSize() + "," + entry.value().maxGroupSize();
                    }
                }
            }
            record("natural_spawn_weight", Integer.parseInt(parts[1]), weight);
            record("natural_spawn_group", parts[2] + "," + parts[3], group);
        }
    }

    private static Map<String, RegistryEntry<EntityAttribute>> attributeTable() {
        Map<String, RegistryEntry<EntityAttribute>> table = new LinkedHashMap<>();
        table.put("max_health", EntityAttributes.MAX_HEALTH);
        table.put("movement_speed", EntityAttributes.MOVEMENT_SPEED);
        table.put("attack_damage", EntityAttributes.ATTACK_DAMAGE);
        table.put("armor", EntityAttributes.ARMOR);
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
            case "zombie" -> EntityType.ZOMBIE;
            case "spider" -> EntityType.SPIDER;
            case "pig" -> EntityType.PIG;
            case "cow" -> EntityType.COW;
            default -> throw new IllegalArgumentException("unsupported entity base: " + base);
        };
    }

    private static Class<?> baseClass(String base) {
        return switch (base) {
            case "zombie" -> ZombieEntity.class;
            case "spider" -> SpiderEntity.class;
            case "pig" -> PigEntity.class;
            case "cow" -> CowEntity.class;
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
