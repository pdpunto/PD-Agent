from __future__ import annotations

import json
from pathlib import Path

import pytest

from pd_agent.validation.prebuild import _vertical_d_violations
from tests.unit.test_m3_vertical_d_resolver import _entity_spec, ruby_zombie_payload
from tests.unit.test_m3_vertical_c_resolver import resolve_contract

YARN_ENTITY = """package examplemod;

import net.minecraft.entity.EntityType;
import net.minecraft.entity.SpawnGroup;
import net.minecraft.entity.attribute.EntityAttributes;
import net.minecraft.entity.mob.ZombieEntity;
import net.minecraft.world.World;

public class RubyZombieEntity extends ZombieEntity {
    public static final EntityType<RubyZombieEntity> TYPE = Registry.register(Registries.ENTITY_TYPE,
        Identifier.of("examplemod", "ruby_zombie"),
        EntityType.Builder.create(RubyZombieEntity::new, SpawnGroup.MONSTER).dimensions(0.6f, 1.95f).build(KEY));
    public static final Item RUBY_ZOMBIE_SPAWN_EGG = Registry.register(Registries.ITEM, Identifier.of("examplemod", "ruby_zombie_spawn_egg"),
        new SpawnEggItem(new Item.Settings().spawnEgg(TYPE)));

    public RubyZombieEntity(EntityType<? extends ZombieEntity> type, World world) { super(type, world); }

    public static void register() {
        FabricDefaultAttributeRegistry.register(TYPE, ZombieEntity.createZombieAttributes()
            .add(EntityAttributes.MAX_HEALTH, 30.0).add(EntityAttributes.ATTACK_DAMAGE, 4.0));
        BiomeModifications.addSpawn(BiomeSelectors.foundInOverworld(), SpawnGroup.MONSTER, TYPE, 20, 1, 3);
        ItemGroupEvents.modifyEntriesEvent(ItemGroups.SPAWN_EGGS).register(entries -> entries.add(RUBY_ZOMBIE_SPAWN_EGG));
    }
}
"""

YARN_CLIENT = """package examplemod;

import net.fabricmc.api.ClientModInitializer;

public class ExamplemodClient implements ClientModInitializer {
    private static final Identifier TEXTURE = Identifier.of("examplemod", "textures/entity/ruby_zombie.png");

    @Override
    public void onInitializeClient() {
        EntityRendererRegistry.register(RubyZombieEntity.TYPE, context -> new ZombieEntityRenderer(context) {
            @Override
            public Identifier getTexture(ZombieEntityRenderState state) { return TEXTURE; }
        });
    }
}
"""

MOJANG_ENTITY = """package examplemod;

public class RubyZombieEntity extends Zombie {
    public static final EntityType<RubyZombieEntity> TYPE = Registry.register(BuiltInRegistries.ENTITY_TYPE,
        Identifier.fromNamespaceAndPath("examplemod", "ruby_zombie"),
        EntityType.Builder.of(RubyZombieEntity::new, MobCategory.MONSTER).sized(0.6f, 1.95f).build(KEY));
    public static final Item RUBY_ZOMBIE_SPAWN_EGG = Registry.register(BuiltInRegistries.ITEM, Identifier.fromNamespaceAndPath("examplemod", "ruby_zombie_spawn_egg"),
        new SpawnEggItem(new Item.Properties().spawnEgg(TYPE)));

    public RubyZombieEntity(EntityType<? extends Zombie> type, Level level) { super(type, level); }

    public static void register() {
        FabricDefaultAttributeRegistry.register(TYPE, Zombie.createAttributes()
            .add(Attributes.MAX_HEALTH, 30.0).add(Attributes.ATTACK_DAMAGE, 4.0));
        BiomeModifications.addSpawn(BiomeSelectors.foundInOverworld(), MobCategory.MONSTER, TYPE, 20, 1, 3);
        CreativeModeTabEvents.modifyOutputEvent(CreativeModeTabs.SPAWN_EGGS).register(output -> output.accept(RUBY_ZOMBIE_SPAWN_EGG));
    }
}
"""

