"""PRE_BUILD: every contract source that registers content is loaded by the mod initializer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pd_agent.validation.prebuild import _initialization_violations

_BLOCK = """package gemmod;
import net.minecraft.registry.Registry;
public final class SapphireOreBlock {
    public static final Object ORE = Registry.register(null, null, null);
    public static void initialize() {}
}
"""
_WORLD = """package gemmod;
public final class SapphireWorldGen {
    public static void register() { BiomeModifications.addFeature(null, null, null); }
}
"""


def _project(tmp_path: Path, initializer_body: str, *, imports: str = "", extra: dict[str, str] | None = None) -> tuple[Path, list]:
    root = tmp_path / "mod"
    java = root / "src/main/java"
    (java / "gemmod").mkdir(parents=True)
    (java / "com/example").mkdir(parents=True)
    (java / "gemmod/SapphireOreBlock.java").write_text(_BLOCK, encoding="utf-8")
    (java / "gemmod/SapphireWorldGen.java").write_text(_WORLD, encoding="utf-8")
    for name, text in (extra or {}).items():
        (java / name).write_text(text, encoding="utf-8")
    (java / "com/example/GemMod.java").write_text(
        f"package com.example;\n{imports}\npublic final class GemMod implements ModInitializer {{\n"
        f"    @Override public void onInitialize() {{ {initializer_body} }}\n}}\n",
        encoding="utf-8",
    )
    resources = root / "src/main/resources"
    resources.mkdir(parents=True)
    (resources / "fabric.mod.json").write_text(json.dumps({"entrypoints": {"main": ["com.example.GemMod"]}}), encoding="utf-8")
    validations = [
        {"spec": {"profile": "vertical_e_block_v1", "source_path": "src/main/java/gemmod/SapphireOreBlock.java"}},
        {"spec": {"profile": "vertical_e_data_v1", "source_path": "src/main/java/gemmod/SapphireWorldGen.java"}},
    ]
    return root, validations


def test_unloaded_registering_sources_get_one_actionable_violation(tmp_path: Path) -> None:
    root, validations = _project(tmp_path, "")

    violations = _initialization_violations(root, validations)

    assert [item.code for item in violations] == ["REGISTRATION_NOT_INITIALIZED"]
    assert violations[0].requirement == "src/main/java/com/example/GemMod.java"
    assert "gemmod.SapphireOreBlock.initialize();" in violations[0].message
    assert "gemmod.SapphireWorldGen.initialize();" in violations[0].message


@pytest.mark.parametrize(("body", "imports"), [
    ("gemmod.SapphireOreBlock.initialize(); gemmod.SapphireWorldGen.register();", ""),
    ("SapphireOreBlock.initialize(); SapphireWorldGen.register();", "import gemmod.*;"),
])
def test_called_sources_pass(tmp_path: Path, body: str, imports: str) -> None:
    root, validations = _project(tmp_path, body, imports=imports)
    assert _initialization_violations(root, validations) == []


def test_sources_reached_through_another_class_pass(tmp_path: Path) -> None:
    registry = "package gemmod;\npublic final class ModContent {\n    public static void initialize() { SapphireOreBlock.initialize(); SapphireWorldGen.register(); }\n}\n"
    root, validations = _project(tmp_path, "gemmod.ModContent.initialize();", extra={"gemmod/ModContent.java": registry})
    assert _initialization_violations(root, validations) == []


def test_an_import_or_a_comment_alone_does_not_load_a_class(tmp_path: Path) -> None:
    root, validations = _project(
        tmp_path, "// SapphireOreBlock.initialize(); SapphireWorldGen.register();",
        imports="import gemmod.SapphireOreBlock;\nimport gemmod.SapphireWorldGen;",
    )
    assert [item.code for item in _initialization_violations(root, validations)] == ["REGISTRATION_NOT_INITIALIZED"]


def test_without_a_readable_entrypoint_nothing_is_guessed(tmp_path: Path) -> None:
    root, validations = _project(tmp_path, "")
    (root / "src/main/resources/fabric.mod.json").write_text("{}", encoding="utf-8")
    assert _initialization_violations(root, validations) == []


def test_a_class_literal_does_not_load_a_class(tmp_path: Path) -> None:
    # Seen in a 26.2 Codex run: `X.class.getName()` compiles but never runs X's static registrations.
    root, validations = _project(
        tmp_path, "SapphireOreBlock.class.getName(); SapphireWorldGen.register();", imports="import gemmod.*;",
    )

    violations = _initialization_violations(root, validations)

    assert [item.observed for item in violations] == [["src/main/java/gemmod/SapphireOreBlock.java"]]
