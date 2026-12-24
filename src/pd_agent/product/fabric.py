"""Product-facing boundary for deterministic Fabric task execution."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
from pathlib import Path
import re
from typing import Any, Mapping, Protocol

from pd_agent.core import (
    FabricKnowledgeSignal,
    FabricTaskContract,
    FabricValidationRequirement,
)
from pd_agent.fabric import (
    FabricNormalOrchestrator,
    FabricOrchestrationResult,
    FabricPlatformResolutionStatus,
    FabricSupportRegistry,
    fabric_environment_constraints_from_profile,
    load_platform_registry,
    platform_observation_from_inspection,
)
from pd_agent.fabric.capabilities import (
    CapabilityCandidate,
    CapabilityInstance,
    CapabilityModelError,
    CapabilityRecipeIngredient,
    DeclarativeCapabilityReference,
    VanillaRecipeIngredient,
)
from pd_agent.fabric.behaviors import plan_behaviors, plan_food
from pd_agent.fabric.creative_tabs import default_creative_tab
from pd_agent.fabric.entities import entity_api_profile_for_platform
from pd_agent.fabric.material_blocks import material_block_api_profile_for_platform, material_block_role
from pd_agent.fabric.material_world import (
    material_model,
    material_world_api_profile_for_platform,
    placed_feature_ids,
    predictable_material_files,
)
from pd_agent.fabric.equipment import EQUIPMENT_CAPABILITIES, equipment_api_profile_for_platform
from pd_agent.fabric.material_expansion import MaterialExpansionError, expand_material
from pd_agent.fabric.vanilla_data import EQUIPMENT_PIECES, material_names
from pd_agent.fabric.planning import CapabilityPlanner, FabricContractContext, expand_plan_to_contract
from pd_agent.fabric.registry import foundation_capability_registry
from pd_agent.project import ProjectInspectionStatus, ProjectSnapshot
from pd_agent.minecraft import MinecraftObservationType

from .models import ExecutionRecord, ProjectRecord, TaskRecord


class ProductFabricTaskContractError(ValueError):
    """A product task cannot be resolved safely to a Fabric contract."""

    def __init__(self, message: str, *, code: str = "PRODUCT_TASK_INVALID") -> None:
        self.code = code
        super().__init__(message)


class ProductFabricTaskContractResolver:
    """Resolve the currently supported product Fabric task without benchmarks."""

    def __init__(
        self,
        *,
        platform_registry: FabricSupportRegistry | None = None,
        capability_registry: object | None = None,
    ) -> None:
        self.platform_registry = platform_registry or load_platform_registry(
            Path(__file__).resolve().parents[1] / "fabric" / "data" / "platform_profiles.json"
        )
        self.capability_registry = capability_registry or foundation_capability_registry()

    def resolve(self, project: ProjectRecord, task: TaskRecord, workspace: ProjectSnapshot) -> FabricTaskContract:
        if not isinstance(project, ProjectRecord) or not isinstance(task, TaskRecord):
            raise ProductFabricTaskContractError("project and task records are required")
        if task.project_id != project.project_id:
            raise ProductFabricTaskContractError("task does not belong to project")
        if not isinstance(workspace, ProjectSnapshot):
            raise ProductFabricTaskContractError("an inspected Fabric workspace is required")
        if workspace.status is not ProjectInspectionStatus.READY:
            raise ProductFabricTaskContractError("workspace inspection is not ready")
        if workspace.project_root.resolve() != Path(project.workspace_ref).resolve():
            raise ProductFabricTaskContractError("workspace does not match project")
        if not workspace.fabric_manifests or not workspace.source_roots or not workspace.resource_roots:
            raise ProductFabricTaskContractError("inspected workspace lacks Fabric metadata")
        mod_ids = tuple(dict.fromkeys(
            manifest.mod_id.strip()
            for manifest in workspace.fabric_manifests
            if isinstance(manifest.mod_id, str) and manifest.mod_id.strip()
        ))
        if len(mod_ids) != 1:
            raise ProductFabricTaskContractError("inspected workspace must expose exactly one Fabric mod id")
        missing_versions = tuple(
            name
            for keys, name in (
                (("minecraft", "minecraft_version"), "minecraft_version"),
                (("loader", "loader_version", "fabric_loader_version"), "loader_version"),
            )
            if not any(key in workspace.detected_versions for key in keys)
        )
        if missing_versions:
            raise ProductFabricTaskContractError(
                "workspace missing required Fabric versions: " + ", ".join(missing_versions),
                code="UNKNOWN_PLATFORM",
            )
        try:
            resolution = self.platform_registry.resolve(platform_observation_from_inspection(workspace))
        except Exception as exc:
            raise ProductFabricTaskContractError(
                "current Fabric platform profile is invalid",
                code="INVALID_PLATFORM_PROFILE",
            ) from exc
        status_codes = {
            FabricPlatformResolutionStatus.UNSUPPORTED: "UNSUPPORTED_PLATFORM",
            FabricPlatformResolutionStatus.UNKNOWN: "UNKNOWN_PLATFORM",
            FabricPlatformResolutionStatus.CONFLICT: "PLATFORM_CONFLICT",
        }
        if resolution.status is not FabricPlatformResolutionStatus.SUPPORTED or resolution.selected_profile is None:
            code = status_codes.get(resolution.status, "INSUFFICIENT_PLATFORM_EVIDENCE")
            raise ProductFabricTaskContractError(
                f"current Fabric platform is not supported: {resolution.reason_code}",
                code=code,
            )
        profile = resolution.selected_profile
        target_mod_id = mod_ids[0]
        vertical_b = self._parse_vertical_b_request(task.request)
        if vertical_b is not None:
            try:
                return self._resolve_vertical_b(project, task, workspace, profile, target_mod_id, vertical_b)
            except CapabilityModelError as exc:
                raise ProductFabricTaskContractError(str(exc), code="INVALID_VERTICAL_B_REQUEST") from exc
        request = self._parse_vertical_a_request(task.request)
        if request is None:
            raise ProductFabricTaskContractError("product Fabric task is not supported by this resolver")
        block_id = request["block_id"]
        display_name = request["display_name"]
        item_id = request["item_id"]
        recipe_id = request["recipe_id"]
        class_name = "".join(part.capitalize() for part in block_id.split("_"))
        block_source_path = f"src/main/java/{target_mod_id}/{class_name}Block.java"
        item_source_path = f"src/main/java/{target_mod_id}/{class_name}BlockItem.java"
        resource_paths = {
            "blockstate": f"src/main/resources/assets/{target_mod_id}/blockstates/{block_id}.json",
            "block_model": f"src/main/resources/assets/{target_mod_id}/models/block/{block_id}.json",
            "item_model": f"src/main/resources/assets/{target_mod_id}/models/item/{item_id}.json",
            "item_definition": f"src/main/resources/assets/{target_mod_id}/items/{item_id}.json",
            "lang": f"src/main/resources/assets/{target_mod_id}/lang/en_us.json",
            "recipe": f"src/main/resources/data/{target_mod_id}/recipe/{recipe_id}.json",
        }
        profile_constraints = fabric_environment_constraints_from_profile(profile)
        environment_constraints = replace(
            profile_constraints,
            extra={**profile_constraints.extra, "project_root": str(workspace.project_root)},
        )
        block = CapabilityCandidate(
            definition_id="fabric.block",
            parameters={
                "namespace": target_mod_id,
                "block_id": block_id,
                "name": block_id,
                "display_name": display_name,
                "source_path": block_source_path,
                "runtime_spec": {
                    "target_mod_id": target_mod_id,
                    "platform_id": profile.platform_id,
                    "observations": self._runtime_observations(target_mod_id, block_id, item_id),
                },
            },
        )
        block_instance = CapabilityInstance(definition_id="fabric.block", parameters=block.parameters)
        item = CapabilityCandidate(
            definition_id="fabric.block_item",
            parameters={
                "block_instance_id": block_instance.identity,
                "namespace": target_mod_id,
                "item_id": item_id,
                "display_name": display_name,
                "source_path": item_source_path,
                "artifact_spec": {"required_paths": [resource_paths["lang"], resource_paths["recipe"]]},
                "mutation_paths": [resource_paths["lang"], resource_paths["recipe"]],
            },
        )
        item_instance = CapabilityInstance(definition_id="fabric.block_item", parameters=item.parameters)
        assets = CapabilityCandidate(
            definition_id="fabric.block_assets",
            parameters={
                "block_instance_id": block_instance.identity,
                "block_item_instance_id": item_instance.identity,
                "namespace": target_mod_id,
                "block_id": block_id,
                "item_id": item_id,
                "display_name": display_name,
                "texture_strategy": request["texture_strategy"],
                "texture_reference": "minecraft:block/stone",
                "resource_paths": resource_paths,
                "mutation_paths": [resource_paths[key] for key in ("blockstate", "block_model", "item_model", "item_definition", "lang")],
            },
        )
        recipe = CapabilityCandidate(
            definition_id="fabric.recipe",
            parameters={
                "output_instance_id": item_instance.identity,
                "namespace": target_mod_id,
                "recipe_id": recipe_id,
                "recipe_type": "minecraft:crafting_shapeless",
                "ingredients": [{"item": "minecraft:iron_ingot"}],
                "result_item_id": item_id,
                "result_count": 1,
                "resource_path": resource_paths["recipe"],
            },
        )
        planner = CapabilityPlanner(self.capability_registry)
        plan = planner.plan((block, item, assets, recipe))
        expansion = planner.expand_contract(
            plan,
            FabricContractContext(
                task_id=task.task_id,
                revision="product-1",
                goal=task.request,
                required_capabilities=("Fabric project", "craftable utility block"),
                completion_criteria=("source change", "build", "artifact", "minecraft"),
                knowledge_signals=(FabricKnowledgeSignal(
                signal_id="product-fabric-vertical-a",
                query="How do you compose a Fabric block, BlockItem, assets and recipe for the requested project?",
                category="MAPPING",
                required=False,
                ),),
                environment_constraints=environment_constraints,
            ),
        )
        if not expansion.success or expansion.contract is None:
            failure = expansion.failure
            raise ProductFabricTaskContractError(
                f"{failure.code if failure is not None else 'INVALID_GENERATED_CONTRACT'}: "
                f"{failure.message if failure is not None else 'contract expansion failed'}",
                code=failure.code if failure is not None else "INVALID_GENERATED_CONTRACT",
            )
        return expansion.contract

    def _resolve_vertical_b(
        self,
        project: ProjectRecord,
        task: TaskRecord,
        workspace: ProjectSnapshot,
        profile: Any,
        target_mod_id: str,
        request: Mapping[str, Any],
    ) -> FabricTaskContract:
        """Resolve one bounded declarative item/recipe composition."""
        items = tuple(request["items"])
        recipes = tuple(request.get("recipes", ()))
        entities = tuple(request.get("entities", ()))
        blocks = tuple(request.get("blocks", ()))
        material_data = tuple(request.get("material_data", ()))
        if material_data and not {"fabric_api", "fabric_api_version"} & set(workspace.detected_versions):
            raise ProductFabricTaskContractError(
                "ore world generation needs the Fabric API dependency in the project build",
                code="VERTICAL_E_FABRIC_API_MISSING",
            )
        if entities and not {"fabric_api", "fabric_api_version"} & set(workspace.detected_versions):
            raise ProductFabricTaskContractError(
                "custom entities need the Fabric API dependency in the project build",
                code="VERTICAL_D_FABRIC_API_MISSING",
            )
        item_keys: set[str] = set()
        productive_item_ids: set[str] = set()
        recipe_ids: set[str] = set()
        item_ids_by_key: dict[str, str] = {}
        candidates: list[CapabilityCandidate] = []
        # Creative tabs are filled through a Fabric API event.
        has_fabric_api = bool({"fabric_api", "fabric_api_version"} & set(workspace.detected_versions))

        for raw in items:
            key = raw["declaration_key"]
            item_id = raw["item_id"]
            if key in item_keys or item_id in productive_item_ids:
                raise ProductFabricTaskContractError(
                    "duplicate standalone item declaration or productive ID",
                    code="DUPLICATE_ITEM_ID",
                )
            item_keys.add(key)
            productive_item_ids.add(item_id)
            item_ids_by_key[key] = item_id
            item_path = f"src/main/java/{target_mod_id}/{_java_class_name(item_id)}Item.java"
            try:
                behavior_plan = plan_behaviors("item", raw.get("behaviors"))
            except CapabilityModelError as exc:
                raise ProductFabricTaskContractError(str(exc), code="INVALID_BEHAVIOR") from exc
            wants_food = raw.get("food") is not None or behavior_plan.needs_food
            food_decisions: list[str] = []
            if wants_food and raw.get("equipment") is not None:
                food_decisions.append("equipment cannot be eaten; food dropped")
                wants_food = False
                behavior_plan = _without_on_eat(behavior_plan)
            elif behavior_plan.needs_food and raw.get("food") is None:
                food_decisions.append("on_eat needs food; the item became food")
            asset_paths = {
                "item_model": f"src/main/resources/assets/{target_mod_id}/models/item/{item_id}.json",
                "item_definition": f"src/main/resources/assets/{target_mod_id}/items/{item_id}.json",
                "lang": f"src/main/resources/assets/{target_mod_id}/lang/en_us.json",
            }
            item_parameters: dict[str, Any] = {
                "namespace": target_mod_id,
                "item_id": item_id,
                "display_name": raw.get("display_name", item_id.replace("_", " ").title()),
                "settings": dict(raw.get("settings", {})),
                "source_path": item_path,
            }
            if has_fabric_api:
                equipment_family = raw["equipment"].get("family") if isinstance(raw.get("equipment"), Mapping) else None
                item_parameters["creative_tab"] = raw.get("creative_tab", default_creative_tab(equipment_family, food=wants_food))
            candidates.append(CapabilityCandidate(
                definition_id="fabric.item",
                declaration_key=key,
                parameters=item_parameters,
            ))
            equipment = raw.get("equipment")
            if equipment is not None:
                candidates.append(self._equipment_candidate(
                    equipment, key, item_keys, profile, target_mod_id, item_id, item_path,
                    raw.get("assets", raw.get("item_assets")),
                ))
            api_profile = _behavior_api_profile(profile)
            food = None
            if wants_food:
                food, decisions = plan_food(raw.get("food"), item_id, str(item_parameters["display_name"]))
                candidates.append(_owned_candidate(
                    "fabric.food", f"{key}-food", item_keys, "fabric.item", key, "item",
                    {
                        **food, "namespace": target_mod_id, "item_id": item_id, "api_profile": api_profile,
                        "source_path": item_path, "decisions": [*food_decisions, *decisions],
                    },
                ))
            if behavior_plan.behaviors or behavior_plan.decisions:
                candidates.append(_behavior_candidate(
                    behavior_plan, "item", key, item_id, item_keys, "fabric.item", target_mod_id, api_profile, item_path,
                ))
            assets = raw.get("assets", raw.get("item_assets"))
            if assets is None:
                # PD Agent decides the look itself: a vanilla texture that fits the item.
                assets = {"texture_strategy": "REUSE", "texture_reference": _default_item_texture(raw, food)}
            if assets is not None:
                if not isinstance(assets, Mapping):
                    raise ProductFabricTaskContractError("item assets must be an object", code="INVALID_ITEM_ASSETS")
                asset_key = assets.get("declaration_key", f"{key}-assets")
                if not isinstance(asset_key, str) or asset_key in item_keys:
                    raise ProductFabricTaskContractError("duplicate item assets declaration", code="DUPLICATE_DECLARATION_KEY")
                item_keys.add(asset_key)
                resource_paths = dict(assets.get("resource_paths", asset_paths))
                resource_paths.setdefault("item_definition", asset_paths["item_definition"])
                mutation_paths = list(dict.fromkeys(resource_paths.values()))
                asset_parameters = {
                    "namespace": target_mod_id,
                    "item_id": item_id,
                    "display_name": item_parameters["display_name"],
                    "texture_strategy": assets.get("texture_strategy", "REUSE"),
                    "texture_reference": assets.get("texture_reference", "minecraft:item/iron_ingot"),
                    "resource_paths": resource_paths,
                    "mutation_paths": mutation_paths,
                }
                if str(asset_parameters["texture_strategy"]).upper() == "DERIVE" and "tint" in assets:
                    asset_parameters.update(_derived_texture_parameters(assets, target_mod_id, "item", item_id))
                candidates.append(CapabilityCandidate(
                    definition_id="fabric.item_assets",
                    declaration_key=asset_key,
                    parameters=asset_parameters,
                    references=(DeclarativeCapabilityReference(
                        capability_id="fabric.item", declaration_key=key, role="item"
                    ),),
                ))

        for raw in blocks:
            block_candidate = self._material_block_candidate(
                raw, item_keys, productive_item_ids, profile, target_mod_id, has_fabric_api
            )
            candidates.append(block_candidate)
            if raw.get("behaviors") is not None:
                try:
                    block_plan = plan_behaviors("block", raw.get("behaviors"))
                except CapabilityModelError as exc:
                    raise ProductFabricTaskContractError(str(exc), code="INVALID_BEHAVIOR") from exc
                candidates.append(_behavior_candidate(
                    block_plan, "block", raw["declaration_key"], raw["block_id"], item_keys, "fabric.material_block",
                    target_mod_id, _behavior_api_profile(profile), str(block_candidate.parameters["source_path"]),
                ))

        for raw in material_data:
            candidates.append(self._material_data_candidate(raw, item_keys, profile, target_mod_id))

        entity_ids: set[str] = set()
        for raw in entities:
            candidates.append(self._entity_candidate(
                raw, item_keys, entity_ids, productive_item_ids, item_ids_by_key, profile, target_mod_id
            ))

        for raw in recipes:
            recipe_key = raw["declaration_key"]
            recipe_id = raw["recipe_id"]
            if recipe_key in item_keys or recipe_id in recipe_ids:
                raise ProductFabricTaskContractError("duplicate recipe declaration or resource ID", code="DUPLICATE_RECIPE_ID")
            item_keys.add(recipe_key)
            recipe_ids.add(recipe_id)
            output_key = raw.get("output_declaration_key", raw.get("output"))
            if not isinstance(output_key, str):
                raise ProductFabricTaskContractError("recipe output declaration is required", code="MISSING_OUTPUT_REFERENCE")
            references = [DeclarativeCapabilityReference(
                capability_id="fabric.item", declaration_key=output_key, role="output"
            )]
            ingredients: list[dict[str, Any]] = []
            for ingredient in raw.get("ingredients", ()):
                if not isinstance(ingredient, Mapping):
                    raise ProductFabricTaskContractError("recipe ingredient must be an object", code="INVALID_INGREDIENT")
                kind = ingredient.get("kind")
                if kind == "capability":
                    ingredient_key = ingredient.get("declaration_key")
                    if not isinstance(ingredient_key, str):
                        raise ProductFabricTaskContractError("ingredient declaration is required", code="MISSING_INGREDIENT_REFERENCE")
                    references.append(DeclarativeCapabilityReference(
                        capability_id=str(ingredient.get("capability_id", "fabric.item")),
                        declaration_key=ingredient_key,
                        role="ingredient",
                    ))
                    ingredients.append(CapabilityRecipeIngredient(
                        capability_id=str(ingredient.get("capability_id", "fabric.item")),
                        declaration_key=ingredient_key,
                        quantity=ingredient.get("quantity", 1),
                    ).to_dict())
                else:
                    item_id = ingredient.get("item_id", ingredient.get("item"))
                    ingredients.append(VanillaRecipeIngredient(
                        item_id=item_id,
                        quantity=ingredient.get("quantity", 1),
                    ).to_dict())
            if not ingredients:
                raise ProductFabricTaskContractError("recipe ingredients are required", code="INVALID_INGREDIENT")
            recipe_path = f"src/main/resources/data/{target_mod_id}/recipe/{recipe_id}.json"
            candidates.append(CapabilityCandidate(
                definition_id="fabric.recipe",
                declaration_key=recipe_key,
                parameters={
                    "namespace": target_mod_id,
                    "recipe_id": recipe_id,
                    "recipe_type": raw.get("recipe_type", "minecraft:crafting_shapeless"),
                    "ingredients": ingredients,
                    "result_item_id": raw.get("result_item_id", item_ids_by_key.get(output_key, output_key)),
                    "result_count": raw.get("result_count", 1),
                    "resource_path": recipe_path,
                },
                references=tuple(references),
            ))

        planner = CapabilityPlanner(self.capability_registry)
        plan = planner.plan(candidates)
        if not plan.success:
            failure = plan.failure
            raise ProductFabricTaskContractError(
                f"{failure.code if failure else 'INVALID_PLAN'}: {failure.message if failure else 'capability planning failed'}",
                code=failure.code if failure else "INVALID_PLAN",
            )
        constraints = fabric_environment_constraints_from_profile(profile)
        constraints = replace(constraints, extra={**constraints.extra, "project_root": str(workspace.project_root)})
        goal: dict[str, Any] = {
            "items": sorted(items, key=lambda item: item["declaration_key"]),
            "recipes": sorted(recipes, key=lambda item: item["declaration_key"]),
        }
        if entities:
            goal["entities"] = sorted(entities, key=lambda item: item["declaration_key"])
        if blocks:
            goal["blocks"] = sorted(blocks, key=lambda item: item["declaration_key"])
        if material_data:
            goal["material_data"] = sorted(material_data, key=lambda item: item["declaration_key"])
        canonical_goal = json.dumps(
            goal,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        expansion = planner.expand_contract(
            plan,
            FabricContractContext(
                task_id=task.task_id,
                revision="product-2",
                goal=canonical_goal,
                required_capabilities=(
                    "Fabric project", "standalone items and recipes",
                    "fabric.item", "fabric.item_assets", "fabric.recipe",
                    *sorted({
                        candidate.definition_id for candidate in candidates
                        if candidate.definition_id in EQUIPMENT_CAPABILITIES.values()
                    }),
                    *(("fabric.entity",) if entities else ()),
                    *(("fabric.material_block",) if blocks else ()),
                    *(("fabric.material_data",) if material_data else ()),
                    *sorted({
                        candidate.definition_id for candidate in candidates
                        if candidate.definition_id in {"fabric.behavior", "fabric.food"}
                    }),
                ),
                completion_criteria=("source change", "build", "artifact"),
                knowledge_signals=(),
                environment_constraints=constraints,
            ),
        )
        if not expansion.success or expansion.contract is None:
            failure = expansion.failure
            raise ProductFabricTaskContractError(
                f"{failure.code if failure else 'INVALID_GENERATED_CONTRACT'}: {failure.message if failure else 'contract expansion failed'}",
                code=failure.code if failure else "INVALID_GENERATED_CONTRACT",
            )
        contract = self._add_resolved_reference_provenance(expansion.contract, plan, expansion, vertical_b=True)
        return self._add_vertical_b_runtime_requirement(contract, plan, expansion, target_mod_id, profile)

    @staticmethod
    def _equipment_candidate(
        equipment: Any,
        item_key: str,
        declaration_keys: set[str],
        profile: Any,
        target_mod_id: str,
        item_id: str,
        item_path: str,
        assets: Any = None,
    ) -> CapabilityCandidate:
        """Compose one Vertical C semantic instance over its fabric.item."""
        if not isinstance(equipment, Mapping):
            raise ProductFabricTaskContractError("item equipment must be an object", code="INVALID_EQUIPMENT")
        capability_id = EQUIPMENT_CAPABILITIES.get(equipment.get("family"))
        if capability_id is None:
            raise ProductFabricTaskContractError(
                "equipment family must be tool, weapon or armor", code="INVALID_EQUIPMENT"
            )
        family = str(equipment["family"])
        equipment_key = equipment.get("declaration_key", f"{item_key}-{family}")
        if not isinstance(equipment_key, str) or equipment_key in declaration_keys:
            raise ProductFabricTaskContractError("duplicate equipment declaration", code="DUPLICATE_DECLARATION_KEY")
        declaration_keys.add(equipment_key)
        try:
            api_profile = equipment_api_profile_for_platform(profile.platform_id).api_profile
        except CapabilityModelError as exc:
            raise ProductFabricTaskContractError(str(exc), code="UNSUPPORTED_PLATFORM") from exc
        semantic = {key: value for key, value in equipment.items() if key not in {"family", "declaration_key"}}
        if (
            family == "armor"
            and isinstance(assets, Mapping)
            and str(assets.get("texture_strategy", "")).upper() == "DERIVE"
            and "tint" in assets
        ):
            semantic.update(_armor_look_parameters(assets, target_mod_id, item_id, str(equipment.get("slot")), str(equipment.get("material"))))
        return CapabilityCandidate(
            definition_id=capability_id,
            declaration_key=equipment_key,
            parameters={
                **semantic,
                "namespace": target_mod_id,
                "item_id": item_id,
                "api_profile": api_profile,
                "source_path": item_path,
            },
            references=(DeclarativeCapabilityReference(
                capability_id="fabric.item", declaration_key=item_key, role="item"
            ),),
        )

    @staticmethod
    def _material_data_candidate(
        raw: Mapping[str, Any], declaration_keys: set[str], profile: Any, target_mod_id: str,
    ) -> CapabilityCandidate:
        """World generation and data files a material copies from its vanilla model."""
        key = raw["declaration_key"]
        if key in declaration_keys:
            raise ProductFabricTaskContractError("duplicate material data declaration", code="DUPLICATE_DECLARATION_KEY")
        declaration_keys.add(key)
        try:
            model = material_model(raw["model"])
            api = material_world_api_profile_for_platform(profile.platform_id)
            equipment = tuple(raw.get("equipment", ()))
            unknown = set(equipment) - set(EQUIPMENT_PIECES)
            if unknown:
                raise ValueError(f"equipment piece must be one of: {', '.join(EQUIPMENT_PIECES)}")
            files = predictable_material_files(model, target_mod_id, raw["material_id"], equipment)
        except (CapabilityModelError, ValueError) as exc:
            raise ProductFabricTaskContractError(str(exc), code="INVALID_MATERIAL_DATA") from exc
        material_id = raw["material_id"]
        decision = raw.get("decision")
        translations = _translation_entries(raw.get("translations", ()), target_mod_id)
        lang_files = sorted({
            f"src/main/resources/assets/{target_mod_id}/lang/{entry['locale']}.json" for entry in translations
        })
        return CapabilityCandidate(
            definition_id="fabric.material_data",
            declaration_key=key,
            parameters={
                "namespace": target_mod_id,
                "material_id": material_id,
                "model": model.name,
                "api_profile": api.api_profile,
                "source_path": f"src/main/java/{target_mod_id}/{_java_class_name(material_id)}WorldGen.java",
                "biomes": model.biomes,
                "placed_features": list(placed_feature_ids(model, material_id)),
                "data_files": [*files["placed_features"], *files["loot_tables"], *lang_files],
                "recipe_ids": list(files["recipe_ids"]),
                "equipment": list(equipment),
                **({"material_decision": dict(decision)} if isinstance(decision, Mapping) else {}),
                **({"translations": translations} if translations else {}),
            },
        )

    @staticmethod
    def _material_block_candidate(
        raw: Mapping[str, Any],
        declaration_keys: set[str],
        item_ids: set[str],
        profile: Any,
        target_mod_id: str,
        has_fabric_api: bool,
    ) -> CapabilityCandidate:
        """Compose one Vertical E ore or storage block copying a vanilla block."""
        key = raw["declaration_key"]
        block_id = raw["block_id"]
        vanilla_block = raw["vanilla_block"]
        if key in declaration_keys or block_id in item_ids:
            raise ProductFabricTaskContractError("duplicate block declaration or ID", code="DUPLICATE_BLOCK_ID")
        declaration_keys.add(key)
        item_ids.add(block_id)  # its BlockItem shares the id
        try:
            api = material_block_api_profile_for_platform(profile.platform_id)
            role = material_block_role(vanilla_block)
        except CapabilityModelError as exc:
            raise ProductFabricTaskContractError(str(exc), code="INVALID_MATERIAL_BLOCK") from exc
        assets = f"src/main/resources/assets/{target_mod_id}"
        resource_paths = {
            "blockstate": f"{assets}/blockstates/{block_id}.json",
            "block_model": f"{assets}/models/block/{block_id}.json",
            "item_definition": f"{assets}/items/{block_id}.json",
            "lang": f"{assets}/lang/en_us.json",
        }
        source = f"minecraft:block/{vanilla_block}"
        texture: dict[str, Any] = {"texture_strategy": "REUSE", "texture_reference": source}
        if isinstance(raw.get("tint"), str):
            texture = _derived_texture_parameters({"texture_reference": source, "tint": raw["tint"]}, target_mod_id, "block", block_id)
        parameters: dict[str, Any] = {
            "namespace": target_mod_id,
            "block_id": block_id,
            "display_name": raw.get("display_name", block_id.replace("_", " ").title()),
            "role": role,
            "vanilla_block": vanilla_block,
            "api_profile": api.api_profile,
            "source_path": f"src/main/java/{target_mod_id}/{_java_class_name(block_id)}Block.java",
            **texture,
            "resource_paths": resource_paths,
            "mutation_paths": list(resource_paths.values()),
        }
        if has_fabric_api:
            parameters["creative_tab"] = raw.get("creative_tab", "natural_blocks" if role == "ore" else "building_blocks")
        if role == "plain":
            parameters["data_files"] = list(plain_block_data_files(target_mod_id, block_id))
        return CapabilityCandidate(definition_id="fabric.material_block", declaration_key=key, parameters=parameters)

    @staticmethod
    def _entity_candidate(
        raw: Mapping[str, Any],
        declaration_keys: set[str],
        entity_ids: set[str],
        item_ids: set[str],
        item_ids_by_key: Mapping[str, str],
        profile: Any,
        target_mod_id: str,
    ) -> CapabilityCandidate:
        """Compose one Vertical D basic mob over a vanilla base."""
        key = raw["declaration_key"]
        entity_id = raw["entity_id"]
        if key in declaration_keys or entity_id in entity_ids:
            raise ProductFabricTaskContractError("duplicate entity declaration or entity ID", code="DUPLICATE_ENTITY_ID")
        declaration_keys.add(key)
        entity_ids.add(entity_id)
        try:
            api = entity_api_profile_for_platform(profile.platform_id)
        except CapabilityModelError as exc:
            raise ProductFabricTaskContractError(str(exc), code="UNSUPPORTED_PLATFORM") from exc
        base = raw.get("base")
        if base not in api.bases:
            raise ProductFabricTaskContractError(
                f"entity base must be one of: {', '.join(api.bases)}", code="INVALID_ENTITY"
            )
        assets = f"src/main/resources/assets/{target_mod_id}"
        class_name = _java_class_name(entity_id)
        lang_path = f"{assets}/lang/en_us.json"
        parameters: dict[str, Any] = {
            "namespace": target_mod_id,
            "entity_id": entity_id,
            "display_name": raw.get("display_name", entity_id.replace("_", " ").title()),
            "base": base,
            "attributes": dict(raw.get("attributes") or {}),
            "api_profile": api.api_profile,
            "source_path": f"src/main/java/{target_mod_id}/{class_name}Entity.java",
            "client_source_path": f"src/main/java/{target_mod_id}/{_java_class_name(target_mod_id)}Client.java",
        }
        mutation_paths = [lang_path, "src/main/resources/fabric.mod.json"]

        drops = _entity_drops(raw.get("drops", ()), target_mod_id, item_ids_by_key)
        if drops:
            parameters["drops"] = drops
            parameters["loot_table_path"] = f"src/main/resources/data/{target_mod_id}/loot_table/entities/{entity_id}.json"
            mutation_paths.append(parameters["loot_table_path"])

        spawn = raw.get("natural_spawn")
        if spawn is not None:
            if not isinstance(spawn, Mapping):
                raise ProductFabricTaskContractError("natural_spawn must be an object", code="INVALID_ENTITY")
            spawn = dict(spawn)
            if "dimension" not in spawn and "biomes" in spawn:
                spawn["dimension"] = spawn.pop("biomes")
            parameters["natural_spawn"] = spawn

        tint = raw.get("tint")
        if tint is not None:
            parameters.update(_derived_texture_parameters(
                {"texture_reference": raw.get("texture_source", api.bases[base].vanilla_texture), "tint": tint},
                target_mod_id, "entity", entity_id,
            ))

        egg = raw.get("spawn_egg")
        if egg:
            egg_id = egg if isinstance(egg, str) else f"{entity_id}_spawn_egg"
            if egg_id in item_ids:
                raise ProductFabricTaskContractError("spawn egg item ID is already declared", code="DUPLICATE_ITEM_ID")
            item_ids.add(egg_id)
            parameters["spawn_egg_item_id"] = egg_id
            egg_source = f"minecraft:item/{base}_spawn_egg"
            egg_texture: dict[str, Any] = {"texture_strategy": "REUSE", "texture_reference": egg_source}
            if tint is not None:
                egg_texture = _derived_texture_parameters(
                    {"texture_reference": egg_source, "tint": tint}, target_mod_id, "item", egg_id
                )
            egg_texture["item_model_path"] = f"{assets}/models/item/{egg_id}.json"
            egg_texture["item_definition_path"] = f"{assets}/items/{egg_id}.json"
            parameters["spawn_egg_texture"] = egg_texture
            mutation_paths.extend((egg_texture["item_model_path"], egg_texture["item_definition_path"]))

        parameters["mutation_paths"] = list(dict.fromkeys(mutation_paths))
        return CapabilityCandidate(definition_id="fabric.entity", declaration_key=key, parameters=parameters)

    @staticmethod
    def _add_vertical_b_runtime_requirement(
        contract: FabricTaskContract,
        plan: Any,
        expansion: Any,
        target_mod_id: str,
        profile: Any,
    ) -> FabricTaskContract:
        """Add one runtime requirement containing one registry probe per item."""
        requirement_ids_by_instance = dict(expansion.capability_requirement_ids)
        item_instances = sorted(
            (item for item in plan.instances if item.definition_id == "fabric.item"),
            key=lambda item: (str(item.parameters.get("item_id", "")), item.identity),
        )
        observations: list[dict[str, object]] = []
        requirement_ids: list[str] = []
        for item in item_instances:
            item_id = str(item.parameters["item_id"])
            identifier = f"{target_mod_id}:{item_id}"
            item_requirements = tuple(requirement_ids_by_instance.get(item.identity, ()))
            requirement_ids.extend(item_requirements)
            observations.append({
                "observation_id": f"vertical-b-item-registry-{item_id}",
                "observation_type": MinecraftObservationType.REGISTRY_ENTRY_PRESENT.value,
                "profile": "registry_entry",
                "selector": {"kind": "registry", "registry_kind": "item", "identifier": identifier},
                "expected": {"present": True},
                "requirement_ids": list(item_requirements),
            })
        recipe_instances = sorted(
            (recipe for recipe in plan.instances if recipe.definition_id == "fabric.recipe"),
            key=lambda recipe: (str(recipe.parameters.get("recipe_id", "")), recipe.identity),
        )
        for recipe in recipe_instances:
            recipe_id = str(recipe.parameters["recipe_id"])
            recipe_requirements = tuple(requirement_ids_by_instance.get(recipe.identity, ()))
            requirement_ids.extend(recipe_requirements)
            observations.append({
                "observation_id": f"vertical-b-recipe-loaded-{recipe_id}",
                "observation_type": MinecraftObservationType.RECIPE_LOADED.value,
                "profile": "recipe_load",
                "selector": {"kind": "recipe", "recipe_id": f"{target_mod_id}:{recipe_id}"},
                "expected": {"loaded": True},
                "requirement_ids": list(recipe_requirements),
            })
        equipment_instances = sorted(
            (item for item in plan.instances if item.definition_id in EQUIPMENT_CAPABILITIES.values()),
            key=lambda item: (str(item.parameters.get("item_id", "")), item.identity),
        )
        for equipment in equipment_instances:
            parameters = equipment.parameters
            item_id = str(parameters["item_id"])
            family = equipment.definition_id.removeprefix("fabric.")
            semantic_keys = ("slot", "material") if family == "armor" else ("subtype", "material", "attack_damage", "attack_speed")
            equipment_requirements = tuple(requirement_ids_by_instance.get(equipment.identity, ()))
            requirement_ids.extend(equipment_requirements)
            observations.append({
                "observation_id": f"vertical-c-{family}-semantics-{item_id}",
                "observation_type": MinecraftObservationType.ITEM_EQUIPMENT_SEMANTICS.value,
                "profile": "equipment_semantics",
                "selector": {"kind": "item", "item_id": f"{target_mod_id}:{item_id}"},
                "parameters": {"family": family, **{key: parameters[key] for key in semantic_keys}},
                "expected": {"semantics_match": True},
                "requirement_ids": list(equipment_requirements),
            })
        block_instances = sorted(
            (item for item in plan.instances if item.definition_id == "fabric.material_block"),
            key=lambda item: (str(item.parameters.get("block_id", "")), item.identity),
        )
        for block in block_instances:
            block_id = str(block.parameters["block_id"])
            identifier = f"{target_mod_id}:{block_id}"
            block_requirements = list(requirement_ids_by_instance.get(block.identity, ()))
            requirement_ids.extend(block_requirements)
            for kind in ("block", "item"):
                observations.append({
                    "observation_id": f"vertical-e-{kind}-registry-{block_id}",
                    "observation_type": MinecraftObservationType.REGISTRY_ENTRY_PRESENT.value,
                    "profile": "registry_entry",
                    "selector": {"kind": "registry", "registry_kind": kind, "identifier": identifier},
                    "expected": {"present": True},
                    "requirement_ids": block_requirements,
                })
            observations.append({
                "observation_id": f"vertical-e-block-item-{block_id}",
                "observation_type": MinecraftObservationType.BLOCK_ITEM_ASSOCIATION.value,
                "profile": "block_item_association",
                "selector": {"kind": "block_item_association", "item_id": identifier, "block_id": identifier},
                "expected": {"associated": True},
                "requirement_ids": block_requirements,
            })
        for data in sorted(
            (item for item in plan.instances if item.definition_id == "fabric.material_data"),
            key=lambda item: (str(item.parameters.get("material_id", "")), item.identity),
        ):
            data_requirements = list(requirement_ids_by_instance.get(data.identity, ()))
            requirement_ids.extend(data_requirements)
            material_semantics = _material_semantics_parameters(
                data.parameters, target_mod_id, {str(block.parameters["block_id"]) for block in block_instances},
            )
            if material_semantics is not None:
                observations.append({
                    "observation_id": f"vertical-e-material-semantics-{data.parameters['material_id']}",
                    "observation_type": MinecraftObservationType.MATERIAL_SEMANTICS.value,
                    "profile": "material_semantics",
                    "selector": {"kind": "material", "material_id": f"{target_mod_id}:{data.parameters['material_id']}"},
                    "parameters": material_semantics,
                    "expected": {"semantics_match": True},
                    "requirement_ids": data_requirements,
                })
            for recipe_id in data.parameters["recipe_ids"]:
                observations.append({
                    "observation_id": f"vertical-e-recipe-loaded-{recipe_id}",
                    "observation_type": MinecraftObservationType.RECIPE_LOADED.value,
                    "profile": "recipe_load",
                    "selector": {"kind": "recipe", "recipe_id": f"{target_mod_id}:{recipe_id}"},
                    "expected": {"loaded": True},
                    "requirement_ids": data_requirements,
                })
        entity_instances = sorted(
            (item for item in plan.instances if item.definition_id == "fabric.entity"),
            key=lambda item: (str(item.parameters.get("entity_id", "")), item.identity),
        )
        for entity in entity_instances:
            parameters = entity.parameters
            entity_id = str(parameters["entity_id"])
            entity_requirements = tuple(requirement_ids_by_instance.get(entity.identity, ()))
            requirement_ids.extend(entity_requirements)
            expected_parameters: dict[str, Any] = {
                "base": parameters["base"],
                "spawn_group": "MONSTER" if parameters["base"] in ("zombie", "spider") else "CREATURE",
                "attributes": dict(parameters.get("attributes") or {}),
                "drops": bool(parameters.get("drops")),
            }
            if parameters.get("spawn_egg_item_id"):
                expected_parameters["spawn_egg_item_id"] = f"{target_mod_id}:{parameters['spawn_egg_item_id']}"
            if parameters.get("natural_spawn"):
                expected_parameters["natural_spawn"] = dict(parameters["natural_spawn"])
            observations.append({
                "observation_id": f"vertical-d-entity-semantics-{entity_id}",
                "observation_type": "ENTITY_SEMANTICS",
                "profile": "entity_semantics",
                "selector": {"kind": "entity", "entity_id": f"{target_mod_id}:{entity_id}"},
                "parameters": expected_parameters,
                "expected": {"semantics_match": True},
                "requirement_ids": list(entity_requirements),
            })
        observations.extend(_behavior_observations(plan, requirement_ids_by_instance, target_mod_id, requirement_ids))
        if not observations:
            return contract
        environment = contract.environment_constraints
        runtime = FabricValidationRequirement(
            validation_requirement_id="validation:vertical-b-item-registry",
            requirement_ids=tuple(dict.fromkeys(requirement_ids)),
            kind="minecraft",
            spec={
                "target_mod_id": target_mod_id,
                "platform_id": profile.platform_id,
                "minecraft_version": environment.minecraft_version,
                "loader_version": environment.loader_version,
                "test_id": "vertical-b-item-registry",
                "observations": observations,
            },
        )
        return replace(
            contract,
            fingerprint=None,
            validation_requirements=(*contract.validation_requirements, runtime),
        )

    @staticmethod
    def _add_resolved_reference_provenance(
        contract: FabricTaskContract,
        plan: Any,
        expansion: Any,
        *,
        vertical_b: bool = False,
    ) -> FabricTaskContract:
        """Expose planner identities in declarative validation specs."""
        by_instance = {item.identity: item for item in plan.instances}
        resolved = [item.to_dict() for item in plan.resolved_references]
        validations = []
        for validation in contract.validation_requirements:
            instance_id = next(
                (identity for identity, ids in expansion.capability_validation_requirement_ids if validation.validation_requirement_id in ids),
                None,
            )
            spec = dict(validation.spec)
            if instance_id is not None and by_instance[instance_id].definition_id == "fabric.item":
                item = by_instance[instance_id]
                asset = next(
                    (
                        candidate for candidate in by_instance.values()
                        if candidate.definition_id == "fabric.item_assets"
                        and str(candidate.parameters.get("namespace")) == str(item.parameters.get("namespace"))
                        and str(candidate.parameters.get("item_id")) == str(item.parameters.get("item_id"))
                    ),
                    None,
                )
                if asset is not None and "texture_reference" in asset.parameters:
                    spec["texture_reference"] = asset.parameters["texture_reference"]
            elif instance_id is not None and by_instance[instance_id].definition_id == "fabric.recipe":
                recipe = by_instance[instance_id]
                if vertical_b:
                    spec["profile"] = "vertical_b_resources_v1"
                item_parameters = {
                    (item.parameters.get("namespace"), item.parameters.get("item_id")): item.identity
                    for item in by_instance.values()
                    if item.definition_id == "fabric.item"
                }
                output = item_parameters.get((recipe.parameters.get("namespace"), recipe.parameters.get("result_item_id")))
                output_item = by_instance.get(output) if output is not None else None
                output_asset = next(
                    (
                        candidate for candidate in by_instance.values()
                        if candidate.definition_id == "fabric.item_assets"
                        and output_item is not None
                        and str(candidate.parameters.get("namespace")) == str(output_item.parameters.get("namespace"))
                        and str(candidate.parameters.get("item_id")) == str(output_item.parameters.get("item_id"))
                    ),
                    None,
                )
                if output_asset is not None and "texture_reference" in output_asset.parameters:
                    spec["texture_reference"] = output_asset.parameters["texture_reference"]
                ingredient_keys = {
                    item.get("declaration_key")
                    for item in recipe.parameters.get("ingredients", ())
                    if isinstance(item, Mapping) and item.get("kind") == "capability"
                }
                relevant = [item for item in resolved if item["declaration_key"] in ingredient_keys]
                ingredients = [item["instance_identity"] for item in relevant if item["role"] == "ingredient"]
                output_ref = next((item for item in resolved if item["instance_identity"] == output and item["role"] == "output"), None)
                recipe_refs = ([output_ref] if output_ref is not None else []) + relevant
                spec["output_instance_id"] = output
                spec["ingredient_instance_ids"] = ingredients
                spec["resolved_references"] = recipe_refs
                spec["expected_output_id"] = (
                    f"{recipe.parameters.get('namespace')}:{recipe.parameters.get('result_item_id')}"
                )
                item_by_key = {
                    reference["declaration_key"]: by_instance[reference["instance_identity"]]
                    for reference in resolved
                    if reference["role"] == "item"
                    and reference["instance_identity"] in by_instance
                }
                expected_ingredients = []
                for ingredient in recipe.parameters.get("ingredients", ()):
                    if not isinstance(ingredient, Mapping):
                        continue
                    if ingredient.get("kind") == "capability":
                        item = item_by_key.get(ingredient.get("declaration_key"))
                        item_id = (
                            f"{item.parameters.get('namespace')}:{item.parameters.get('item_id')}"
                            if item is not None else None
                        )
                    else:
                        item_id = ingredient.get("item_id")
                    expected_ingredients.append({
                        "item_id": item_id,
                        "quantity": ingredient.get("quantity", 1),
                    })
                spec["expected_ingredients"] = expected_ingredients
            validations.append(replace(validation, spec=spec))
        return replace(contract, fingerprint=None, validation_requirements=tuple(validations))

    @staticmethod
    def _parse_vertical_b_request(request: str) -> dict[str, Any] | None:
        """Parse only the bounded JSON request shape owned by Vertical B."""
        if not isinstance(request, str):
            return None
        try:
            value = json.loads(request)
        except (TypeError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(value, Mapping) or not {"items", "entities", "blocks", "material_data", "material"} & set(value):
            return None
        if "material" in value:
            value = _with_material_expansion(value)
        items = value.get("items", ())
        recipes = value.get("recipes", ())
        entities = value.get("entities", ())
        blocks = value.get("blocks", ())
        if isinstance(blocks, Mapping):
            blocks = (blocks,)
        material_data = value.get("material_data", ())
        if isinstance(material_data, Mapping):
            material_data = (material_data,)
        if isinstance(items, Mapping):
            items = (items,)
        if isinstance(recipes, Mapping):
            recipes = (recipes,)
        if isinstance(entities, Mapping):
            entities = (entities,)
        if (
            not isinstance(items, (list, tuple))
            or not isinstance(recipes, (list, tuple))
            or not isinstance(entities, (list, tuple))
            or not isinstance(blocks, (list, tuple))
            or not isinstance(material_data, (list, tuple))
            or not (items or entities or blocks or material_data)
        ):
            raise ProductFabricTaskContractError("Vertical B items/recipes must be sequences", code="INVALID_VERTICAL_B_REQUEST")
        normalized_items = []
        for item in items:
            if not isinstance(item, Mapping) or not isinstance(item.get("declaration_key"), str) or not isinstance(item.get("item_id"), str):
                raise ProductFabricTaskContractError("Vertical B item declaration is invalid", code="INVALID_VERTICAL_B_REQUEST")
            normalized_items.append(dict(item))
        normalized_recipes = []
        for recipe in recipes:
            if not isinstance(recipe, Mapping) or not isinstance(recipe.get("declaration_key"), str) or not isinstance(recipe.get("recipe_id"), str):
                raise ProductFabricTaskContractError("Vertical B recipe declaration is invalid", code="INVALID_VERTICAL_B_REQUEST")
            normalized_recipes.append(dict(recipe))
        normalized_entities = []
        for entity in entities:
            if not isinstance(entity, Mapping) or not isinstance(entity.get("declaration_key"), str) or not isinstance(entity.get("entity_id"), str):
                raise ProductFabricTaskContractError("Vertical D entity declaration is invalid", code="INVALID_VERTICAL_D_REQUEST")
            normalized_entities.append(dict(entity))
        normalized_blocks = []
        for block in blocks:
            if not isinstance(block, Mapping) or not all(isinstance(block.get(key), str) for key in ("declaration_key", "block_id", "vanilla_block")):
                raise ProductFabricTaskContractError("Vertical E block declaration is invalid", code="INVALID_VERTICAL_E_REQUEST")
            normalized_blocks.append(dict(block))
        normalized_data = []
        for data in material_data:
            if not isinstance(data, Mapping) or not all(isinstance(data.get(key), str) for key in ("declaration_key", "material_id", "model")):
                raise ProductFabricTaskContractError("Vertical E material data declaration is invalid", code="INVALID_VERTICAL_E_REQUEST")
            normalized_data.append(dict(data))
        return {
            "items": tuple(normalized_items),
            "recipes": tuple(normalized_recipes),
            "entities": tuple(normalized_entities),
            "blocks": tuple(normalized_blocks),
            "material_data": tuple(normalized_data),
        }


    @staticmethod
    def _parse_vertical_a_request(request: str) -> dict[str, str] | None:
        """Extract bounded Vertical A intent without capability-specific names."""
        if not isinstance(request, str):
            return None
        normalized = " ".join(request.casefold().split())
        has_block = bool(re.search(r"\bblock\b|\bbloque\b", normalized))
        has_item = bool(re.search(r"block\s*item|blockitem|item\s+asociad|recursos\s+en_us", normalized))
        has_recipe = bool(re.search(r"\brecipe\b|\brecet\w*\b|crafting", normalized))
        has_assets = bool(re.search(r"asset\w*|resource\w*|recurso\w*|blockstate|model", normalized))
        if not (has_block and has_item and has_recipe and has_assets):
            return None
        match = re.search(
            r"(?:called|named|llamad[oa])\s+[\"“']?([a-z0-9][a-z0-9 _-]{1,62}?)[\"”']?(?=\s+(?:to|for|with|including|incluyendo|,|while|preservando|preserving)|[.,]|$)",
            request,
            flags=re.IGNORECASE,
        )
        if match is None:
            return None
        display_name = " ".join(match.group(1).split()).strip(" -_")
        block_id = re.sub(r"[^a-z0-9]+", "_", display_name.casefold()).strip("_")
        if not display_name or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", block_id):
            return None
        return {
            "display_name": display_name,
            "block_id": block_id,
            "item_id": block_id,
            "recipe_id": block_id,
            "texture_strategy": "REUSE",
        }

    @staticmethod
    def _runtime_observations(namespace: str, block_id: str, item_id: str) -> list[dict[str, object]]:
        block = f"{namespace}:{block_id}"
        item = f"{namespace}:{item_id}"
        return [
            {
                "observation_id": "vertical-a-block-registry",
                "observation_type": "REGISTRY_ENTRY_PRESENT",
                "profile": "registry",
                "selector": {"kind": "registry", "registry_kind": "block", "identifier": block},
                "expected": {"present": True},
                "requirement_ids": ["$validation_id"],
                "phase": "RUNTIME",
            },
            {
                "observation_id": "vertical-a-item-registry",
                "observation_type": "REGISTRY_ENTRY_PRESENT",
                "profile": "registry",
                "selector": {"kind": "registry", "registry_kind": "item", "identifier": item},
                "expected": {"present": True},
                "requirement_ids": ["$validation_id"],
                "phase": "RUNTIME",
            },
            {
                "observation_id": "vertical-a-block-item-association",
                "observation_type": "BLOCK_ITEM_ASSOCIATION",
                "profile": "block_item_association",
                "selector": {"kind": "block_item_association", "item_id": item, "block_id": block},
                "expected": {"associated": True},
                "requirement_ids": ["$validation_id"],
                "phase": "RUNTIME",
            },
        ]

def _with_material_expansion(value: Mapping[str, Any]) -> dict[str, Any]:
    """A `material` request becomes the items, blocks and data needed to reach it in survival.

    PD Agent picks the vanilla model itself; the choice travels in the
    material data spec for the run report and is never shown to the user.
    """
    material = value["material"]
    if not isinstance(material, Mapping):
        raise ProductFabricTaskContractError("material request must be an object", code="INVALID_VERTICAL_E_REQUEST")
    try:
        expansion = expand_material(material)
    except (MaterialExpansionError, ValueError) as exc:
        raise ProductFabricTaskContractError(str(exc), code="INVALID_VERTICAL_E_REQUEST") from exc

    def listed(key: str) -> list[Any]:
        extra = value.get(key, ())
        return list((extra,) if isinstance(extra, Mapping) else extra)

    data = [{**raw, "decision": expansion.decision.to_dict()} for raw in expansion.material_data]
    return {
        **{key: item for key, item in value.items() if key != "material"},
        "items": [*expansion.items, *listed("items")],
        "blocks": [*expansion.blocks, *listed("blocks")],
        "material_data": [*data, *listed("material_data")],
    }


_LOCALE = re.compile(r"^[a-z]{2}_[a-z]{2}$")


def _translation_entries(raw: Any, namespace: str) -> list[dict[str, str]]:
    """Names in the request language as lang entries; en_us stays with the agent's sources."""
    entries = []
    for item in raw or ():
        if (
            not isinstance(item, Mapping) or not _LOCALE.fullmatch(str(item.get("locale", "")))
            or item.get("locale") == "en_us" or item.get("kind") not in {"item", "block"}
            or not re.fullmatch(r"[a-z0-9_]+", str(item.get("id", ""))) or not isinstance(item.get("name"), str)
        ):
            raise ProductFabricTaskContractError("material translation is invalid", code="INVALID_MATERIAL_DATA")
        entries.append({"locale": item["locale"], "key": f"{item['kind']}.{namespace}.{item['id']}", "value": item["name"]})
    return entries


