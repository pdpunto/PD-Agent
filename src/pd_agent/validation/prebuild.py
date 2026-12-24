"""Cheap deterministic validation for workspace resources."""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from pd_agent.core import ValidationResult, ValidationStage, ValidationStatus, ValidationViolation
from pd_agent.project import ProjectInspectionStatus, ProjectSnapshot, resolve_logical_resource_path
from pd_agent.tools import SecurePathResolver

from .fabric import FabricBlockIdentityValidator


class PreBuildValidationError(ValueError):
    """Malformed validator contract or unsafe workspace requirement."""


def _json_pointer_get(value: Any, pointer: str) -> Any:
    if not pointer.startswith("/"):
        raise KeyError(f"invalid JSON pointer: {pointer!r}")
    current = value
    for raw_token in pointer[1:].split("/"):
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, Mapping):
            if token not in current:
                raise KeyError(pointer)
            current = current[token]
        elif isinstance(current, list):
            try:
                current = current[int(token)]
            except (ValueError, IndexError) as exc:
                raise KeyError(pointer) from exc
        else:
            raise KeyError(pointer)
    return current


def _relative_path(value: Any) -> str:
    path = str(value).strip().replace("\\", "/")
    if not path:
        raise PreBuildValidationError("resource path must not be empty")
    parsed = PurePosixPath(path)
    if parsed.is_absolute() or ".." in parsed.parts:
        raise PreBuildValidationError(f"resource path escapes workspace: {path!r}")
    return parsed.as_posix()


def _contract_mapping(contract: Any) -> Mapping[str, Any]:
    if hasattr(contract, "to_dict") and callable(contract.to_dict):
        contract = contract.to_dict()
    if not isinstance(contract, Mapping):
        raise PreBuildValidationError("pre-build contract must be a mapping")
    return contract


def _recipe_violation(path: str, parsed: Any) -> ValidationViolation | None:
    """Reject JSON recipes that cannot be decoded by the recipe manager."""
    if "/recipe/" not in f"/{path}" or not isinstance(parsed, Mapping):
        return None
    recipe_type = parsed.get("type")
    result = parsed.get("result")
    invalid = not isinstance(recipe_type, str) or not recipe_type.strip() or not isinstance(result, Mapping)
    if not invalid and isinstance(result, Mapping):
        result_id = result.get("id", result.get("item"))
        invalid = not isinstance(result_id, str) or not result_id.strip()
    if not invalid and recipe_type.endswith("crafting_shaped"):
        invalid = not isinstance(parsed.get("pattern"), list) or not isinstance(parsed.get("key"), Mapping)
    if not invalid and recipe_type.endswith("crafting_shapeless"):
        invalid = not isinstance(parsed.get("ingredients"), list)
    if not invalid:
        return None
    return ValidationViolation(
        code="RECIPE_SCHEMA_INVALID",
        requirement=path,
        observed={"category": "invalid_recipe_schema", "type": recipe_type},
        expected="a typed recipe with a result and valid shaped/shapeless fields",
        actual=parsed,
        message=f"required recipe is not compatible with the supported recipe schema: {path}",
        phase="PRE_BUILD",
        evidence_refs=(f"workspace/{path}",),
    )


def _profile_violation(code: str, path: str, message: str, *, observed: Any = None, expected: Any = None) -> ValidationViolation:
    return ValidationViolation(
        code=code,
        requirement=path,
        observed=observed if observed is not None else {"path": path},
        expected=expected,
        actual=observed,
        message=message,
        phase="PRE_BUILD",
        evidence_refs=(f"workspace/{path}",),
    )


def _resource_paths(spec: Mapping[str, Any]) -> dict[str, str]:
    raw = spec.get("resource_paths", {})
    if not isinstance(raw, Mapping):
        return {}
    aliases = {"block-model": "block_model", "item-model": "item_model"}
    return {
        aliases.get(str(key), str(key)): str(value)
        for key, value in raw.items()
        if isinstance(value, str) and value.strip()
    }


def _item_definition_violations(
    path: str, definition: Any, namespace: str, item_id: str, code: str
) -> list[ValidationViolation]:
    """Minecraft 1.21.4+ draws an item only through assets/<ns>/items/<id>.json."""
    expected = {"model": {"type": "minecraft:model", "model": f"{namespace}:item/{item_id}"}}
    model = definition.get("model") if isinstance(definition, Mapping) else None
    if not isinstance(model, Mapping) or model.get("type") != "minecraft:model" or model.get("model") != f"{namespace}:item/{item_id}":
        return [_profile_violation(code, path, f"item definition must point at the item model: {json.dumps(expected)}", observed=definition, expected=expected)]
    return []


_REGISTERING_PROFILES = frozenset({
    "vertical_b_resources_v1", "vertical_d_entity_v1", "vertical_e_block_v1", "vertical_e_data_v1",
})
_JAVA_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def _java_code(text: str) -> str:
    """Code that can load a class: comments, imports and the package line removed."""
    code = _JAVA_COMMENT.sub(" ", text)
    return "\n".join(line for line in code.splitlines() if not line.strip().startswith(("import ", "package ")))


def _main_entrypoints(root: Path) -> list[str]:
    try:
        manifest = json.loads((root / "src/main/resources/fabric.mod.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries = manifest.get("entrypoints", {}).get("main", []) if isinstance(manifest, Mapping) else []
    result = []
    for entry in entries if isinstance(entries, list) else []:
        value = entry.get("value") if isinstance(entry, Mapping) else entry
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z_][\w.$]*", value):
            result.append(value.split("::", 1)[0])
    return result


def _initialization_violations(root: Path, validations: Any) -> list[ValidationViolation]:
    """Every contract source that registers content must be reachable from the mod initializer.

    Java runs a class's static registrations only when something loads the
    class; a source nobody references from the `main` entrypoint registers
    nothing and the game later misses its blocks and items.
    """
    sources: dict[str, str] = {}
    for validation in validations if isinstance(validations, (list, tuple)) else ():
        spec = validation.get("spec") if isinstance(validation, Mapping) else None
        if isinstance(spec, Mapping) and spec.get("profile") in _REGISTERING_PROFILES and isinstance(spec.get("source_path"), str):
            path = root / spec["source_path"]
            if path.is_file():
                sources[spec["source_path"]] = path.read_text(encoding="utf-8", errors="replace")
    entrypoints = _main_entrypoints(root)
    java_root = root / "src" / "main" / "java"
    if not sources or not entrypoints or not java_root.is_dir():
        return []
    entry_files = [java_root / (name.replace(".", "/") + ".java") for name in entrypoints]
    entry_files = [path for path in entry_files if path.is_file()]
    if not entry_files:
        return []
    classes = {path.stem: path for path in java_root.rglob("*.java")}
    reached = {path.stem for path in entry_files}
    pending = list(entry_files)
    while pending:
        code = _java_code(pending.pop().read_text(encoding="utf-8", errors="replace"))
        # Imports and `X.class` literals do not load a class, so its static registrations never run.
        code = re.sub(r"^\s*import\s+[\w.*\s]+;", "", code, flags=re.M)
        code = re.sub(r"\b\w+\s*\.\s*class\b", "", code)
        for name, path in classes.items():
            if name not in reached and re.search(rf"\b{re.escape(name)}\b", code):
                reached.add(name)
                pending.append(path)
    missing = [
        path for path, text in sorted(sources.items())
        if Path(path).stem not in reached and re.search(r"Registry\.register|BiomeModifications\.", text)
    ]
    if not missing:
        return []
    entry = entry_files[0].relative_to(root).as_posix()
    calls = []
    for path in missing:
        package = re.search(r"^\s*package\s+([\w.]+)\s*;", sources[path], re.M)
        qualified = f"{package.group(1)}.{Path(path).stem}" if package else Path(path).stem
        calls.append(f"{qualified}.initialize();")
    return [_profile_violation(
        "REGISTRATION_NOT_INITIALIZED",
        entry,
        "these sources register content but nothing loads them when the mod starts, so the game never sees "
        "their blocks and items: give each class `public static void initialize() {}` (keep its registrations) "
        f"and call them from onInitialize() in {entry}: " + " ".join(calls),
        observed=sorted(missing),
        expected=calls,
    )]


def _main_java_sources(root: Path) -> list[str]:
    source_root = root / "src" / "main" / "java"
    if not source_root.is_dir():
        return []
    return [path.read_text(encoding="utf-8", errors="replace") for path in sorted(source_root.rglob("*.java"))]


def _has_fabric_api(root: Path) -> bool:
    return any(
        "fabric-api" in text or "fabric_api" in text
        for text in (
            (root / name).read_text(encoding="utf-8", errors="replace")
            for name in ("build.gradle", "build.gradle.kts")
            if (root / name).is_file()
        )
    )


def _tab_registration_bodies(text: str, constants: tuple[str, ...]) -> list[str]:
    """The `.register(...)` argument of every creative tab event for the given tab constants."""
    bodies: list[str] = []
    pattern = r"(?:modifyEntriesEvent|modifyOutputEvent)\(\s*(?:" + "|".join(re.escape(name) for name in constants) + r")\s*\)\s*\.register\("
    for match in re.finditer(pattern, text):
        depth, index = 1, match.end()
        while index < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[index], 0)
            index += 1
        bodies.append(text[match.end():index])
    return bodies