MOJANG_CLIENT = """package examplemod;

public class ExamplemodClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        EntityRendererRegistry.register(RubyZombieEntity.TYPE, context -> new ZombieRenderer(context) {
            @Override
            public Identifier getTextureLocation(ZombieRenderState state) {
                return Identifier.fromNamespaceAndPath("examplemod", "textures/entity/ruby_zombie.png");
            }
        });
    }
}
"""


def _write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")


def _project(tmp_path: Path, platform: str) -> tuple[Path, dict]:
    spec = _entity_spec(resolve_contract(tmp_path / "resolve", ruby_zombie_payload(), platform=platform))
    root = tmp_path / "project"
    yarn = platform == "1.21.11"
    _write(root, "build.gradle", 'dependencies { modImplementation "net.fabricmc.fabric-api:fabric-api:${fabric_api_version}" }')
    _write(root, spec["source_path"], YARN_ENTITY if yarn else MOJANG_ENTITY)
    _write(root, spec["client_source_path"], YARN_CLIENT if yarn else MOJANG_CLIENT)
    _write(root, "src/main/resources/fabric.mod.json", {
        "schemaVersion": 1, "id": "examplemod",
        "entrypoints": {"main": ["examplemod.ExamplemodMod"], "client": ["examplemod.ExamplemodClient"]},
    })
    _write(root, "src/main/resources/assets/examplemod/lang/en_us.json", {
        "entity.examplemod.ruby_zombie": "Ruby Zombie",
        "item.examplemod.ruby_zombie_spawn_egg": "Ruby Zombie Spawn Egg",
    })
    _write(root, spec["loot_table_path"], {
        "type": "minecraft:entity",
        "pools": [
            {"rolls": 1, "entries": [{"type": "minecraft:item", "name": "examplemod:ruby"}]},
            {"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:rotten_flesh"}]},
        ],
    })
    egg = spec["spawn_egg_texture"]
    _write(root, egg["item_model_path"], {"parent": "minecraft:item/generated", "textures": {"layer0": egg["texture_reference"]}})
    _write(root, egg["item_definition_path"], {"model": {"type": "minecraft:model", "model": "examplemod:item/ruby_zombie_spawn_egg"}})
    return root, spec


def _codes(root: Path, spec: dict) -> list[str]:
    return [violation.code for violation in _vertical_d_violations(root, spec)]


@pytest.mark.parametrize("platform", ["1.21.11", "26.2"])
def test_complete_entity_project_passes(tmp_path: Path, platform: str) -> None:
    root, spec = _project(tmp_path, platform)

    assert _codes(root, spec) == []


def test_missing_fabric_api_is_reported(tmp_path: Path) -> None:
    root, spec = _project(tmp_path, "1.21.11")
    _write(root, "build.gradle", "dependencies { }")

    assert _codes(root, spec) == ["VERTICAL_D_FABRIC_API_MISSING"]


@pytest.mark.parametrize(("old", "new", "code"), [
    ("extends ZombieEntity", "extends HostileEntity", "VERTICAL_D_BASE_MISMATCH"),
    ("EntityType.Builder.create(", "EntityType.Builder.make(", "VERTICAL_D_ENTITY_TYPE_MISSING"),
    ("ZombieEntity.createZombieAttributes()", "HostileEntity.createHostileAttributes()", "VERTICAL_D_ATTRIBUTES_MISSING"),
    (".add(EntityAttributes.ATTACK_DAMAGE, 4.0)", "", "VERTICAL_D_ATTRIBUTE_MISSING"),
    (".spawnEgg(TYPE)", "", "VERTICAL_D_SPAWN_EGG_MISSING"),
    ("TYPE, 20, 1, 3", "TYPE, 5, 1, 3", "VERTICAL_D_NATURAL_SPAWN_MISSING"),
    ("SpawnGroup.MONSTER).dimensions", "MobCategory.MONSTER).dimensions", "VERTICAL_D_API_PROFILE_MISMATCH"),
    ("entries.add(RUBY_ZOMBIE_SPAWN_EGG)", "entries.add(OTHER)", "VERTICAL_D_CREATIVE_TAB_MISSING"),
    ("ItemGroups.SPAWN_EGGS", "ItemGroups.COMBAT", "VERTICAL_D_CREATIVE_TAB_MISSING"),
])
def test_entity_source_defects_are_reported(tmp_path: Path, old: str, new: str, code: str) -> None:
    root, spec = _project(tmp_path, "1.21.11")
    path = root / spec["source_path"]
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    assert code in _codes(root, spec)