# One biome per model biome set where its ores must appear.
_SAMPLE_BIOMES = {"overworld": "minecraft:plains", "mountains": "minecraft:jagged_peaks"}


def _material_semantics_parameters(
    data: Mapping[str, Any], namespace: str, block_ids: set[str],
) -> dict[str, Any] | None:
    """What the game must show for a material: blocks like their vanilla model, ore drops, ore features.

    Only the blocks the request declares are compared; without its ores there
    is nothing to mine, so no probe is added.
    """
    model = material_model(str(data["model"]))
    names = material_names(model, str(data["material_id"]))
    blocks = [
        {"block_id": f"{namespace}:{names[role]}", "vanilla_block_id": f"minecraft:{model.roles[role]}"}
        for role in ("ore", "deepslate_ore", "block", "raw_block")
        if role in names and names[role] in block_ids
    ]
    drop = names["raw"] if "raw" in names else names["material"]
    ore_drops = [
        {"block_id": f"{namespace}:{names[role]}", "drop_item_id": f"{namespace}:{drop}"}
        for role in ("ore", "deepslate_ore") if names[role] in block_ids
    ]
    if not ore_drops:
        return None
    return {
        "blocks": blocks,
        "ore_drops": ore_drops,
        "placed_features": [f"{namespace}:{feature}" for feature in data["placed_features"]],
        "sample_biome": _SAMPLE_BIOMES[str(data["biomes"])],
    }