def _creative_tab_violations(root: Path, tab: Any, item_id: str, code: str, location: str) -> list[ValidationViolation]:
    """The item must be added to its creative tab through the Fabric API event."""
    # Imported lazily: importing pd_agent.fabric pulls in the build package.
    from pd_agent.fabric.creative_tabs import CREATIVE_TAB_API, CREATIVE_TAB_CONSTANTS, CREATIVE_TABS, creative_tab_constants

    if tab not in CREATIVE_TABS or not _has_fabric_api(root):
        return []
    references = (item_id.upper(), "".join(part.capitalize() for part in item_id.split("_")))
    bodies = [body for text in _main_java_sources(root) for body in _tab_registration_bodies(text, creative_tab_constants(tab))]
    if any(reference in body for body in bodies for reference in references):
        return []
    examples = {
        family: str(api["add_to_tab"]).replace("<TAB>", CREATIVE_TAB_CONSTANTS[family][tab]).replace("<ITEM>", item_id.upper())
        for family, api in CREATIVE_TAB_API.items()
    }
    return [_profile_violation(
        code, location,
        f"item {item_id} is not added to the {tab} creative tab; during initialization call, on 1.21.11 (Yarn): "
        f"{examples['yarn']} or on 26.2 (Mojang): {examples['mojang']}",
        observed={"tab": tab, "registrations_found": len(bodies)}, expected=examples,
    )]


def _vertical_a_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Validate the deliberately small Vertical A resource profile."""
    paths = _resource_paths(spec)
    namespace = str(spec.get("namespace", "")).strip()
    block_id = str(spec.get("block_id", "")).strip()
    item_id = str(spec.get("item_id", block_id)).strip()
    recipe_id = str(spec.get("recipe_id", "")).strip()
    asset_spec = any(key in spec for key in ("texture_strategy", "texture_reference", "blockstate", "block_model", "item_model"))
    expected = ({
        "blockstate": f"assets/{namespace}/blockstates/{block_id}.json",
        "block_model": f"assets/{namespace}/models/block/{block_id}.json",
        "item_model": f"assets/{namespace}/models/item/{item_id}.json",
        "recipe": f"data/{namespace}/recipe/{recipe_id}.json",
    } if asset_spec else {"recipe": f"data/{namespace}/recipe/{recipe_id}.json"})
    for key, value in expected.items():
        paths.setdefault(key, value)
    violations: list[ValidationViolation] = []
    parsed_files: dict[str, Any] = {}
    resource_keys = ("blockstate", "block_model", "item_model", "lang", "recipe") if asset_spec else ("recipe",)
    if asset_spec and "item_definition" in paths:
        resource_keys = (*resource_keys, "item_definition")
    for key in resource_keys:
        path = paths.get(key)
        if not path:
            if key in {"blockstate", "block_model", "item_model", "recipe"}:
                violations.append(_profile_violation("VERTICAL_A_PATH_MISSING", key, f"Vertical A path is not declared: {key}"))
            continue
        try:
            relative = _relative_path(path)
            if not relative.startswith("src/main/resources/") and resource_roots:
                physical = resolve_logical_resource_path(
                    ProjectSnapshot(
                        project_root=root,
                        status=ProjectInspectionStatus.READY,
                        resource_roots=resource_roots,
                        target_subproject=root,
                    ),
                    relative,
                )
                candidate = (root / Path(physical)).resolve(strict=False)
            else:
                candidate = (root / Path(relative)).resolve(strict=False)
        except PreBuildValidationError:
            violations.append(_profile_violation("VERTICAL_A_PATH_INVALID", path, f"invalid Vertical A resource path: {path}"))
            continue
        if root not in candidate.parents:
            violations.append(_profile_violation("VERTICAL_A_PATH_INVALID", path, f"Vertical A resource escapes workspace: {path}"))
            continue
        if not candidate.is_file():
            violations.append(_profile_violation("RESOURCE_MISSING", path, f"required Vertical A resource is missing: {path}", observed={"path": path, "present": False}))
            continue
        try:
            parsed_files[key] = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            violations.append(_profile_violation("RESOURCE_INVALID_JSON", path, f"required Vertical A JSON is invalid: {path}"))

    blockstate = parsed_files.get("blockstate")
    if blockstate is not None:
        model_path = paths["block_model"].removeprefix("src/main/resources/").removesuffix(".json")
        model_parts = model_path.split("/")
        expected_model = f"{model_parts[1]}:block/{model_parts[-1]}" if len(model_parts) >= 4 and model_parts[0] == "assets" else model_path
        variants = blockstate.get("variants") if isinstance(blockstate, Mapping) else None
        models = [value.get("model") for value in variants.values() if isinstance(value, Mapping) and isinstance(value.get("model"), str)] if isinstance(variants, Mapping) else []
        if not isinstance(blockstate, Mapping) or not isinstance(variants, Mapping) or not models or not any(model == expected_model for model in models):
            violations.append(_profile_violation("VERTICAL_A_BLOCKSTATE_INVALID", paths["blockstate"], "blockstate must contain variants referencing the expected block model", observed=blockstate, expected=expected_model))

    block_model = parsed_files.get("block_model")
    if block_model is not None:
        parent = block_model.get("parent") if isinstance(block_model, Mapping) else None
        if not isinstance(block_model, Mapping) or not isinstance(parent, str) or not parent.strip():
            violations.append(_profile_violation("VERTICAL_A_BLOCK_MODEL_INVALID", paths["block_model"], "block model must declare a parent", observed=block_model, expected="parent"))

    item_model = parsed_files.get("item_model")
    if item_model is not None:
        parent = item_model.get("parent") if isinstance(item_model, Mapping) else None
        expected_parent = f"{namespace}:block/{block_id}"
        if not isinstance(item_model, Mapping) or not isinstance(parent, str) or parent not in {expected_parent, "minecraft:item/generated"}:
            violations.append(_profile_violation("VERTICAL_A_ITEM_MODEL_INVALID", paths["item_model"], "item model must reference the block model or item/generated", observed=item_model, expected=expected_parent))

    if parsed_files.get("item_definition") is not None:
        violations.extend(_item_definition_violations(paths["item_definition"], parsed_files["item_definition"], namespace, item_id, "VERTICAL_A_ITEM_DEFINITION_INVALID"))

    strategy = str(spec.get("texture_strategy", "REUSE")).upper()
    texture_reference = spec.get("texture_reference")
    if asset_spec:
        if strategy not in {"REUSE", "DERIVE"}:
            violations.append(_profile_violation("VERTICAL_A_TEXTURE_STRATEGY_UNSUPPORTED", "texture-reference", "GENERATE is not implemented for Vertical A", observed=strategy, expected=("REUSE", "DERIVE")))
        elif not isinstance(texture_reference, str) or ":" not in texture_reference or texture_reference.startswith(":") or texture_reference.endswith(":"):
            violations.append(_profile_violation("VERTICAL_A_TEXTURE_REFERENCE_INVALID", "texture-reference", "texture reference must be a namespace:path identifier", observed=texture_reference, expected="namespace:path"))
        elif strategy == "REUSE" and spec.get("texture_path"):
            violations.append(_profile_violation("VERTICAL_A_TEXTURE_REFERENCE_INVALID", "texture-reference", "REUSE must not require an owned texture file", observed=spec.get("texture_path"), expected=None))

    lang = parsed_files.get("lang")
    lang_key = spec.get("lang_key")
    if lang_key is not None and lang is not None:
        if not isinstance(lang, Mapping) or lang_key not in lang:
            violations.append(_profile_violation("VERTICAL_A_LANG_KEY_MISSING", paths["lang"], f"language key is missing: {lang_key}", observed=lang_key, expected=lang_key))
        elif "lang_value" in spec and lang[lang_key] != spec["lang_value"]:
            violations.append(_profile_violation("VERTICAL_A_LANG_VALUE_MISMATCH", paths["lang"], f"language value does not match: {lang_key}", observed=lang[lang_key], expected=spec["lang_value"]))

    recipe = parsed_files.get("recipe")
    if recipe is not None:
        recipe_type = spec.get("recipe_type")
        result_id = f"{namespace}:{item_id}"
        actual_result = recipe.get("result", {}).get("id", recipe.get("result", {}).get("item")) if isinstance(recipe, Mapping) and isinstance(recipe.get("result"), Mapping) else None
        if not isinstance(recipe, Mapping) or (recipe_type is not None and recipe.get("type") != recipe_type):
            violations.append(_profile_violation("VERTICAL_A_RECIPE_INVALID", paths["recipe"], "recipe type does not match the Vertical A contract", observed=recipe, expected=recipe_type))
        ingredients = spec.get("ingredients")
        actual_ingredients = recipe.get("key", recipe.get("ingredients")) if isinstance(recipe, Mapping) else None
        if ingredients is not None and actual_ingredients != ingredients:
            violations.append(_profile_violation("VERTICAL_A_RECIPE_INGREDIENT_MISMATCH", paths["recipe"], "recipe ingredients do not match the Vertical A contract", observed=actual_ingredients, expected=ingredients))
        if actual_result != result_id:
            violations.append(_profile_violation("VERTICAL_A_RECIPE_RESULT_MISMATCH", paths["recipe"], "recipe result does not match the BlockItem", observed=actual_result, expected=result_id))
        if "result_count" in spec and (not isinstance(recipe.get("result"), Mapping) or recipe["result"].get("count") != spec["result_count"]):
            violations.append(_profile_violation("VERTICAL_A_RECIPE_COUNT_MISMATCH", paths["recipe"], "recipe result count does not match the contract", observed=recipe.get("result") if isinstance(recipe, Mapping) else None, expected=spec["result_count"]))
    owned_texture = spec.get("texture_path") if asset_spec and strategy != "REUSE" else None
    if owned_texture:
        texture_candidate = (root / Path(_relative_path(owned_texture))).resolve(strict=False)
        if not texture_candidate.is_file():
            violations.append(_profile_violation("RESOURCE_MISSING", owned_texture, f"owned texture is missing: {owned_texture}"))
    return violations


def _vertical_b_candidate(root: Path, path: Any, resource_roots: tuple[Path, ...]) -> tuple[str, Path] | None:
    relative = _relative_path(path)
    resolver = SecurePathResolver(root)
    if relative.startswith("src/main/resources/") or relative.startswith("src/main/java/"):
        return relative, resolver.resolve_relative(relative)
    if resource_roots:
        logical = resolve_logical_resource_path(
            ProjectSnapshot(
                project_root=root,
                status=ProjectInspectionStatus.READY,
                resource_roots=resource_roots,
                target_subproject=root,
            ),
            relative,
        )
        return relative, resolver.resolve_relative(logical)
    return relative, resolver.resolve_relative(relative)


_JAVA_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)


def _vertical_c_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Validate that the item source declares the expected equipment semantics."""
    # Imported lazily: pd_agent.fabric imports this validation package.
    from pd_agent.fabric.equipment import EQUIPMENT_API_PROFILES

    family = spec.get("family")
    profile = EQUIPMENT_API_PROFILES.get(str(spec.get("api_profile")))
    variant = spec.get("slot") if family == "armor" else spec.get("subtype")
    source_path = spec.get("source_path")
    if family not in {"tool", "weapon", "armor"} or profile is None or not isinstance(variant, str) or not source_path:
        return [_profile_violation("VERTICAL_C_SPEC_INVALID", "vertical_c_equipment_v1", "Vertical C requires family, variant, api_profile and source_path", observed=dict(spec))]
    try:
        info = _vertical_b_candidate(root, source_path, resource_roots)
        assert info is not None
        relative, source = info
    except Exception as exc:
        return [_profile_violation("VERTICAL_C_PATH_INVALID", str(source_path), f"equipment source path is unsafe: {exc}")]
    if not source.is_file():
        return [_profile_violation("VERTICAL_C_SOURCE_MISSING", relative, "equipment item source is missing", observed={"path": relative, "present": False})]
    code = _JAVA_COMMENTS.sub("", source.read_text(encoding="utf-8"))
    violations: list[ValidationViolation] = []
    call = profile.family_call(str(family), variant)
    if call not in code:
        violations.append(_profile_violation("VERTICAL_C_EQUIPMENT_CALL_MISSING", relative, f"{family} item must be configured with {profile.settings_class}{call}...)", observed=code[:500], expected=call))
    material = str(spec.get("material"))
    constant = profile.armor_material_constant(material) if family == "armor" else profile.tool_material_constant(material)
    look = spec.get("equipment_asset") if family == "armor" else None
    if isinstance(look, Mapping) and isinstance(look.get("asset_id"), str) and ":" in look["asset_id"]:
        # The custom material may live in a shared class; the vanilla base is checked there.
        violations.extend(_armor_look_violations(root, look, material, profile, relative, resource_roots))
    elif not re.search(re.escape(constant) + r"\b", code):
        violations.append(_profile_violation("VERTICAL_C_MATERIAL_MISMATCH", relative, f"{family} item must use the vanilla material {constant}", observed=code[:500], expected=constant))
    if family == "armor":
        slot_constant = profile.armor_slot_constant(variant)
        if not re.search(re.escape(slot_constant) + r"\b", code):
            violations.append(_profile_violation("VERTICAL_C_SLOT_MISMATCH", relative, f"armor item must use the slot {slot_constant}", observed=code[:500], expected=slot_constant))
    for other in EQUIPMENT_API_PROFILES.values():
        if other.api_profile == profile.api_profile:
            continue
        foreign = [other.settings_class] + ([f".{other.armor_method}("] if family == "armor" else [])
        used = [name for name in foreign if name in code]
        if used:
            violations.append(_profile_violation("VERTICAL_C_API_PROFILE_MISMATCH", relative, f"source uses {other.api_profile} API names on a {profile.api_profile} platform", observed=used, expected=profile.settings_class))
    return violations


