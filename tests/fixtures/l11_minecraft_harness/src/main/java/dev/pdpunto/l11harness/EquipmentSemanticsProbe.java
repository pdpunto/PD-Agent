package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.Locale;
import java.util.Optional;
import net.minecraft.block.BlockState;
import net.minecraft.block.Blocks;
import net.minecraft.component.ComponentMap;
import net.minecraft.component.DataComponentTypes;
import net.minecraft.component.type.AttributeModifiersComponent;
import net.minecraft.component.type.EnchantableComponent;
import net.minecraft.component.type.EquippableComponent;
import net.minecraft.component.type.RepairableComponent;
import net.minecraft.component.type.ToolComponent;
import net.minecraft.entity.attribute.EntityAttribute;
import net.minecraft.entity.attribute.EntityAttributes;
import net.minecraft.item.Item;
import net.minecraft.item.ToolMaterial;
import net.minecraft.item.equipment.ArmorMaterial;
import net.minecraft.item.equipment.ArmorMaterials;
import net.minecraft.item.equipment.EquipmentType;
import net.minecraft.registry.Registries;
import net.minecraft.registry.entry.RegistryEntry;
import net.minecraft.registry.tag.TagKey;
import net.minecraft.util.Identifier;

/** Vertical C: compare an item's default components with its vanilla material. */
final class EquipmentSemanticsProbe {
    private static final double TOLERANCE = 1.0E-4;

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private EquipmentSemanticsProbe() {}