def _java_class_name(identifier: str) -> str:
    return "".join(part.capitalize() for part in identifier.split("_"))


def _entity_drops(raw_drops: Any, namespace: str, item_ids_by_key: Mapping[str, str]) -> list[dict[str, Any]]:
    """Resolve declared drops to namespaced item ids (own-task keys or vanilla ids)."""
    if isinstance(raw_drops, Mapping):
        raw_drops = (raw_drops,)
    if not isinstance(raw_drops, (list, tuple)):
        raise ProductFabricTaskContractError("entity drops must be a list", code="INVALID_ENTITY")
    drops = []
    for drop in raw_drops:
        if not isinstance(drop, Mapping):
            raise ProductFabricTaskContractError("entity drop must be an object", code="INVALID_ENTITY")
        if drop.get("kind") == "capability":
            item_id = item_ids_by_key.get(drop.get("declaration_key"))
            if item_id is None:
                raise ProductFabricTaskContractError(
                    f"entity drop references an unknown item declaration: {drop.get('declaration_key')}",
                    code="MISSING_DROP_REFERENCE",
                )
            item_id = f"{namespace}:{item_id}"
        else:
            item_id = drop.get("item_id", drop.get("item"))
        drops.append({"item_id": item_id, "min": drop.get("min", 1), "max": drop.get("max", 1)})
    return drops