def _armor_look_violations(
    root: Path, look: Mapping[str, Any], material: str, profile: Any, relative: str, resource_roots: tuple[Path, ...]
) -> list[ValidationViolation]:
    """A tinted armor piece needs its own material (vanilla values, own asset) and the equipment asset JSON."""
    asset_id = str(look["asset_id"])
    asset = asset_id.split(":", 1)[1]
    violations: list[ValidationViolation] = []
    sources = "\n".join(_JAVA_COMMENTS.sub("", text) for text in _main_java_sources(root))
    base = profile.armor_material_constant(material)
    needed = ("new ArmorMaterial(", base, profile.equipment_asset_registry, f'"{asset}"')
    if not all(re.search(re.escape(name) + (r"\b" if name[-1].isalnum() else ""), sources) for name in needed):
        violations.append(_profile_violation(
            "VERTICAL_C_EQUIPMENT_ASSET_MISSING", relative,
            f"tinted armor must use its own material with every {base} value and the equipment asset {asset_id}: "
            + profile.custom_armor_material(material, asset_id)
            + f" and configure the item with {asset.upper()}_MATERIAL",
            observed=[name for name in needed if name not in sources], expected=list(needed),
        ))
    expected_json = {"layers": {layer: [{"texture": asset_id}] for layer in ("humanoid", "humanoid_leggings")}}
    asset_relative, text = _vertical_d_read(root, look.get("asset_path"), resource_roots)
    try:
        layers = json.loads(text).get("layers") if text is not None else None
    except (json.JSONDecodeError, AttributeError):
        layers = None
    valid = isinstance(layers, Mapping) and all(
        isinstance(layers.get(layer), list)
        and any(isinstance(entry, Mapping) and entry.get("texture") == asset_id for entry in layers[layer])
        for layer in ("humanoid", "humanoid_leggings")
    )
    if not valid:
        violations.append(_profile_violation(
            "VERTICAL_C_EQUIPMENT_ASSET_INVALID", asset_relative,
            f"equipment asset must exist at {asset_relative} as {json.dumps(expected_json)}; PD Agent already wrote its worn textures",
            observed=layers, expected=expected_json,
        ))
    return violations