@pytest.mark.parametrize(("old", "new", "code"), [
    ("ZombieEntityRenderer", "MobRenderer", "VERTICAL_D_RENDERER_MISSING"),
    ("textures/entity/ruby_zombie.png", "textures/entity/zombie.png", "VERTICAL_D_TEXTURE_NOT_USED"),
    ("implements ClientModInitializer", "", "VERTICAL_D_CLIENT_ENTRYPOINT_MISSING"),
])
def test_client_defects_are_reported(tmp_path: Path, old: str, new: str, code: str) -> None:
    root, spec = _project(tmp_path, "1.21.11")
    path = root / spec["client_source_path"]
    path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    assert code in _codes(root, spec)


def test_resource_defects_are_reported(tmp_path: Path) -> None:
    root, spec = _project(tmp_path, "26.2")
    _write(root, "src/main/resources/fabric.mod.json", {"schemaVersion": 1, "id": "examplemod", "entrypoints": {"main": ["examplemod.ExamplemodMod"]}})
    _write(root, "src/main/resources/assets/examplemod/lang/en_us.json", {"entity.examplemod.ruby_zombie": "Ruby Zombie"})
    _write(root, spec["loot_table_path"], {"type": "minecraft:entity", "pools": [{"rolls": 1, "entries": [{"type": "minecraft:item", "name": "minecraft:rotten_flesh"}]}]})
    egg = spec["spawn_egg_texture"]
    _write(root, egg["item_model_path"], {"parent": "minecraft:item/generated", "textures": {"layer0": "minecraft:item/zombie_spawn_egg"}})
    (root / egg["item_definition_path"]).unlink()

    assert sorted(_codes(root, spec)) == [
        "VERTICAL_D_CLIENT_ENTRYPOINT_MISSING",
        "VERTICAL_D_LANG_ENTRY_MISSING",
        "VERTICAL_D_LOOT_TABLE_MISMATCH",
        "VERTICAL_D_SPAWN_EGG_DEFINITION_INVALID",
        "VERTICAL_D_SPAWN_EGG_MODEL_INVALID",
    ]


def test_missing_sources_are_reported(tmp_path: Path) -> None:
    root, spec = _project(tmp_path, "26.2")
    (root / spec["source_path"]).unlink()
    (root / spec["client_source_path"]).unlink()

    codes = _codes(root, spec)
    assert "VERTICAL_D_SOURCE_MISSING" in codes
    assert "VERTICAL_D_CLIENT_SOURCE_MISSING" in codes


def test_invalid_spec_fails_closed(tmp_path: Path) -> None:
    assert _codes(tmp_path, {"profile": "vertical_d_entity_v1", "base": "zombie"}) == ["VERTICAL_D_SPEC_INVALID"]


def test_workspace_validator_runs_the_entity_profile_from_the_contract(tmp_path: Path) -> None:
    from pd_agent.validation.prebuild import PreBuildWorkspaceValidator

    contract = resolve_contract(tmp_path / "resolve", ruby_zombie_payload())
    root = tmp_path / "empty"
    root.mkdir()

    result = PreBuildWorkspaceValidator(semantic_validators=()).validate(root, contract)

    codes = {violation.code for violation in result.violations}
    assert {"VERTICAL_D_SOURCE_MISSING", "VERTICAL_D_CLIENT_SOURCE_MISSING", "VERTICAL_D_FABRIC_API_MISSING"} <= codes