class ProductExecutionRunner(Protocol):
    """Product execution port used by a later application composition root."""

    def run(self, execution: ExecutionRecord, project: ProjectRecord, task: TaskRecord) -> FabricOrchestrationResult:
        ...


def _behavior_observations(
    plan: Any, requirement_ids_by_instance: Mapping[str, Any], namespace: str, requirement_ids: list[str],
) -> list[dict[str, Any]]:
    """One BEHAVIOR_SEMANTICS observation per item or block with behaviors or food."""
    owners: dict[tuple[str, str], dict[str, Any]] = {}
    for instance in plan.instances:
        if instance.definition_id not in {"fabric.behavior", "fabric.food"}:
            continue
        parameters = instance.parameters
        if instance.definition_id == "fabric.behavior":
            if not parameters.get("behaviors"):
                continue
            key = (str(parameters["owner"]), str(parameters["owner_id"]))
        else:
            key = ("item", str(parameters["item_id"]))
        entry = owners.setdefault(key, {"behaviors": [], "cooldown_ticks": 0, "food_model": "", "requirements": []})
        entry["requirements"].extend(requirement_ids_by_instance.get(instance.identity, ()))
        if instance.definition_id == "fabric.behavior":
            entry["behaviors"] = [dict(item) for item in parameters["behaviors"]]
            cooldown = parameters.get("use_cooldown_seconds")
            if isinstance(cooldown, (int, float)) and not isinstance(cooldown, bool):
                entry["cooldown_ticks"] = int(round(float(cooldown) * 20))
        else:
            entry["food_model"] = str(parameters["model"])
    observations = []
    for (owner, owner_id), entry in sorted(owners.items()):
        requirements = list(dict.fromkeys(entry.pop("requirements")))
        requirement_ids.extend(requirements)
        observations.append({
            "observation_id": f"vertical-g-behavior-semantics-{owner_id}",
            "observation_type": MinecraftObservationType.BEHAVIOR_SEMANTICS.value,
            "profile": "behavior_semantics",
            "selector": {"kind": "behavior", "owner": owner, "owner_id": f"{namespace}:{owner_id}"},
            "parameters": entry,
            "expected": {"semantics_match": True},
            "requirement_ids": requirements,
        })
    return observations