def _vertical_e_block_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Validate one Vertical E ore or storage block and its resources."""
    # Imported lazily: pd_agent.fabric imports this validation package.
    from pd_agent.fabric.material_blocks import MATERIAL_BLOCK_API_PROFILES

    namespace = str(spec.get("namespace") or "")
    block_id = str(spec.get("block_id") or "")
    role = spec.get("role")
    vanilla = str(spec.get("vanilla_block") or "")
    profile = MATERIAL_BLOCK_API_PROFILES.get(str(spec.get("api_profile")))
    if not namespace or not block_id or role not in {"ore", "storage", "plain"} or not vanilla or profile is None or not spec.get("source_path"):
        return [_profile_violation("VERTICAL_E_SPEC_INVALID", "vertical_e_block_v1", "Vertical E requires namespace, block_id, role, vanilla_block, api_profile and source_path", observed=dict(spec))]
    snippet = profile.snippet(str(role), namespace, block_id, vanilla)
    violations: list[ValidationViolation] = []
    relative, text = _vertical_d_read(root, spec["source_path"], resource_roots)
    if text is None:
        violations.append(_profile_violation("VERTICAL_E_SOURCE_MISSING", relative, f"block source is missing; register the block and its BlockItem there: {snippet}", observed={"path": relative, "present": False}))
    else:
        code = _JAVA_COMMENTS.sub("", text)
        block_class = "ExperienceDroppingBlock" if profile.api_profile.startswith("yarn") else "DropExperienceBlock"
        shallow, full = ("copyShallow", "Settings.copy(") if profile.api_profile.startswith("yarn") else ("ofLegacyCopy", "ofFullCopy")
        needed = [f'"{namespace}"', f'"{block_id}"', f"Blocks.{vanilla.upper()}", shallow, "BlockItem"]
        if role == "ore":
            needed.append(block_class)
        missing = [name for name in needed if name not in code]
        if missing:
            violations.append(_profile_violation("VERTICAL_E_REGISTRATION_MISSING", relative, f"register the block and its BlockItem as: {snippet}", observed=missing, expected=needed))
        if full in code:
            violations.append(_profile_violation("VERTICAL_E_FULL_COPY", relative, f"{full} also copies the vanilla loot table and name; use {shallow}", observed=full, expected=shallow))
    if spec.get("creative_tab") is not None:
        violations.extend(_creative_tab_violations(root, spec.get("creative_tab"), block_id, "VERTICAL_E_CREATIVE_TAB_MISSING", relative))

    paths = _resource_paths(spec)
    block_model = f"{namespace}:block/{block_id}"
    texture = str(spec.get("texture_reference") or "")
    expected = {
        "blockstate": {"variants": {"": {"model": block_model}}},
        "block_model": {"parent": "minecraft:block/cube_all", "textures": {"all": texture}},
        "item_definition": {"model": {"type": "minecraft:model", "model": block_model}},
    }
    for key, example in expected.items():
        path_relative, content, error = _vertical_d_json(root, paths.get(key), resource_roots)
        if key == "blockstate":
            variants = content.get("variants") if isinstance(content, Mapping) else None
            valid = isinstance(variants, Mapping) and any(isinstance(value, Mapping) and value.get("model") == block_model for value in variants.values())
        elif key == "block_model":
            textures = content.get("textures") if isinstance(content, Mapping) else None
            valid = isinstance(textures, Mapping) and texture in textures.values()
        else:
            model = content.get("model") if isinstance(content, Mapping) else None
            valid = isinstance(model, Mapping) and model.get("model") == block_model
        if error or not valid:
            violations.append(_profile_violation(f"VERTICAL_E_{key.upper()}_INVALID", path_relative, f"{key} must exist as {json.dumps(example)}", observed=content, expected=example))
    lang_relative, lang, _ = _vertical_d_json(root, paths.get("lang"), resource_roots)
    lang_key = f"block.{namespace}.{block_id}"
    if not isinstance(lang, Mapping) or lang_key not in lang:
        violations.append(_profile_violation("VERTICAL_E_LANG_ENTRY_MISSING", lang_relative, f"language entry {lang_key} is missing", observed=lang if isinstance(lang, Mapping) else None, expected={lang_key: spec.get("display_name")}))
    texture_path = spec.get("texture_path")
    if str(spec.get("texture_strategy", "")).upper() == "DERIVE" and isinstance(texture_path, str):
        if not (root / texture_path).is_file():
            violations.append(_profile_violation("VERTICAL_E_TEXTURE_MISSING", texture_path, "the derived block texture PD Agent writes is missing"))
    data_files = spec.get("data_files")
    if isinstance(data_files, list):
        for path in data_files:
            if not (root / str(path)).is_file():
                violations.append(_profile_violation("VERTICAL_E_DATA_MISSING", str(path), "a data file PD Agent writes for this block is missing; do not delete or move it"))
    return violations


def _mentions(code: str, name: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", code) is not None


def _foreign_name_violations(code: str, relative: str, profile: Any) -> list[ValidationViolation]:
    found = [name for name in profile.foreign_names if _mentions(code, name)]
    if not found:
        return []
    return [_profile_violation(
        "VERTICAL_G_WRONG_MAPPINGS", relative,
        f"{', '.join(found)} belong to the other Minecraft mappings; this project uses {profile.api_profile}",
        observed=found,
    )]


def _vertical_g_behavior_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Each declared behavior has its hook override and the call that performs it."""
    # Imported lazily: pd_agent.fabric imports this validation package.
    from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES

    profile = BEHAVIOR_API_PROFILES.get(str(spec.get("api_profile")))
    owner = spec.get("owner")
    behaviors = spec.get("behaviors")
    source_path = spec.get("source_path")
    if profile is None or owner not in {"item", "block"} or not isinstance(behaviors, (list, tuple)) or not source_path:
        return [_profile_violation("VERTICAL_G_SPEC_INVALID", "vertical_g_behavior_v1", "Vertical G requires owner, behaviors, api_profile and source_path", observed=dict(spec))]
    if not behaviors:
        return []
    relative, text = _vertical_d_read(root, source_path, resource_roots)
    class_name = Path(str(source_path)).stem
    base = "Item" if owner == "item" else "Block"
    if text is None:
        return [_profile_violation("VERTICAL_G_SOURCE_MISSING", relative, f"create {class_name} extending the vanilla {base} class with the behavior hooks", observed={"path": relative, "present": False})]
    code = _JAVA_COMMENTS.sub("", text)
    violations: list[ValidationViolation] = []
    cooldown = spec.get("use_cooldown_seconds")
    has_cooldown = isinstance(cooldown, (int, float)) and not isinstance(cooldown, bool)
    for trigger in dict.fromkeys(str(item.get("trigger")) for item in behaviors if isinstance(item, Mapping)):
        hook = profile.hooks.get((str(owner), trigger))
        if hook is None:
            continue
        if not re.search(rf"(?:public|protected)\s+[\w.<>\[\]]+\s+{hook}\s*\(", code):
            violations.append(_profile_violation(
                "VERTICAL_G_HOOK_MISSING", relative,
                f"override {hook}(...) of the vanilla {base} class in {class_name} for {trigger}:\n"
                + profile.render_hook(str(owner), trigger, [item for item in behaviors if isinstance(item, Mapping)], float(cooldown) if has_cooldown else None),
                observed={"trigger": trigger}, expected=hook,
            ))
        elif trigger == "on_eat" and not re.search(rf"\bsuper\s*\.\s*{hook}\s*\(", code):
            violations.append(_profile_violation(
                "VERTICAL_G_HOOK_MISSING", relative,
                f"{hook}(...) must return super.{hook}(...) so the food is still eaten",
                observed={"trigger": trigger}, expected=f"super.{hook}(",
            ))
    for item in behaviors:
        if not isinstance(item, Mapping):
            continue
        action = str(item.get("action"))
        needed = [profile.action_calls[action]] if action in profile.action_calls else []
        if action == "apply_effect":
            needed += [profile.effect_instance, profile.effect_constant(str(item.get("effect")))]
        missing = [name for name in needed if not _mentions(code, name)]
        if missing:
            violations.append(_profile_violation(
                "VERTICAL_G_ACTION_MISSING", relative,
                f"{action} on {item.get('trigger')} needs {', '.join(missing)} in {class_name}",
                observed=missing, expected=dict(item),
            ))
        if item.get("trigger") == "on_hit" and float(item.get("chance", 1.0)) < 1.0 and not _mentions(code, "getRandom"):
            violations.append(_profile_violation(
                "VERTICAL_G_CHANCE_MISSING", relative,
                f"{action} happens with chance {item.get('chance')}; roll it with the world or entity getRandom()",
                expected=item.get("chance"),
            ))
    if owner == "item" and has_cooldown and not _mentions(code, profile.cooldown_call):
        violations.append(_profile_violation(
            "VERTICAL_G_COOLDOWN_MISSING", relative,
            f"using the item starts a {spec.get('use_cooldown_seconds')} s cooldown through {profile.cooldown_call}()",
            expected=spec.get("use_cooldown_seconds"),
        ))
    sources = "\n".join(_JAVA_COMMENTS.sub("", source) for source in _main_java_sources(root))
    if not re.search(rf"\bnew\s+{re.escape(class_name)}\s*\(", sources):
        violations.append(_profile_violation(
            "VERTICAL_G_CLASS_NOT_USED", relative,
            f"register the {owner} as new {class_name}(...) so its behaviors run",
            expected=f"new {class_name}(",
        ))
    violations.extend(_foreign_name_violations(code, relative, profile))
    return violations