    static HarnessResult observe(HarnessConfig config, HarnessIdentity identity) {
        String itemId = property("pd.agent.observationItemId");
        String family = property("pd.agent.observationEquipmentFamily");
        String variant = property("pd.agent.observationEquipmentVariant");
        String material = property("pd.agent.observationEquipmentMaterial");
        JsonObject expected = new JsonObject();
        expected.addProperty("item_id", itemId);
        expected.addProperty("family", family);
        expected.addProperty("variant", variant);
        expected.addProperty("material", material);
        expected.addProperty("semantics_match", true);

        Identifier identifier = Identifier.tryParse(itemId);
        Optional<Item> item = identifier == null ? Optional.empty() : Registries.ITEM.getOptionalValue(identifier);
        EquipmentSemanticsProbe probe = new EquipmentSemanticsProbe();
        if (item.isEmpty()) {
            probe.record("registry_entry", true, false);
        } else if ("armor".equals(family)) {
            probe.armor(item.get().getComponents(), armorMaterial(material), armorType(variant));
        } else {
            double attackDamage = Double.parseDouble(property("pd.agent.observationAttackDamage"));
            double attackSpeed = Double.parseDouble(property("pd.agent.observationAttackSpeed"));
            probe.toolOrWeapon(item.get().getComponents(), family, variant, toolMaterial(material), attackDamage, attackSpeed);
        }
        JsonObject actual = new JsonObject();
        actual.addProperty("item_id", itemId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult.equipmentSemantics(
            config, identity, expected, actual, probe.pass ? "PASS" : "FAIL",
            probe.pass ? "item components match the vanilla material semantics" : "item components do not match the declared equipment semantics"
        );
    }

    private void toolOrWeapon(ComponentMap components, String family, String variant, ToolMaterial material,
            double attackDamage, double attackSpeed) {
        common(components, material.durability(), material.repairItems(), material.enchantmentValue());
        if ("tool".equals(family)) {
            ToolComponent tool = components.get(DataComponentTypes.TOOL);
            BlockState reference = referenceBlock(variant);
            record("tool_component", true, tool != null);
            record("tool_speed", (double) material.speed(), tool == null ? null : (double) tool.getSpeed(reference));
            record("tool_correct_for_drops", true, tool != null && tool.isCorrectForDrops(reference));
        } else {
            record("weapon_component", true, components.get(DataComponentTypes.WEAPON) != null);
        }
        AttributeModifiersComponent modifiers = components.get(DataComponentTypes.ATTRIBUTE_MODIFIERS);
        record("attack_damage", attackDamage + material.attackDamageBonus(), modifier(modifiers, EntityAttributes.ATTACK_DAMAGE));
        record("attack_speed", attackSpeed, modifier(modifiers, EntityAttributes.ATTACK_SPEED));
    }

    private void armor(ComponentMap components, ArmorMaterial material, EquipmentType type) {
        common(components, type.getMaxDamage(material.durability()), material.repairIngredient(), material.enchantmentValue());
        EquippableComponent equippable = components.get(DataComponentTypes.EQUIPPABLE);
        record("equip_slot", type.getEquipmentSlot().asString(), equippable == null ? null : equippable.slot().asString());
        AttributeModifiersComponent modifiers = components.get(DataComponentTypes.ATTRIBUTE_MODIFIERS);
        record("armor_defense", (double) material.defense().get(type), modifier(modifiers, EntityAttributes.ARMOR));
        if (material.toughness() > 0) {
            record("armor_toughness", (double) material.toughness(), modifier(modifiers, EntityAttributes.ARMOR_TOUGHNESS));
        }
    }

    private void common(ComponentMap components, int durability, TagKey<Item> repairTag, int enchantability) {
        Integer maxDamage = components.get(DataComponentTypes.MAX_DAMAGE);
        record("durability", durability, maxDamage);
        RepairableComponent repairable = components.get(DataComponentTypes.REPAIRABLE);
        String actualTag = repairable == null ? null : repairable.items().getTagKey().map(tag -> tag.id().toString()).orElse("<direct>");
        record("repair_tag", repairTag.id().toString(), actualTag);
        EnchantableComponent enchantable = components.get(DataComponentTypes.ENCHANTABLE);
        record("enchantable", enchantability, enchantable == null ? null : enchantable.value());
    }

    private static Double modifier(AttributeModifiersComponent modifiers, RegistryEntry<EntityAttribute> attribute) {
        if (modifiers == null) return null;
        Double total = null;
        for (AttributeModifiersComponent.Entry entry : modifiers.modifiers()) {
            if (entry.attribute().equals(attribute)) {
                total = (total == null ? 0.0 : total) + entry.modifier().value();
            }
        }
        return total;
    }

    private void record(String name, Object expected, Object actual) {
        boolean matches;
        if (expected instanceof Number e && actual instanceof Number a) {
            matches = Math.abs(e.doubleValue() - a.doubleValue()) <= TOLERANCE;
        } else {
            matches = expected.equals(actual);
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

    private static BlockState referenceBlock(String subtype) {
        return switch (subtype) {
            case "pickaxe" -> Blocks.STONE.getDefaultState();
            case "axe" -> Blocks.OAK_LOG.getDefaultState();
            case "shovel" -> Blocks.DIRT.getDefaultState();
            case "hoe" -> Blocks.HAY_BLOCK.getDefaultState();
            default -> throw new IllegalArgumentException("unsupported tool subtype: " + subtype);
        };
    }

    private static ToolMaterial toolMaterial(String name) {
        return switch (name) {
            case "wood" -> ToolMaterial.WOOD;
            case "stone" -> ToolMaterial.STONE;
            case "copper" -> ToolMaterial.COPPER;
            case "iron" -> ToolMaterial.IRON;
            case "gold" -> ToolMaterial.GOLD;
            case "diamond" -> ToolMaterial.DIAMOND;
            case "netherite" -> ToolMaterial.NETHERITE;
            default -> throw new IllegalArgumentException("unsupported tool material: " + name);
        };
    }

    private static ArmorMaterial armorMaterial(String name) {
        return switch (name) {
            case "leather" -> ArmorMaterials.LEATHER;
            case "copper" -> ArmorMaterials.COPPER;
            case "chain" -> ArmorMaterials.CHAIN;
            case "iron" -> ArmorMaterials.IRON;
            case "gold" -> ArmorMaterials.GOLD;
            case "diamond" -> ArmorMaterials.DIAMOND;
            case "netherite" -> ArmorMaterials.NETHERITE;
            default -> throw new IllegalArgumentException("unsupported armor material: " + name);
        };
    }

    private static EquipmentType armorType(String slot) {
        return EquipmentType.valueOf(slot.toUpperCase(Locale.ROOT));
    }

    private static String property(String key) {
        String value = System.getProperty(key);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + key);
        return value.trim();
    }
}