def _behavior_api_profile(profile: Any) -> str:
    try:
        return equipment_api_profile_for_platform(profile.platform_id).api_profile
    except CapabilityModelError as exc:
        raise ProductFabricTaskContractError(str(exc), code="UNSUPPORTED_PLATFORM") from exc


_TOOL_TEXTURE_PREFIX = {
    "wood": "wooden", "wooden": "wooden", "stone": "stone", "iron": "iron", "gold": "golden", "golden": "golden",
    "diamond": "diamond", "netherite": "netherite", "copper": "copper",
}
_ARMOR_TEXTURE_PREFIX = {**_TOOL_TEXTURE_PREFIX, "chain": "chainmail", "leather": "leather"}
_NAME_TEXTURES = (
    (("staff", "wand", "rod", "scepter"), "minecraft:item/blaze_rod"),
    (("orb", "pearl", "eye"), "minecraft:item/ender_pearl"),
    (("gem", "crystal", "shard"), "minecraft:item/amethyst_shard"),
    (("coin", "token"), "minecraft:item/gold_nugget"),
)


def _default_item_texture(raw: Mapping[str, Any], food: Mapping[str, Any] | None) -> str:
    """Vanilla texture for an item the request gave no look: its food, its equipment, or its name."""
    if food is not None:
        return f"minecraft:item/{str(food['model']).split(':', 1)[1]}"
    equipment = raw.get("equipment")
    if isinstance(equipment, Mapping):
        material = str(equipment.get("material", "iron"))
        if equipment.get("family") == "armor":
            slot = str(equipment.get("slot", "chestplate"))
            return f"minecraft:item/{_ARMOR_TEXTURE_PREFIX.get(material, 'iron')}_{slot}"
        subtype = str(equipment.get("subtype", "sword"))
        if subtype in {"sword", "pickaxe", "axe", "shovel", "hoe"}:
            return f"minecraft:item/{_TOOL_TEXTURE_PREFIX.get(material, 'iron')}_{subtype}"
    name = f"{raw.get('item_id', '')} {raw.get('display_name', '')}".lower()
    for words, texture in _NAME_TEXTURES:
        if any(word in name for word in words):
            return texture
    return "minecraft:item/iron_ingot"