def _vertical_g_food_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """The food item copies its vanilla model's food and consumable components."""
    from pd_agent.fabric.behaviors import BEHAVIOR_API_PROFILES

    profile = BEHAVIOR_API_PROFILES.get(str(spec.get("api_profile")))
    model = spec.get("model")
    source_path = spec.get("source_path")
    if profile is None or not isinstance(model, str) or not source_path:
        return [_profile_violation("VERTICAL_G_SPEC_INVALID", "vertical_g_food_v1", "Vertical G food requires model, api_profile and source_path", observed=dict(spec))]
    relative, text = _vertical_d_read(root, source_path, resource_roots)
    call = profile.food_call(model)
    if text is None:
        return [_profile_violation("VERTICAL_G_SOURCE_MISSING", relative, f"register the food item there with {call} in its settings", observed={"path": relative, "present": False})]
    code = re.sub(r"\s+", "", _JAVA_COMMENTS.sub("", text))
    violations: list[ValidationViolation] = []
    if call.replace(" ", "") not in code:
        violations.append(_profile_violation(
            "VERTICAL_G_FOOD_MISSING", relative,
            f"the item settings must copy the vanilla food exactly: {call}",
            expected=call,
        ))
    violations.extend(_foreign_name_violations(_JAVA_COMMENTS.sub("", text), relative, profile))
    return violations


