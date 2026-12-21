package dev.pdpunto.l11harness;

import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.util.Locale;
import java.util.Optional;
import net.minecraft.core.Holder;
import net.minecraft.core.component.DataComponentMap;
import net.minecraft.core.component.DataComponents;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.tags.TagKey;
import net.minecraft.world.entity.ai.attributes.Attribute;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ToolMaterial;
import net.minecraft.world.item.component.ItemAttributeModifiers;
import net.minecraft.world.item.component.Tool;
import net.minecraft.world.item.enchantment.Enchantable;
import net.minecraft.world.item.enchantment.Repairable;
import net.minecraft.world.item.equipment.ArmorMaterial;
import net.minecraft.world.item.equipment.ArmorMaterials;
import net.minecraft.world.item.equipment.ArmorType;
import net.minecraft.world.item.equipment.Equippable;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

/** Vertical C on 26.2: compare an item's default components with its vanilla material. */
final class EquipmentSemanticsProbe26_2 {
    private static final double TOLERANCE = 1.0E-4;

    private final JsonArray checks = new JsonArray();
    private boolean pass = true;

    private EquipmentSemanticsProbe26_2() {}

    static HarnessResult26_2 observe(HarnessConfig26_2 config, HarnessIdentity26_2 identity) {
        String itemId = property("pd.agent.observationItemId");
        String family = property("pd.agent.observationEquipmentFamily");
        String variant = property("pd.agent.observationEquipmentVariant");
        String material = property("pd.agent.observationEquipmentMaterial");
        Identifier identifier = Identifier.tryParse(itemId);
        Optional<Item> item = identifier == null ? Optional.empty() : BuiltInRegistries.ITEM.getOptional(identifier);
        EquipmentSemanticsProbe26_2 probe = new EquipmentSemanticsProbe26_2();
        if (item.isEmpty()) {
            probe.record("registry_entry", true, false);
        } else if ("armor".equals(family)) {
            probe.armor(item.get().components(), armorMaterial(material), ArmorType.valueOf(variant.toUpperCase(Locale.ROOT)));
        } else {
            double attackDamage = Double.parseDouble(property("pd.agent.observationAttackDamage"));
            double attackSpeed = Double.parseDouble(property("pd.agent.observationAttackSpeed"));
            probe.toolOrWeapon(item.get().components(), family, variant, toolMaterial(material), attackDamage, attackSpeed);
        }
        JsonObject actual = new JsonObject();
        actual.addProperty("item_id", itemId);
        actual.addProperty("semantics_match", probe.pass);
        actual.add("checks", probe.checks);
        return HarnessResult26_2.equipment(
            config, identity, probe.pass,
            probe.pass ? "item components match the vanilla material semantics" : "item components do not match the declared equipment semantics",
            actual.toString()
        );
    }

    private void toolOrWeapon(DataComponentMap components, String family, String variant, ToolMaterial material,
            double attackDamage, double attackSpeed) {
        common(components, material.durability(), material.repairItems(), material.enchantmentValue());
        if ("tool".equals(family)) {
            Tool tool = components.get(DataComponents.TOOL);
            BlockState reference = referenceBlock(variant);
            record("tool_component", true, tool != null);
            record("tool_speed", (double) material.speed(), tool == null ? null : (double) tool.getMiningSpeed(reference));
            record("tool_correct_for_drops", true, tool != null && tool.isCorrectForDrops(reference));
        } else {
            record("weapon_component", true, components.get(DataComponents.WEAPON) != null);
        }
        ItemAttributeModifiers modifiers = components.get(DataComponents.ATTRIBUTE_MODIFIERS);
        record("attack_damage", attackDamage + material.attackDamageBonus(), modifier(modifiers, Attributes.ATTACK_DAMAGE));
        record("attack_speed", attackSpeed, modifier(modifiers, Attributes.ATTACK_SPEED));
    }

    private void armor(DataComponentMap components, ArmorMaterial material, ArmorType type) {
        common(components, type.getDurability(material.durability()), material.repairIngredient(), material.enchantmentValue());
        Equippable equippable = components.get(DataComponents.EQUIPPABLE);
        record("equip_slot", type.getSlot().getSerializedName(), equippable == null ? null : equippable.slot().getSerializedName());
        ItemAttributeModifiers modifiers = components.get(DataComponents.ATTRIBUTE_MODIFIERS);
        record("armor_defense", (double) material.defense().get(type), modifier(modifiers, Attributes.ARMOR));
        if (material.toughness() > 0) {
            record("armor_toughness", (double) material.toughness(), modifier(modifiers, Attributes.ARMOR_TOUGHNESS));
        }
    }

    private void common(DataComponentMap components, int durability, TagKey<Item> repairTag, int enchantability) {
        record("durability", durability, components.get(DataComponents.MAX_DAMAGE));
        Repairable repairable = components.get(DataComponents.REPAIRABLE);
        String actualTag = repairable == null ? null : repairable.items().unwrapKey().map(tag -> tag.location().toString()).orElse("<direct>");
        record("repair_tag", repairTag.location().toString(), actualTag);
        Enchantable enchantable = components.get(DataComponents.ENCHANTABLE);
        record("enchantable", enchantability, enchantable == null ? null : enchantable.value());
    }

    private static Double modifier(ItemAttributeModifiers modifiers, Holder<Attribute> attribute) {
        if (modifiers == null) return null;
        Double total = null;
        for (ItemAttributeModifiers.Entry entry : modifiers.modifiers()) {
            if (entry.attribute().equals(attribute)) {
                total = (total == null ? 0.0 : total) + entry.modifier().amount();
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
            case "pickaxe" -> Blocks.STONE.defaultBlockState();
            case "axe" -> Blocks.OAK_LOG.defaultBlockState();
            case "shovel" -> Blocks.DIRT.defaultBlockState();
            case "hoe" -> Blocks.HAY_BLOCK.defaultBlockState();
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
            case "chain" -> ArmorMaterials.CHAINMAIL;
            case "iron" -> ArmorMaterials.IRON;
            case "gold" -> ArmorMaterials.GOLD;
            case "diamond" -> ArmorMaterials.DIAMOND;
            case "netherite" -> ArmorMaterials.NETHERITE;
            default -> throw new IllegalArgumentException("unsupported armor material: " + name);
        };
    }

    private static String property(String key) {
        String value = System.getProperty(key);
        if (value == null || value.isBlank()) throw new IllegalArgumentException("missing " + key);
        return value.trim();
    }
}
