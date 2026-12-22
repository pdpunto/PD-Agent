"""Deterministic pre-code knowledge need derivation for v0.7 I11."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any, Mapping, Sequence

from .models import KnowledgeEnvironment, KnowledgeNeed, KnowledgeType


class PreCodePhase(StrEnum):
    """Lifecycle boundary used by pre-code preparation."""

    PRE_FIRST_EDIT = "PRE_FIRST_EDIT"
    FIRST_EDIT = "FIRST_EDIT"


@dataclass(frozen=True, slots=True)
class PreCodeDerivation:
    """Needs plus deterministic reasons, ready for later trace persistence."""

    needs: tuple[KnowledgeNeed, ...]
    reasons: tuple[str, ...] = ()
    phase: PreCodePhase = PreCodePhase.PRE_FIRST_EDIT


@dataclass(slots=True)
class FirstEditTracker:
    """Recognize the first effective mutation without coupling to a tool name."""

    phase: PreCodePhase = PreCodePhase.PRE_FIRST_EDIT

    def observe(self, *, changed: bool, mutation: bool = True) -> PreCodePhase:
        if self.phase == PreCodePhase.PRE_FIRST_EDIT and changed and mutation:
            self.phase = PreCodePhase.FIRST_EDIT
        return self.phase

    @property
    def first_edit_seen(self) -> bool:
        return self.phase == PreCodePhase.FIRST_EDIT


_CAPABILITIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("registries", ("registry", "registries")),
    ("items", ("item", "items")),
    ("blocks", ("block", "blocks")),
    ("data_components", ("data component", "data components", "component")),
    ("block_entities", ("block entity", "block entities")),
    ("inventories", ("inventory", "inventories")),
    ("persistence", ("persist", "persistence", "reopen")),
    ("commands", ("command", "commands")),
    ("events", ("event", "events")),
    ("tags", ("tag", "tags")),
    ("recipes", ("recipe", "recipes", "crafting")),
    ("loot", ("loot", "loot table")),
)
_SYMBOL = re.compile(r"\b(?:[A-Z][A-Za-z0-9_]*\.)+[A-Z][A-Za-z0-9_]*\b")

_VERTICAL_A_DOMAINS: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_a_composition", KnowledgeType.CAPABILITY, ("composition", "composed", "capability")),
    ("block_registration", KnowledgeType.API, ("block", "registry", "register")),
    ("block_item", KnowledgeType.PATTERN, ("block item", "blockitem", "associated item")),
    ("blockstate_asset", KnowledgeType.PATTERN, ("blockstate", "block state")),
    ("block_model_asset", KnowledgeType.PATTERN, ("block model", "model")),
    ("item_model_asset", KnowledgeType.PATTERN, ("item model",)),
    ("texture_reference", KnowledgeType.PATTERN, ("texture", "asset strategy", "resource")),
    ("recipe_resource", KnowledgeType.CONCEPT, ("recipe", "crafting")),
)

_VERTICAL_B_DOMAINS: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_b_items", KnowledgeType.CAPABILITY, ("item", "standalone", "capability")),
    ("item_registration", KnowledgeType.API, ("item", "registry", "register")),
    ("item_settings", KnowledgeType.PATTERN, ("settings", "item settings")),
    ("item_assets", KnowledgeType.PATTERN, ("item assets", "item model", "texture", "lang")),
    ("item_resource", KnowledgeType.PATTERN, ("resource", "assets")),
    ("recipe_resource", KnowledgeType.CONCEPT, ("recipe", "crafting", "data-driven")),
    ("recipe_ingredients", KnowledgeType.PATTERN, ("ingredient", "vanilla", "cross-item", "reference")),
    ("platform_versioning", KnowledgeType.CONCEPT, ("version", "platform", "fabric")),
)

_VERTICAL_C_DOMAINS: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_c_composition", KnowledgeType.CAPABILITY, ("tool", "weapon", "armor", "composition")),
    ("item_registration", KnowledgeType.API, ("item", "registry", "register")),
    ("tool_semantics", KnowledgeType.API, ("tool", "pickaxe", "axe", "shovel", "hoe", "mining")),
    ("weapon_semantics", KnowledgeType.API, ("weapon", "sword", "attack damage", "attack speed")),
    ("armor_semantics", KnowledgeType.API, ("armor", "helmet", "chestplate", "leggings", "boots")),
    ("equipment_materials", KnowledgeType.CONCEPT, ("material", "repair", "durability")),
    ("equipment_assets_recipes", KnowledgeType.PATTERN, ("item model", "texture", "lang", "recipe")),
    ("equipment_platform_api", KnowledgeType.CONCEPT, ("version", "platform", "mappings")),
)


_VERTICAL_E_DOMAINS: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_e_composition", KnowledgeType.CAPABILITY, ("material", "ore", "storage block", "composition")),
    ("material_block_registration", KnowledgeType.API, ("block", "registry", "register", "experience")),
    ("material_block_assets", KnowledgeType.PATTERN, ("blockstate", "block model", "item definition", "lang")),
    ("material_world_generation", KnowledgeType.API, ("ore", "world generation", "biome", "placed feature")),
    ("item_registration", KnowledgeType.API, ("item", "registry", "register", "creative tab")),
    ("item_assets", KnowledgeType.PATTERN, ("item assets", "item model", "texture", "lang")),
    ("recipe_ingredients", KnowledgeType.PATTERN, ("ingredient", "vanilla", "cross-item", "reference")),
    ("platform_versioning", KnowledgeType.CONCEPT, ("version", "platform", "fabric")),
)


_VERTICAL_D_DOMAINS: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_d_composition", KnowledgeType.CAPABILITY, ("entity", "mob", "composition", "client entrypoint")),
    ("entity_registration", KnowledgeType.API, ("entity type", "registry", "register", "builder")),
    ("entity_attributes", KnowledgeType.API, ("attributes", "health", "speed", "damage", "armor")),
    ("entity_rendering", KnowledgeType.API, ("renderer", "client", "texture")),
    ("entity_drops", KnowledgeType.PATTERN, ("loot table", "drops")),
    ("spawn_egg", KnowledgeType.PATTERN, ("spawn egg", "item model", "lang")),
    ("natural_spawn", KnowledgeType.API, ("spawn", "biome", "weight")),
    ("entity_platform_api", KnowledgeType.CONCEPT, ("version", "platform", "mappings")),
)


_VERTICAL_G_CORE: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("vertical_g_composition", KnowledgeType.CAPABILITY, ("behavior", "food", "composition")),
    ("behavior_hooks", KnowledgeType.API, ("hook", "trigger", "override")),
    ("behavior_actions", KnowledgeType.API, ("action", "effect", "heal", "lightning")),
    ("item_registration", KnowledgeType.API, ("item", "registry", "register", "creative tab")),
    ("behavior_platform_api", KnowledgeType.CONCEPT, ("version", "platform", "mappings", "imports")),
)
_VERTICAL_G_EXTRA: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...] = (
    ("food_components", KnowledgeType.API, ("food", "consumable", "nutrition")),
    ("material_block_registration", KnowledgeType.API, ("block", "registry", "register")),
    ("equipment_platform_api", KnowledgeType.CONCEPT, ("tool", "weapon", "armor", "platform")),
    ("material_block_assets", KnowledgeType.PATTERN, ("blockstate", "block model", "item definition", "lang")),
    ("item_assets", KnowledgeType.PATTERN, ("item assets", "item model", "texture", "lang")),
    ("recipe_ingredients", KnowledgeType.PATTERN, ("ingredient", "vanilla", "cross-item", "reference")),
)


@dataclass(frozen=True, slots=True)
class PreCodeKnowledgeNeedDeriver:
    """Derive a small, repeatable set of needs from legitimate task signals."""

    max_needs: int = 8

    def __post_init__(self) -> None:
        if not 1 <= self.max_needs <= 8:
            raise ValueError("max_needs must be between 1 and 8")

    def derive(
        self,
        task_text: str,
        environment: KnowledgeEnvironment,
        *,
        capability_signals: Sequence[str] = (),
        metadata: Mapping[str, Any] | None = None,
    ) -> PreCodeDerivation:
        if not isinstance(task_text, str) or not task_text.strip():
            return PreCodeDerivation(())
        metadata = metadata or {}
        text = " ".join((task_text, *[str(signal) for signal in capability_signals],
                         *[str(value) for value in metadata.values() if isinstance(value, str)])).casefold()
        if self._is_vertical_g(text):
            return self._derive_vertical_g(environment, text)
        # Structured verticals (E, D, C) carry unambiguous capability markers and
        # are checked first: a material contract also mentions blocks, BlockItem,
        # recipes and models, which the loose Vertical A wording test would match.
        if self._is_vertical_e(text):
            # Only the vanilla blocks the request copies are served as examples.
            vanilla = tuple(sorted(set(re.findall(r'"vanilla_block"\s*:\s*"([a-z_]+)"', text))))
            domains = tuple((domain, kind, (*hints, *(f"vanilla:{block}" for block in vanilla))) for domain, kind, hints in _VERTICAL_E_DOMAINS)
            if self._is_vertical_c(text):
                domains = tuple(
                    ("equipment_platform_api", KnowledgeType.CONCEPT, ("tool", "weapon", "armor", "platform"))
                    if domain == "platform_versioning" else (domain, kind, hints)
                    for domain, kind, hints in domains
                )
            return self._derive_domains(environment, "vertical-e", "Vertical E", domains)
        if self._is_vertical_d(text):
            # Only the vanilla bases the request uses, so the served snippets fit the context budget.
            bases = tuple(sorted(set(re.findall(r'"base"\s*:\s*"(zombie|spider|pig|cow)"', text))))
            domains = tuple((domain, kind, (*hints, *(f"base:{base}" for base in bases))) for domain, kind, hints in _VERTICAL_D_DOMAINS)
            if self._is_vertical_c(text):
                # Mixed request: entity imports also ride on entity_registration, so the
                # eighth slot carries the equipment API instead.
                domains = tuple(
                    ("equipment_platform_api", KnowledgeType.CONCEPT, ("tool", "weapon", "armor", "platform"))
                    if domain == "entity_platform_api" else (domain, kind, hints)
                    for domain, kind, hints in domains
                )
            return self._derive_domains(environment, "vertical-d", "Vertical D", domains)
        if self._is_vertical_c(text):
            return self._derive_vertical_c(environment)
        if self._is_vertical_a(text):
            return self._derive_vertical_a(environment)
        if self._is_vertical_b(text):
            return self._derive_vertical_b(environment)
        capabilities = [capability for capability, aliases in _CAPABILITIES
                        if any(re.search(rf"\b{re.escape(alias)}\b", text) for alias in aliases)]
        needs: list[KnowledgeNeed] = []
        reasons: list[str] = []
        for capability in capabilities:
            for kind in (KnowledgeType.API, KnowledgeType.PATTERN, KnowledgeType.CAPABILITY):
                if len(needs) >= self.max_needs:
                    break
                needs.append(KnowledgeNeed(
                    id=f"pre-code:{capability}:{kind.value.casefold()}",
                    type=kind,
                    query=capability,
                    environment=environment,
                    hints=(capability,),
                    version_sensitive=True,
                ))
                reasons.append(f"capability signal: {capability}")
            if len(needs) >= self.max_needs:
                break

        for symbol in _SYMBOL.findall(task_text):
            if len(needs) >= self.max_needs:
                break
            needs.append(KnowledgeNeed(
                id=f"pre-code:symbol:{symbol}", type=KnowledgeType.SYMBOL,
                query=symbol, environment=environment, hints=(symbol,), version_sensitive=True,
            ))
            reasons.append(f"explicit symbol signal: {symbol}")

        unique: dict[tuple[str, str, str], KnowledgeNeed] = {}
        for need in needs:
            key = (need.type.value, need.query.casefold(), repr(need.environment.to_dict()))
            unique.setdefault(key, need)
        ordered = tuple(unique.values())[: self.max_needs]
        return PreCodeDerivation(ordered, tuple(reasons[:len(ordered)]))

    @staticmethod
    def _is_vertical_a(text: str) -> bool:
        return (
            bool(re.search(r"\bblock\b|\bbloque\b", text))
            and bool(re.search(r"block item|blockitem|associated item|item asociado", text))
            and bool(re.search(r"recipe|receta|crafting|craftable", text))
            and bool(re.search(r"asset|assets|resource|recursos|blockstate|model", text))
        )

    @staticmethod
    def _is_vertical_e(text: str) -> bool:
        return bool(re.search(r"fabric\.material_(?:block|data)\b|\"(?:blocks|material_data)\"\s*:", text))

    @staticmethod
    def _is_vertical_g(text: str) -> bool:
        return bool(re.search(r"fabric\.(?:behavior|food)\b|\"(?:behaviors|food)\"\s*:", text))

    def _derive_vertical_g(self, environment: KnowledgeEnvironment, text: str) -> PreCodeDerivation:
        """Behavior domains first, then what the same request also needs (food, blocks, equipment), up to eight."""
        triggers = sorted(set(re.findall(r'"trigger"\s*:\s*"(on_[a-z]+)"', text)))
        actions = sorted(set(re.findall(r'"action"\s*:\s*"([a-z_]+)"', text)))
        vanilla = sorted(set(re.findall(r'"vanilla_block"\s*:\s*"([a-z_]+)"', text)))
        wanted = {
            "food_components": bool(re.search(r"fabric\.food\b|\"food\"\s*:|on_eat", text)),
            "material_block_registration": self._is_vertical_e(text),
            "material_block_assets": self._is_vertical_e(text),
            "equipment_platform_api": self._is_vertical_c(text),
        }
        domains = list(_VERTICAL_G_CORE)
        for domain, kind, hints in _VERTICAL_G_EXTRA:
            if len(domains) == self.max_needs:
                break
            if wanted.get(domain, True):
                domains.append((domain, kind, hints))
        extra = {
            "behavior_hooks": tuple(f"trigger:{trigger}" for trigger in triggers),
            "behavior_actions": tuple(f"action:{action}" for action in actions),
            "material_block_registration": tuple(f"vanilla:{block}" for block in vanilla),
        }
        domains = [(domain, kind, (*hints, *extra.get(domain, ()))) for domain, kind, hints in domains]
        return self._derive_domains(environment, "vertical-g", "Vertical G", tuple(domains[: self.max_needs]))

    @staticmethod
    def _is_vertical_d(text: str) -> bool:
        return bool(re.search(r"fabric\.entity\b|\"entities\"\s*:", text))

    @staticmethod
    def _derive_domains(
        environment: KnowledgeEnvironment,
        prefix: str,
        label: str,
        domains: tuple[tuple[str, KnowledgeType, tuple[str, ...]], ...],
    ) -> PreCodeDerivation:
        needs = tuple(
            KnowledgeNeed(
                id=f"pre-code:{prefix}:{domain}",
                type=need_type,
                query=domain,
                environment=environment,
                hints=(domain, *hints),
                version_sensitive=True,
            )
            for domain, need_type, hints in domains
        )
        return PreCodeDerivation(needs, tuple(f"{label} knowledge domain: {domain}" for domain, _, _ in domains))

    @staticmethod
    def _is_vertical_c(text: str) -> bool:
        return bool(re.search(r"fabric\.(?:tool|weapon|armor)\b|\"equipment\"\s*:", text))

    @staticmethod
    def _derive_vertical_c(environment: KnowledgeEnvironment) -> PreCodeDerivation:
        needs = tuple(
            KnowledgeNeed(
                id=f"pre-code:vertical-c:{domain}",
                type=need_type,
                query=domain,
                environment=environment,
                hints=(domain, *hints),
                version_sensitive=True,
            )
            for domain, need_type, hints in _VERTICAL_C_DOMAINS
        )
        return PreCodeDerivation(needs, tuple(f"Vertical C knowledge domain: {domain}" for domain, _, _ in _VERTICAL_C_DOMAINS))

    @staticmethod
    def _is_vertical_b(text: str) -> bool:
        return (
            bool(re.search(r"fabric\.item(?:_assets)?|standalone item", text))
            and bool(re.search(r"fabric\.recipe|\brecipe\b|\brecipes\b", text))
        )

    @staticmethod
    def _derive_vertical_a(environment: KnowledgeEnvironment) -> PreCodeDerivation:
        needs = tuple(
            KnowledgeNeed(
                id=f"pre-code:vertical-a:{domain}",
                type=need_type,
                query=domain,
                environment=environment,
                hints=(domain, *hints),
                version_sensitive=True,
            )
            for domain, need_type, hints in _VERTICAL_A_DOMAINS
        )
        return PreCodeDerivation(needs, tuple(f"Vertical A knowledge domain: {domain}" for domain, _, _ in _VERTICAL_A_DOMAINS))

    @staticmethod
    def _derive_vertical_b(environment: KnowledgeEnvironment) -> PreCodeDerivation:
        needs = tuple(
            KnowledgeNeed(
                id=f"pre-code:vertical-b:{domain}",
                type=need_type,
                query=domain,
                environment=environment,
                hints=(domain, *hints),
                version_sensitive=True,
            )
            for domain, need_type, hints in _VERTICAL_B_DOMAINS
        )
        return PreCodeDerivation(needs, tuple(f"Vertical B knowledge domain: {domain}" for domain, _, _ in _VERTICAL_B_DOMAINS))