def _vertical_e_data_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Each placed feature is added to the model's biomes; PD Agent's data files stay in place."""
    # Imported lazily: pd_agent.fabric imports this validation package.
    from pd_agent.fabric.material_world import MATERIAL_WORLD_API_PROFILES

    namespace = str(spec.get("namespace") or "")
    profile = MATERIAL_WORLD_API_PROFILES.get(str(spec.get("api_profile")))
    features = spec.get("placed_features")
    biomes = spec.get("biomes")
    if not namespace or profile is None or not isinstance(features, list) or not features or biomes not in profile.selectors or not spec.get("source_path"):
        return [_profile_violation("VERTICAL_E_SPEC_INVALID", "vertical_e_data_v1", "Vertical E material data requires namespace, api_profile, biomes, placed_features and source_path", observed=dict(spec))]
    violations: list[ValidationViolation] = []
    if not _has_fabric_api(root):
        violations.append(_profile_violation("VERTICAL_E_FABRIC_API_MISSING", "build.gradle", "ore world generation needs the Fabric API dependency in the build script", expected="net.fabricmc.fabric-api:fabric-api"))
    snippets = [profile.snippet(namespace, str(feature), str(biomes)) for feature in features]
    relative, text = _vertical_d_read(root, spec["source_path"], resource_roots)
    if text is None:
        violations.append(_profile_violation("VERTICAL_E_WORLDGEN_SOURCE_MISSING", relative, "world generation source is missing; in a static register() called from onInitialize add: " + " ".join(snippets), observed={"path": relative, "present": False}))
    else:
        code = _JAVA_COMMENTS.sub("", text)
        step = "UNDERGROUND_ORES"
        selector = profile.selectors[str(biomes)]
        missing = [str(feature) for feature in features if f'"{feature}"' not in code]
        if "BiomeModifications.addFeature" not in code or step not in code or selector not in code or missing:
            violations.append(_profile_violation(
                "VERTICAL_E_WORLDGEN_MISSING", relative,
                "add every placed feature of the model to its biomes: " + " ".join(snippets),
                observed={"missing_features": missing}, expected=snippets,
            ))
    absent = [str(path) for path in spec.get("data_files") or () if not (root / str(path)).is_file()]
    if absent:
        violations.append(_profile_violation(
            "VERTICAL_E_DATA_MISSING", absent[0],
            "PD Agent wrote these data files from the vanilla model; restore them and never delete or edit them: " + ", ".join(absent),
            observed=absent,
        ))
    return violations


def _vertical_d_read(root: Path, path: Any, resource_roots: tuple[Path, ...]) -> tuple[str, str | None]:
    """Return (relative path, text or None when missing/unsafe)."""
    try:
        info = _vertical_b_candidate(root, path, resource_roots)
        assert info is not None
        relative, candidate = info
    except Exception:
        return str(path), None
    if not candidate.is_file():
        return relative, None
    try:
        return relative, candidate.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return relative, None


def _vertical_d_json(root: Path, path: Any, resource_roots: tuple[Path, ...]) -> tuple[str, Any, str | None]:
    """Return (relative path, parsed JSON, error code suffix or None)."""
    relative, text = _vertical_d_read(root, path, resource_roots)
    if text is None:
        return relative, None, "MISSING"
    try:
        return relative, json.loads(text), None
    except json.JSONDecodeError:
        return relative, None, "INVALID_JSON"


def _json_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [text for item in value.values() for text in _json_strings(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in _json_strings(item)]
    return []


def _loot_item_names(value: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(value, Mapping):
        if value.get("type") in {"minecraft:item", "item"} and isinstance(value.get("name"), str):
            names.add(value["name"])
        for item in value.values():
            names |= _loot_item_names(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            names |= _loot_item_names(item)
    return names


def _vertical_d_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Validate one basic mob: source, client renderer, entrypoint and resources."""
    # Imported lazily: pd_agent.fabric imports this validation package.
    from pd_agent.fabric.entities import ENTITY_API_PROFILES

    profile = ENTITY_API_PROFILES.get(str(spec.get("api_profile")))
    base = spec.get("base")
    namespace = str(spec.get("namespace", "")).strip()
    entity_id = str(spec.get("entity_id", "")).strip()
    source_path = spec.get("source_path")
    client_path = spec.get("client_source_path")
    if profile is None or base not in profile.bases or not namespace or not entity_id or not source_path or not client_path:
        return [_profile_violation("VERTICAL_D_SPEC_INVALID", "vertical_d_entity_v1", "Vertical D requires base, api_profile, namespace, entity_id and both source paths", observed=dict(spec))]
    base_api = profile.bases[base]
    violations: list[ValidationViolation] = []

    build_texts = [
        (root / name).read_text(encoding="utf-8", errors="replace")
        for name in ("build.gradle", "build.gradle.kts")
        if (root / name).is_file()
    ]
    if not any("fabric-api" in text or "fabric_api" in text for text in build_texts):
        violations.append(_profile_violation("VERTICAL_D_FABRIC_API_MISSING", "build.gradle", "custom entities need the Fabric API dependency in the build script", expected="net.fabricmc.fabric-api:fabric-api"))

    relative, text = _vertical_d_read(root, source_path, resource_roots)
    if text is None:
        violations.append(_profile_violation("VERTICAL_D_SOURCE_MISSING", relative, "entity source is missing", observed={"path": relative, "present": False}))
        code = ""
    else:
        code = _JAVA_COMMENTS.sub("", text)
        if not re.search(r"extends\s+" + re.escape(base_api.base_class) + r"\b", code):
            violations.append(_profile_violation("VERTICAL_D_BASE_MISMATCH", relative, f"entity class must extend the vanilla {base_api.base_class}", observed=code[:500], expected=f"extends {base_api.base_class}"))
        if profile.builder_call not in code:
            violations.append(_profile_violation("VERTICAL_D_ENTITY_TYPE_MISSING", relative, f"entity type must be built with {profile.builder_call}...)", observed=code[:500], expected=profile.builder_call))
        namespaced = f"{namespace}:{entity_id}"
        if not (namespaced in code or (namespace in code and f'"{entity_id}"' in code)) or "Registry.register" not in code:
            violations.append(_profile_violation("VERTICAL_D_REGISTRATION_MISSING", relative, "entity source must register the entity type under its namespaced id", observed=code[:500], expected=namespaced))
        if "FabricDefaultAttributeRegistry.register" not in code or base_api.attributes_call not in code:
            violations.append(_profile_violation("VERTICAL_D_ATTRIBUTES_MISSING", relative, f"entity attributes must be registered with FabricDefaultAttributeRegistry.register from {base_api.attributes_call}", observed=code[:500], expected=base_api.attributes_call))
        attributes = spec.get("attributes")
        for name in attributes if isinstance(attributes, Mapping) else ():
            constant = profile.attribute_constant(str(name))
            if not re.search(re.escape(constant) + r"\b", code):
                violations.append(_profile_violation("VERTICAL_D_ATTRIBUTE_MISSING", relative, f"declared attribute is not set: {constant}", observed=code[:500], expected=constant))
        egg_id = spec.get("spawn_egg_item_id")
        if isinstance(egg_id, str) and egg_id and (profile.spawn_egg_call not in code or f'"{egg_id}"' not in code and f"{namespace}:{egg_id}" not in code):
            violations.append(_profile_violation("VERTICAL_D_SPAWN_EGG_MISSING", relative, f"spawn egg item {egg_id} must be registered with {profile.settings_class}(){profile.spawn_egg_call}type)", observed=code[:500], expected=profile.spawn_egg_call))
        spawn = spec.get("natural_spawn")
        if isinstance(spawn, Mapping) and spawn:
            weight = spawn.get("weight")
            if "BiomeModifications.addSpawn" not in code or not re.search(r"\b" + re.escape(str(weight)) + r"\b", code):
                violations.append(_profile_violation("VERTICAL_D_NATURAL_SPAWN_MISSING", relative, f"natural spawn must use BiomeModifications.addSpawn with weight {weight}", observed=code[:500], expected="BiomeModifications.addSpawn"))

    relative_client, client_text = _vertical_d_read(root, client_path, resource_roots)
    if client_text is None:
        violations.append(_profile_violation("VERTICAL_D_CLIENT_SOURCE_MISSING", relative_client, "client entrypoint source is missing", observed={"path": relative_client, "present": False}))
        client_code = ""
    else:
        client_code = _JAVA_COMMENTS.sub("", client_text)
        if not re.search(r"implements\s+[\w.,\s]*\bClientModInitializer\b", client_code):
            violations.append(_profile_violation("VERTICAL_D_CLIENT_ENTRYPOINT_MISSING", relative_client, "client source must implement ClientModInitializer", observed=client_code[:500], expected="ClientModInitializer"))
        if profile.renderer_registry_call not in client_code or base_api.renderer_class not in client_code:
            violations.append(_profile_violation("VERTICAL_D_RENDERER_MISSING", relative_client, f"client must register the vanilla {base_api.renderer_class} with {profile.renderer_registry_call}...)", observed=client_code[:500], expected=base_api.renderer_class))
        if isinstance(spec.get("tint"), str) and spec.get("tint"):
            texture_file = f"textures/entity/{entity_id}.png"
            if profile.texture_method not in client_code or texture_file not in client_code:
                violations.append(_profile_violation("VERTICAL_D_TEXTURE_NOT_USED", relative_client, f"renderer must override {profile.texture_method} to return {namespace}:{texture_file}", observed=client_code[:500], expected=texture_file))

    foreign = [
        name for other in ENTITY_API_PROFILES.values() if other.api_profile != profile.api_profile
        for name in (other.builder_call, other.spawn_group_class, other.attributes_class)
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + (r"\b" if name[-1].isalnum() else ""), code + "\n" + client_code)
    ]
    if foreign:
        violations.append(_profile_violation("VERTICAL_D_API_PROFILE_MISMATCH", relative, f"source uses {', '.join(foreign)} which belong to another platform; use the {profile.api_profile} names", observed=foreign, expected=profile.builder_call))

    client_class = _relative_path(client_path).removeprefix("src/main/java/").removesuffix(".java").replace("/", ".")
    manifest_relative, manifest, error = _vertical_d_json(root, "src/main/resources/fabric.mod.json", resource_roots)
    entrypoints = manifest.get("entrypoints") if isinstance(manifest, Mapping) else None
    client_entries = entrypoints.get("client") if isinstance(entrypoints, Mapping) else None
    if error or client_class not in _json_strings(client_entries):
        violations.append(_profile_violation("VERTICAL_D_CLIENT_ENTRYPOINT_MISSING", manifest_relative, f"fabric.mod.json must list {client_class} as a client entrypoint", observed=client_entries, expected=client_class))

    lang_relative, lang, error = _vertical_d_json(root, f"src/main/resources/assets/{namespace}/lang/en_us.json", resource_roots)
    lang_keys = [f"entity.{namespace}.{entity_id}"]
    if isinstance(spec.get("spawn_egg_item_id"), str) and spec.get("spawn_egg_item_id"):
        lang_keys.append(f"item.{namespace}.{spec['spawn_egg_item_id']}")
    missing_keys = [key for key in lang_keys if not isinstance(lang, Mapping) or key not in lang]
    if missing_keys:
        violations.append(_profile_violation("VERTICAL_D_LANG_ENTRY_MISSING", lang_relative, "entity language entries are missing: " + ", ".join(missing_keys), observed=lang if isinstance(lang, Mapping) else None, expected=missing_keys))
    if isinstance(spec.get("spawn_egg_item_id"), str) and spec.get("spawn_egg_item_id"):
        violations.extend(_creative_tab_violations(root, "spawn_eggs", str(spec["spawn_egg_item_id"]).split(":")[-1], "VERTICAL_D_CREATIVE_TAB_MISSING", str(spec.get("source_path"))))

    drops = spec.get("drops")
    if isinstance(drops, list) and drops:
        loot_path = spec.get("loot_table_path") or f"src/main/resources/data/{namespace}/loot_table/entities/{entity_id}.json"
        loot_relative, loot, error = _vertical_d_json(root, loot_path, resource_roots)
        if error:
            violations.append(_profile_violation(f"VERTICAL_D_LOOT_TABLE_{error}", loot_relative, f"entity loot table is {error.lower().replace('_', ' ')}: {loot_relative}"))
        elif not isinstance(loot, Mapping) or loot.get("type") != "minecraft:entity" or not isinstance(loot.get("pools"), list):
            violations.append(_profile_violation("VERTICAL_D_LOOT_TABLE_INVALID", loot_relative, "entity loot table needs type minecraft:entity and a pools list", observed=loot, expected={"type": "minecraft:entity", "pools": "[...]"}))
        else:
            expected_items = {str(drop.get("item_id")) for drop in drops if isinstance(drop, Mapping)}
            missing_items = sorted(expected_items - _loot_item_names(loot))
            if missing_items:
                violations.append(_profile_violation("VERTICAL_D_LOOT_TABLE_MISMATCH", loot_relative, "loot table lacks item entries for the declared drops: " + ", ".join(missing_items), observed=sorted(_loot_item_names(loot)), expected=sorted(expected_items)))

    egg = spec.get("spawn_egg_texture")
    egg_id = spec.get("spawn_egg_item_id")
    if isinstance(egg, Mapping) and isinstance(egg_id, str) and egg_id:
        model_relative, model, error = _vertical_d_json(root, egg.get("item_model_path"), resource_roots)
        reference = egg.get("texture_reference")
        textures = model.get("textures") if isinstance(model, Mapping) else None
        if error or not isinstance(textures, Mapping) or reference not in textures.values():
            violations.append(_profile_violation("VERTICAL_D_SPAWN_EGG_MODEL_INVALID", model_relative, f"spawn egg item model must exist and use the texture {reference}", observed=model, expected={"parent": "minecraft:item/generated", "textures": {"layer0": reference}}))
        definition_relative, definition, error = _vertical_d_json(root, egg.get("item_definition_path"), resource_roots)
        model_id = f"{namespace}:item/{egg_id}"
        if error or model_id not in _json_strings(definition):
            violations.append(_profile_violation("VERTICAL_D_SPAWN_EGG_DEFINITION_INVALID", definition_relative, f"spawn egg item definition must point to the model {model_id}", observed=definition, expected={"model": {"type": "minecraft:model", "model": model_id}}))
    return violations