def _without_on_eat(plan: Any) -> Any:
    kept = tuple(item for item in plan.behaviors if item["trigger"] != "on_eat")
    return replace(plan, behaviors=kept, decisions=(*plan.decisions, "on_eat dropped: the item is equipment"))


def _owned_candidate(
    definition_id: str,
    key: str,
    declaration_keys: set[str],
    owner_capability: str,
    owner_key: str,
    role: str,
    parameters: Mapping[str, Any],
) -> CapabilityCandidate:
    """A Vertical G semantic instance composed over its item or block."""
    if key in declaration_keys:
        raise ProductFabricTaskContractError(f"duplicate declaration: {key}", code="DUPLICATE_DECLARATION_KEY")
    declaration_keys.add(key)
    return CapabilityCandidate(
        definition_id=definition_id,
        declaration_key=key,
        parameters=dict(parameters),
        references=(DeclarativeCapabilityReference(capability_id=owner_capability, declaration_key=owner_key, role=role),),
    )


def _behavior_candidate(
    plan: Any,
    owner: str,
    owner_key: str,
    owner_id: str,
    declaration_keys: set[str],
    owner_capability: str,
    namespace: str,
    api_profile: str,
    source_path: str,
) -> CapabilityCandidate:
    parameters: dict[str, Any] = {
        "namespace": namespace,
        "owner": owner,
        "owner_id": owner_id,
        "behaviors": [dict(item) for item in plan.behaviors],
        "api_profile": api_profile,
        "source_path": source_path,
        "decisions": list(plan.decisions),
    }
    if plan.use_cooldown_seconds is not None:
        parameters["use_cooldown_seconds"] = plan.use_cooldown_seconds
    return _owned_candidate("fabric.behavior", f"{owner_key}-behavior", declaration_keys, owner_capability, owner_key, owner, parameters)