def _namespaced_id(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.count(":") == 1 and all(value.split(":"))


def _vertical_b_violations(root: Path, spec: Mapping[str, Any], resource_roots: tuple[Path, ...] = ()) -> list[ValidationViolation]:
    """Validate the bounded standalone-item and recipe resource profile."""
    namespace = str(spec.get("namespace", "")).strip()
    item_id = str(spec.get("item_id", "")).strip()
    if not namespace or not item_id:
        return [_profile_violation("VERTICAL_B_ID_INVALID", "vertical_b_resources_v1", "Vertical B requires namespace and item_id")]
    paths = _resource_paths(spec)
    violations: list[ValidationViolation] = []
    parsed: dict[str, Any] = {}
    source_path = spec.get("source_path")
    if source_path:
        try:
            source_info = _vertical_b_candidate(root, source_path, resource_roots)
            assert source_info is not None
            source_relative, source = source_info
            source_text = source.read_text(encoding="utf-8") if source.is_file() else ""
        except Exception as exc:
            source_relative, source, source_text = str(source_path), None, ""
            violations.append(_profile_violation("VERTICAL_B_PATH_INVALID", str(source_path), f"standalone item source path is unsafe: {exc}"))
        if source is not None and not source.is_file():
            violations.append(_profile_violation("VERTICAL_B_ITEM_SOURCE_MISSING", source_relative, "standalone item source is missing", observed={"path": source_relative, "present": False}))
        elif source is not None:
            namespaced = f"{namespace}:{item_id}"
            has_id = namespaced in source_text or (namespace in source_text and item_id in source_text)
            has_registration = bool(re.search(r"Registry\.register|registerItem|ITEM", source_text))
            has_constructor = "new Item" in source_text or "Item.Settings" in source_text
            if not has_id or not has_registration:
                violations.append(_profile_violation("VERTICAL_B_ITEM_REGISTRATION_MISSING", source_relative, "standalone item source must register the expected namespaced item", observed=source_text[:500], expected=namespaced))
            if not has_constructor:
                violations.append(_profile_violation("VERTICAL_B_ITEM_SETTINGS_MISSING", source_relative, "standalone item source must declare bounded Item.Settings or Item construction", observed=source_text[:500], expected="Item.Settings"))
            settings = spec.get("settings")
            if isinstance(settings, Mapping):
                for key, value in settings.items():
                    if str(value) not in source_text and str(key) not in source_text:
                        violations.append(_profile_violation("VERTICAL_B_ITEM_SETTINGS_MISMATCH", source_relative, f"item setting is not represented: {key}", observed=value, expected=key))

    model_path = paths.get("item_model", f"src/main/resources/assets/{namespace}/models/item/{item_id}.json")
    lang_path = paths.get("lang", f"src/main/resources/assets/{namespace}/lang/en_us.json")
    expected_model_suffix = f"assets/{namespace}/models/item/{item_id}.json"
    expected_lang_suffix = f"assets/{namespace}/lang/en_us.json"
    if not str(model_path).replace("\\", "/").endswith(expected_model_suffix):
        violations.append(_profile_violation("VERTICAL_B_ITEM_MODEL_PATH_MISMATCH", str(model_path), "item model path does not match the namespace and item identity", observed=model_path, expected=expected_model_suffix))
    if not str(lang_path).replace("\\", "/").endswith(expected_lang_suffix):
        violations.append(_profile_violation("VERTICAL_B_LANG_PATH_MISMATCH", str(lang_path), "language path does not match the namespace", observed=lang_path, expected=expected_lang_suffix))
    resource_kinds = [("item_model", model_path), ("lang", lang_path)]
    if "item_definition" in paths:
        resource_kinds.append(("item_definition", paths["item_definition"]))
    for kind, path in resource_kinds:
        try:
            info = _vertical_b_candidate(root, path, resource_roots)
            assert info is not None
            relative, candidate = info
        except Exception as exc:
            violations.append(_profile_violation("VERTICAL_B_PATH_INVALID", str(path), f"Vertical B resource path is unsafe: {exc}"))
            continue
        if not candidate.is_file():
            violations.append(_profile_violation("VERTICAL_B_RESOURCE_MISSING", relative, f"required standalone item resource is missing: {relative}", observed={"path": relative, "present": False}))
            continue
        try:
            parsed[kind] = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            violations.append(_profile_violation("VERTICAL_B_RESOURCE_INVALID_JSON", relative, f"required standalone item JSON is invalid: {relative}"))

    if parsed.get("item_definition") is not None:
        violations.extend(_item_definition_violations(paths["item_definition"], parsed["item_definition"], namespace, item_id, "VERTICAL_B_ITEM_DEFINITION_INVALID"))
    if source_path and spec.get("creative_tab") is not None:
        violations.extend(_creative_tab_violations(root, spec.get("creative_tab"), item_id, "VERTICAL_B_CREATIVE_TAB_MISSING", str(source_path)))

    model = parsed.get("item_model")
    if model is not None:
        parent = model.get("parent") if isinstance(model, Mapping) else None
        if not isinstance(model, Mapping) or not isinstance(parent, str) or parent not in {"minecraft:item/generated", "minecraft:item/handheld", f"{namespace}:item/{item_id}"}:
            violations.append(_profile_violation("VERTICAL_B_ITEM_MODEL_INVALID", model_path, "item model must declare a supported parent", observed=parent, expected=("minecraft:item/generated", "minecraft:item/handheld")))
        textures = model.get("textures") if isinstance(model, Mapping) else None
        if textures is not None and (not isinstance(textures, Mapping) or any(not _namespaced_id(value) for value in textures.values())):
            violations.append(_profile_violation("VERTICAL_B_TEXTURE_REFERENCE_INVALID", model_path, "item model texture references must be namespaced identifiers", observed=textures, expected="namespace:path"))
    lang = parsed.get("lang")
    lang_key = str(spec.get("lang_key", f"item.{namespace}.{item_id}"))
    if not isinstance(lang, Mapping) or lang_key not in lang:
        violations.append(_profile_violation("VERTICAL_B_LANG_ENTRY_MISMATCH", lang_path, "item language entry is missing", observed=lang, expected=lang_key))
    elif "display_name" in spec and lang[lang_key] != spec["display_name"]:
        violations.append(_profile_violation("VERTICAL_B_LANG_ENTRY_MISMATCH", lang_path, "item language value does not match", observed=lang[lang_key], expected=spec["display_name"]))

    strategy = str(spec.get("texture_strategy", "REUSE")).upper()
    reference = spec.get("texture_reference")
    if strategy not in {"REUSE", "DERIVE", "GENERATE"} or not _namespaced_id(reference):
        violations.append(_profile_violation("VERTICAL_B_TEXTURE_REFERENCE_INVALID", "texture-reference", "texture strategy requires a namespaced resource reference", observed=reference, expected="namespace:path"))
    if strategy in {"DERIVE", "GENERATE"} and isinstance(spec.get("texture_path"), str):
        try:
            _, texture = _vertical_b_candidate(root, spec["texture_path"], resource_roots)
            if not texture.is_file():
                violations.append(_profile_violation("VERTICAL_B_TEXTURE_MISSING", str(spec["texture_path"]), "declared derived/generated texture is missing"))
        except Exception as exc:
            violations.append(_profile_violation("VERTICAL_B_PATH_INVALID", str(spec["texture_path"]), f"texture path is unsafe: {exc}"))
        derived_model = parsed.get("item_model")
        derived_textures = derived_model.get("textures") if isinstance(derived_model, Mapping) else None
        if isinstance(derived_model, Mapping) and (not isinstance(derived_textures, Mapping) or reference not in derived_textures.values()):
            violations.append(_profile_violation(
                "VERTICAL_B_DERIVED_TEXTURE_NOT_USED", model_path,
                f"item model must use the derived texture PD Agent wrote: set \"textures\": {{\"layer0\": \"{reference}\"}}",
                observed=derived_textures, expected=reference,
            ))

    recipe_path = paths.get("recipe")
    expected_output = spec.get("expected_output_id", f"{namespace}:{item_id}")
    expected_ingredients = spec.get("expected_ingredients", ())
    if recipe_path:
        try:
            info = _vertical_b_candidate(root, recipe_path, resource_roots)
            assert info is not None
            relative, candidate = info
            recipe_id = spec.get("recipe_id")
            if isinstance(recipe_id, str) and not relative.replace("\\", "/").endswith(f"data/{namespace}/recipe/{recipe_id}.json"):
                violations.append(_profile_violation("VERTICAL_B_RECIPE_PATH_MISMATCH", relative, "recipe path does not match the namespace and recipe identity", observed=relative, expected=f"data/{namespace}/recipe/{recipe_id}.json"))
            if not candidate.is_file():
                violations.append(_profile_violation("VERTICAL_B_RECIPE_MISSING", relative, "recipe resource is missing"))
            else:
                recipe = json.loads(candidate.read_text(encoding="utf-8"))
                recipe_type = recipe.get("type") if isinstance(recipe, Mapping) else None
                result = recipe.get("result") if isinstance(recipe, Mapping) else None
                actual_output = result.get("id", result.get("item")) if isinstance(result, Mapping) else None
                count = result.get("count", 1) if isinstance(result, Mapping) else None
                if recipe_type not in {"minecraft:crafting_shaped", "minecraft:crafting_shapeless"}:
                    violations.append(_profile_violation("VERTICAL_B_RECIPE_SCHEMA_INVALID", relative, "recipe must use a bounded crafting type", observed=recipe_type, expected=("minecraft:crafting_shaped", "minecraft:crafting_shapeless")))
                if actual_output != expected_output:
                    violations.append(_profile_violation("VERTICAL_B_RECIPE_OUTPUT_MISMATCH", relative, "recipe output does not match resolved item identity", observed=actual_output, expected=expected_output))
                if not isinstance(count, int) or not 1 <= count <= 64:
                    violations.append(_profile_violation("VERTICAL_B_RECIPE_COUNT_INVALID", relative, "recipe output count must be between 1 and 64", observed=count, expected="1..64"))
                expected_count = spec.get("result_count")
                if isinstance(expected_count, int) and count != expected_count:
                    violations.append(_profile_violation("VERTICAL_B_RECIPE_COUNT_MISMATCH", relative, "recipe output count does not match the contract", observed=count, expected=expected_count))
                actual_ingredients = list(recipe.get("ingredients", ())) if recipe_type == "minecraft:crafting_shapeless" else list((recipe.get("key") or {}).values())
                actual_ids = [ingredient for ingredient in actual_ingredients if isinstance(ingredient, str)]
                expected_ids = [item.get("item_id") for item in expected_ingredients if isinstance(item, Mapping)]
                if expected_ids and sorted(actual_ids) != sorted(expected_ids):
                    violations.append(_profile_violation("VERTICAL_B_RECIPE_INGREDIENT_MISMATCH", relative, "recipe ingredients do not match resolved vanilla/own-task identities; write each ingredient as a plain namespaced id string such as \"minecraft:stick\" (shaped: key values; shapeless: ingredients list), not an {\"item\": ...} object", observed=actual_ids, expected=expected_ids))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, Exception) as exc:
            violations.append(_profile_violation("VERTICAL_B_RECIPE_INVALID", str(recipe_path), f"recipe resource is invalid: {exc}"))
    return violations


class PreBuildWorkspaceValidator:
    """Validate only required files and JSON pointer requirements."""

    def __init__(
        self,
        *,
        resource_roots: tuple[Path, ...] = (),
        semantic_validators: tuple[object, ...] | None = None,
    ) -> None:
        self.resource_roots = tuple(Path(root) for root in resource_roots)
        self.semantic_validators = semantic_validators if semantic_validators is not None else (FabricBlockIdentityValidator(),)

    def validate(self, project_root: Path, contract: Any) -> ValidationResult:
        data = _contract_mapping(contract)
        raw_resources = data.get("required_resources")
        if raw_resources is None:
            raw_resources = tuple(
                {"path": path, "resource_type": "json"}
                for validation in data.get("validation_requirements", ())
                if isinstance(validation, Mapping)
                and validation.get("kind") == "artifact"
                for path in validation.get("spec", {}).get("required_paths", ())
            )
        if not isinstance(raw_resources, (list, tuple)):
            raise PreBuildValidationError("required_resources must be a sequence")

        violations: list[ValidationViolation] = []
        root = Path(project_root).resolve(strict=True)
        for index, raw_resource in enumerate(raw_resources):
            if not isinstance(raw_resource, Mapping):
                raise PreBuildValidationError(f"required_resources[{index}] must be an object")
            path = _relative_path(raw_resource.get("path"))
            resource_type = str(raw_resource.get("resource_type", raw_resource.get("type", "json"))).strip().casefold()
            if resource_type not in {"json", "text"}:
                raise PreBuildValidationError(f"unsupported resource type: {resource_type}")
            if path.startswith("src/main/resources/"):
                candidate = (root / Path(path)).resolve(strict=False)
            elif self.resource_roots:
                try:
                    physical_path = resolve_logical_resource_path(
                        ProjectSnapshot(
                            project_root=root,
                            status=ProjectInspectionStatus.READY,
                            resource_roots=self.resource_roots,
                            target_subproject=root,
                        ),
                        path,
                    )
                except ValueError as exc:
                    raise PreBuildValidationError(str(exc)) from exc
                candidate = (root / Path(physical_path)).resolve(strict=False)
            else:
                candidate = (root / Path(path)).resolve(strict=False)
            if root not in candidate.parents and candidate != root:
                raise PreBuildValidationError(f"resource path escapes workspace: {path!r}")
            evidence_ref = f"workspace/{path}"
            if not candidate.is_file():
                violations.append(
                    ValidationViolation(
                        code="RESOURCE_MISSING",
                        requirement=path,
                        observed={"category": "missing", "present": False},
                        message=f"required resource is missing: {path}",
                        evidence_refs=(evidence_ref,),
                    )
                )
                continue
            if resource_type != "json":
                continue
            try:
                parsed = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                violations.append(
                    ValidationViolation(
                        code="RESOURCE_INVALID_JSON",
                        requirement=path,
                        observed={"category": "invalid_json"},
                        message=f"required JSON resource is invalid: {path}",
                        evidence_refs=(evidence_ref,),
                    )
                )
                continue
            recipe_violation = _recipe_violation(path, parsed)
            if recipe_violation is not None:
                violations.append(recipe_violation)
            assertions = raw_resource.get("assertions", ())
            if not isinstance(assertions, (list, tuple)):
                raise PreBuildValidationError(f"{path}.assertions must be a sequence")
            for assertion_index, raw_assertion in enumerate(assertions):
                if not isinstance(raw_assertion, Mapping):
                    raise PreBuildValidationError(
                        f"{path}.assertions[{assertion_index}] must be an object"
                    )
                kind = str(raw_assertion.get("kind", "")).strip()
                pointer = str(raw_assertion.get("path", "")).strip()
                if kind not in {"json_pointer_present", "json_pointer_equals"}:
                    raise PreBuildValidationError(f"unsupported JSON assertion kind: {kind}")
                try:
                    actual = _json_pointer_get(parsed, pointer)
                except KeyError:
                    violations.append(
                        ValidationViolation(
                            code="JSON_POINTER_MISSING",
                            requirement=f"{path}:{pointer}",
                            observed={"category": "missing", "present": False},
                            message=f"required JSON value is missing: {path} {pointer}",
                            evidence_refs=(evidence_ref,),
                        )
                    )
                    continue
                if kind == "json_pointer_equals" and actual != raw_assertion.get("value"):
                    violations.append(
                        ValidationViolation(
                            code="JSON_POINTER_MISMATCH",
                            requirement=f"{path}:{pointer}",
                            observed={"category": "mismatch", "actual": actual},
                            message=f"required JSON value does not match: {path} {pointer}",
                            evidence_refs=(evidence_ref,),
                        )
                    )

        for validator in self.semantic_validators:
            result = validator.validate(root, data)
            if not isinstance(result, ValidationResult):
                raise TypeError("semantic validator must return ValidationResult")
            violations.extend(result.violations)

        for validation in data.get("validation_requirements", ()):
            if isinstance(validation, Mapping):
                profile = validation.get("spec", {}).get("profile") if isinstance(validation.get("spec"), Mapping) else None
                if profile == "vertical_a_resources_v1":
                    violations.extend(_vertical_a_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_b_resources_v1":
                    violations.extend(_vertical_b_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_c_equipment_v1":
                    violations.extend(_vertical_c_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_d_entity_v1":
                    violations.extend(_vertical_d_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_e_block_v1":
                    violations.extend(_vertical_e_block_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_e_data_v1":
                    violations.extend(_vertical_e_data_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_g_behavior_v1":
                    violations.extend(_vertical_g_behavior_violations(root, validation["spec"], self.resource_roots))
                if profile == "vertical_g_food_v1":
                    violations.extend(_vertical_g_food_violations(root, validation["spec"], self.resource_roots))

        violations.extend(_initialization_violations(root, data.get("validation_requirements", ())))

        # A model or recipe path has one deterministic owner; shared lang files
        # intentionally remain valid for multiple item entries.
        resource_claims: dict[tuple[str, str], str] = {}
        for validation in data.get("validation_requirements", ()):
            if not isinstance(validation, Mapping) or not isinstance(validation.get("spec"), Mapping):
                continue
            spec = validation["spec"]
            if spec.get("profile") != "vertical_b_resources_v1":
                continue
            paths = _resource_paths(spec)
            for key in ("item_model", "recipe"):
                path = paths.get(key)
                if not path:
                    continue
                owner = (key, path)
                signature = json.dumps(
                    {"namespace": spec.get("namespace"), "item_id": spec.get("item_id"), "recipe_id": spec.get("recipe_id"), "expected": spec.get("expected_output_id")},
                    sort_keys=True,
                )
                previous = resource_claims.get(owner)
                if previous is not None and previous != signature:
                    violations.append(_profile_violation("VERTICAL_B_RESOURCE_PATH_CONFLICT", path, "incompatible Vertical B resource owners claim the same path", observed=signature, expected=previous))
                resource_claims[owner] = signature

        status = ValidationStatus.PASS if not violations else ValidationStatus.REPAIRABLE_FAIL
        summary = "pre-build requirements passed" if not violations else "pre-build requirements failed"
        return ValidationResult(
            stage=ValidationStage.PRE_BUILD,
            status=status,
            summary=summary,
            violations=tuple(violations),
            evidence_refs=tuple(dict.fromkeys(ref for violation in violations for ref in violation.evidence_refs)),
        )