def plain_block_data_files(namespace: str, block_id: str) -> tuple[str, str]:
    """Loot table and pickaxe tag PD Agent writes for a plain block."""
    return (
        f"src/main/resources/data/{namespace}/loot_table/blocks/{block_id}.json",
        "src/main/resources/data/minecraft/tags/block/mineable/pickaxe.json",
    )


def _plain_block_files(namespace: str, block_id: str) -> list[Any]:
    from pd_agent.fabric.vanilla_data import VanillaDataFile

    loot_path, tag_path = plain_block_data_files(namespace, block_id)
    block = f"{namespace}:{block_id}"
    loot = {
        "type": "minecraft:block",
        "pools": [{
            "bonus_rolls": 0.0,
            "conditions": [{"condition": "minecraft:survives_explosion"}],
            "entries": [{"type": "minecraft:item", "name": block}],
            "rolls": 1.0,
        }],
        "random_sequence": f"{namespace}:blocks/{block_id}",
    }
    return [
        VanillaDataFile("pd-agent:plain-block-loot", loot_path, loot),
        VanillaDataFile("pd-agent:plain-block-tag", tag_path, {"replace": False, "values": [block]}),
    ]


def _merge_shared_tags(files: Any, project_root: Path) -> list[Any]:
    """Tag files are shared by every material of the mod: keep values already there."""
    from pd_agent.fabric.vanilla_data import VanillaDataFile

    merged = []
    for item in files:
        target = Path(project_root) / item.target
        if "/tags/" in item.target and target.is_file():
            try:
                existing = json.loads(target.read_text(encoding="utf-8")).get("values", [])
            except (OSError, ValueError, AttributeError):
                existing = []
            values = list(dict.fromkeys([*existing, *item.content["values"]]))
            item = VanillaDataFile(item.source, item.target, {"replace": False, "values": values})
        merged.append(item)
    return merged


def _write_translations(entries: Any, namespace: str, project_root: Path) -> None:
    """Lang files for the request language, merged over any existing entries."""
    by_locale: dict[str, dict[str, str]] = {}
    for entry in entries:
        by_locale.setdefault(str(entry["locale"]), {})[str(entry["key"])] = str(entry["value"])
    for locale, values in by_locale.items():
        if not _LOCALE.fullmatch(locale) or not re.fullmatch(r"[a-z0-9_]+", namespace):
            continue
        target = project_root / "src/main/resources/assets" / namespace / "lang" / f"{locale}.json"
        current: dict[str, Any] = {}
        if target.is_file():
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                current = loaded if isinstance(loaded, dict) else {}
            except ValueError:
                current = {}
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({**current, **values}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _armor_look_parameters(assets: Mapping[str, Any], namespace: str, item_id: str, slot: str, material: str) -> dict[str, Any]:
    """A tinted armor piece also looks tinted when worn.

    Worn armor is drawn from the material's equipment asset, not from the item
    icon, so the piece gets a material copied from the vanilla one with its own
    asset `<ns>:<material word>` and worn textures tinted from the vanilla ones.
    """
    asset = item_id.removesuffix(f"_{slot}") or item_id
    vanilla = {"chain": "chainmail"}.get(material, material)
    tint = {"texture_strategy": "DERIVE", "tint": assets["tint"]}
    textures = {}
    for key, layer in (("equipment_texture", "humanoid"), ("equipment_leggings_texture", "humanoid_leggings")):
        textures[key] = {
            **_derived_texture_parameters(
                {**tint, "texture_reference": f"minecraft:entity/equipment/{layer}/{vanilla}"},
                namespace, f"entity/equipment/{layer}", asset,
            ),
            "layer": layer,
        }
    return {
        "equipment_asset": {
            "asset_id": f"{namespace}:{asset}",
            "asset_path": f"src/main/resources/assets/{namespace}/equipment/{asset}.json",
        },
        **textures,
    }


def _derived_texture_parameters(assets: Mapping[str, Any], namespace: str, kind: str, identifier: str) -> dict[str, Any]:
    """DERIVE + tint: PD Agent writes `<ns>:<kind>/<id>` from a vanilla texture before the agent runs."""
    from pd_agent.fabric.textures import TextureError, parse_tint, vanilla_texture_entry

    source = assets.get("texture_reference")
    tint = assets.get("tint")
    try:
        vanilla_texture_entry(str(source))
        parse_tint(tint)
    except TextureError as exc:
        raise ProductFabricTaskContractError(f"derived texture is invalid: {exc}", code="INVALID_ITEM_ASSETS") from None
    return {
        "texture_strategy": "DERIVE",
        "texture_source": source,
        "tint": tint.upper(),
        "texture_reference": f"{namespace}:{kind}/{identifier}",
        "texture_path": f"src/main/resources/assets/{namespace}/textures/{kind}/{identifier}.png",
    }


@dataclass(slots=True)
class FabricProductExecutionRunner:
    """Adapt product records to the existing Fabric orchestration boundary."""

    orchestrator: FabricNormalOrchestrator
    resolver: ProductFabricTaskContractResolver = field(default_factory=ProductFabricTaskContractResolver)
    inspector: object | None = None

    def _inspect_and_resolve(self, project: ProjectRecord, task: TaskRecord) -> FabricTaskContract:
        inspector = self.inspector
        if inspector is None:
            from pd_agent.project import ProjectInspector

            inspector = ProjectInspector()
        snapshot = inspector.inspect(Path(project.workspace_ref))
        return self.resolver.resolve(project, task, snapshot)

    def preflight(self, project: ProjectRecord, task: TaskRecord) -> FabricTaskContract:
        """Resolve the contract before Product creates an execution record."""
        return self._inspect_and_resolve(project, task)

    def run(
        self,
        execution: ExecutionRecord,
        project: ProjectRecord,
        task: TaskRecord,
        *,
        contract: FabricTaskContract | None = None,
    ) -> FabricOrchestrationResult:
        if execution.execution_id != execution.run_id:
            raise ProductFabricTaskContractError("execution_id must equal run_id")
        if task.project_id != project.project_id or execution.task_id != task.task_id:
            raise ProductFabricTaskContractError("product ownership is invalid")
        inspector = self.inspector
        if inspector is None:
            from pd_agent.project import ProjectInspector

            inspector = ProjectInspector()
        snapshot = inspector.inspect(Path(project.workspace_ref))
        contract = contract or self.resolver.resolve(project, task, snapshot)
        self._prepare_derived_textures(contract, snapshot)
        self._prepare_material_data(contract, snapshot)
        self._prepare_plain_blocks(contract, snapshot)
        return self.orchestrator.run(contract, snapshot.project_root, run_id=execution.run_id)

    def _vanilla_search_roots(self) -> list[Path]:
        return [Path(root) for root in (getattr(self.orchestrator, "gradle_user_home", None), Path.home() / ".gradle") if root]

    def _prepare_material_data(self, contract: FabricTaskContract, snapshot: Any) -> None:
        """Write the data files each material copies from its vanilla model (worldgen, loot, recipes, tags)."""
        from pd_agent.fabric.textures import find_vanilla_jars
        from pd_agent.fabric.vanilla_data import materialize_vanilla_data, vanilla_material_data

        specs = [item.spec for item in getattr(contract, "validation_requirements", ()) if item.spec.get("profile") == "vertical_e_data_v1"]
        if not specs:
            return
        platform = getattr(contract, "environment_constraints", None)
        jars = find_vanilla_jars(str(getattr(platform, "minecraft_version", "") or ""), self._vanilla_search_roots())
        for spec in specs:
            files = vanilla_material_data(
                str(spec["model"]), str(spec["namespace"]), str(spec["material_id"]), jars,
                tuple(spec.get("equipment") or ()),
            )
            materialize_vanilla_data(_merge_shared_tags(files, snapshot.project_root), snapshot.project_root)
            _write_translations(spec.get("translations") or (), str(spec["namespace"]), Path(snapshot.project_root))

    def _prepare_plain_blocks(self, contract: FabricTaskContract, snapshot: Any) -> None:
        """Self-drop loot table and pickaxe tag of every plain block."""
        from pd_agent.fabric.vanilla_data import materialize_vanilla_data

        for item in getattr(contract, "validation_requirements", ()):
            spec = item.spec
            if spec.get("profile") != "vertical_e_block_v1" or spec.get("role") != "plain":
                continue
            files = _plain_block_files(str(spec["namespace"]), str(spec["block_id"]))
            materialize_vanilla_data(_merge_shared_tags(files, snapshot.project_root), snapshot.project_root)

    def _prepare_derived_textures(self, contract: FabricTaskContract, snapshot: Any) -> None:
        """Write tinted textures the contract asks for; the model cannot produce PNG bytes."""
        from pd_agent.fabric.textures import derived_texture_specs, materialize_derived_textures

        if not derived_texture_specs(contract):
            return
        platform = getattr(contract, "environment_constraints", None)
        minecraft_version = str(getattr(platform, "minecraft_version", "") or "")
        roots = self._vanilla_search_roots()
        materialize_derived_textures(
            contract,
            snapshot.project_root,
            minecraft_version=minecraft_version,
            search_roots=roots,
        )


__all__ = [
    "FabricProductExecutionRunner",
    "ProductExecutionRunner",
    "ProductFabricTaskContractError",
    "ProductFabricTaskContractResolver",
]
