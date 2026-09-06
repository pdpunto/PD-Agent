# PD Agent v0.12 / M3 - Vertical C Design

## Status

`DESIGN - VERTICAL C READY FOR RFC`

This document is a product and acceptance boundary for Tools, Weapons and
Armor. It does not define implementation schemas, algorithms, method
signatures or a file-by-file implementation plan.

Baseline for this delta: `af6b64761c6d9e361770c94cc35550f1b2e3c216`.

Accepted prior states:

- `V0_12_M3_VERTICAL_A_CLOSED_PASS`
- `V0_12_M3_VERTICAL_B_CLOSED_PASS`
- `V0_12_M3_VERTICAL_C_CAPABILITY_REALITY_AUDIT_COMPLETE`

## Scope

Vertical C adds the minimum Alpha capability surface needed to state that PD
Agent can create basic Tools, Weapons and Armor on the certified Fabric
platforms:

- one semantic Tool family;
- one semantic Weapon family;
- one semantic Armor family;
- parameterized subtypes within those families;
- composition with the existing item, item-assets and recipe capabilities;
- static validation, artifact expectations and structured runtime semantic
  evidence;
- the existing repair, currentness, reconciliation and completion lifecycle.

The certified platforms remain Fabric/Minecraft 1.21.11 and Fabric/Minecraft
26.2. Fabric/Minecraft 26.1.2 remains target-only and is not certified.

## Accepted Prior Reality

The repository already provides the reusable foundations:

- `CapabilityRegistry`, `CapabilityPlanner`, typed references and multiple
  capability instances;
- `fabric.item`, `fabric.item_assets` and `fabric.recipe`;
- parameterized Vertical B product resolution;
- Brain knowledge selection with an unchanged `max_needs = 8` bound;
- PRE_BUILD, BuildRunner, ArtifactValidator, runtime observations,
  TaskProgressLedger, failure reconciliation and CompletionGate;
- `REGISTRY_ENTRY_PRESENT` and `RECIPE_LOADED` runtime evidence.

The reality audit also found that no productive semantic Tool, Weapon or Armor
capability exists yet. The existing item settings are not a Tool/Weapon/Armor
contract, and registry presence alone does not prove semantic behavior.

## Product Behavior

For a valid composed request, PD Agent must be able to produce one current
project state containing Tool, Weapon and Armor items, their required assets
and recipes, with authoritative identity on the underlying `fabric.item`
instances. A complete result requires current PRE_BUILD, BUILD, ARTIFACT and
runtime evidence for all required obligations. Delivery and product success
remain downstream of the existing CompletionGate.

The product claim is basic functional capability, not a complete combat,
mining or client-rendering system.

## Capability Semantic Split

The semantic split is:

- `fabric.tool`: mining-oriented item semantics, with a bounded subtype;
- `fabric.weapon`: combat-oriented item semantics, with a bounded subtype;
- `fabric.armor`: equippable protection item semantics, with a bounded slot.

Pickaxe, axe, shovel and hoe are Tool subtypes, not separate capabilities.
Sword is the minimum Weapon representative. Helmet, chestplate, leggings and
boots are Armor slot values, not separate capabilities. This split reflects
different runtime meanings while avoiding capability proliferation.

No second item capability or item identity is introduced.

## Identity and Composition

Every Vertical C instance composes over exactly one authoritative
`fabric.item` instance:

`fabric.tool -> fabric.item`

`fabric.weapon -> fabric.item`

`fabric.armor -> fabric.item`

`fabric.item` owns registration identity. Vertical C owns only the additional
semantic contract. `fabric.item_assets` and `fabric.recipe` may reference the
same typed item instances. Declaration keys, typed references, cross-item
references, multiple instances and deterministic planner ordering are reused.

A single composed request must be planned as one coherent composition. No
fixture-specific adapter, material-name hardcode or duplicate registration is
part of this design.

## Tool Contract

Alpha Tools are mining-oriented items with a bounded subtype. The contract
must support pickaxe, axe, shovel and hoe as subtype values when they share
the same semantic boundary; acceptance needs only one representative subtype,
pickaxe by default. The remaining subtypes are contractually supported when
the same bounded semantics apply, not as separate pipelines.

Tool MUST behavior:

- identify the Tool family and valid subtype;
- use a supported platform material/tier reference;
- carry durability when required by the selected platform contract;
- carry the minimum mining capability/tier and speed semantics needed to
  distinguish a Tool from a plain Item;
- carry a valid repair reference when the platform contract requires one;
- expose structured runtime evidence for the selected subtype and MUST
  properties.

Tool attack fallback properties are not a separate combat contract. They are
only included if the selected platform requires them for the basic Tool
meaning; otherwise they remain outside Alpha.

## Weapon Contract

Weapons are a separate semantic family because their primary purpose is
combat rather than mining. The minimum representative is a sword-like subtype.

Weapon MUST behavior:

- identify the Weapon family and valid subtype;
- use a supported platform material/tier reference where required;
- carry durability when required;
- carry attack damage and attack speed semantics;
- carry a valid repair reference when required;
- expose structured runtime evidence for Weapon semantics and MUST attack
  properties.

No generic combat attribute system or gameplay simulation is required.

## Armor Contract

Armor MUST represent all four bounded slots contractually:

- helmet;
- chestplate;
- leggings;
- boots.

The minimum live acceptance may use one representative, preferably helmet,
because slot is a bounded parameter and the four slots do not constitute
different product pipelines. The RFC must confirm that the platform evidence
supports this equivalence.

Armor MUST behavior:

- identify the Armor family and valid slot;
- use a supported platform armor material/reference where required;
- carry durability when required;
- carry the minimum defense semantics required by the platform contract;
- carry a valid repair reference when required;
- expose structured runtime evidence for the selected slot and MUST armor
  properties.

Toughness, knockback resistance and enchantability are not presumed mandatory
until the RFC confirms their minimum platform contract. They are bounded
properties that may be represented for supported materials.

Custom rendering and client-side equipment presentation are not required for
basic Armor acceptance.

## Property Classification

| Family | Property | Classification |
| --- | --- | --- |
| Tool | family and subtype | MUST |
| Tool | supported material/tier reference | MUST |
| Tool | durability when platform-required | MUST |
| Tool | minimum mining capability/tier | MUST |
| Tool | minimum mining speed | MUST |
| Tool | repair reference when platform-required | MUST |
| Tool | enchantability | SHOULD, subject to RFC confirmation |
| Tool | all four subtype regression cases | SHOULD |
| Weapon | family and sword-like subtype | MUST |
| Weapon | supported material/reference | MUST |
| Weapon | durability when platform-required | MUST |
| Weapon | attack damage | MUST |
| Weapon | attack speed | MUST |
| Weapon | repair reference when platform-required | MUST |
| Weapon | enchantability | SHOULD, subject to RFC confirmation |
| Armor | family and four bounded slots | MUST |
| Armor | supported material/reference | MUST |
| Armor | valid equip slot | MUST |
| Armor | durability when platform-required | MUST |
| Armor | minimum defense | MUST |
| Armor | repair reference when platform-required | MUST |
| Armor | toughness | SHOULD, subject to RFC confirmation |
| Armor | knockback resistance | SHOULD, subject to RFC confirmation |
| Armor | enchantability | SHOULD, subject to RFC confirmation |
| Armor | individually tested four-slot regression | SHOULD |

The RFC may move a property only when targeted API research demonstrates that
the current classification is technically impossible or semantically
unnecessary. No final API field names are selected here.

## Material Decision

Alpha MUST reference an existing supported platform material or tier. A repair
ingredient may be a vanilla item or a typed reference to an item created by the
same task when the platform contract permits it.

Custom Tool materials, custom Armor materials and a generic material framework
are POST-ALPHA. This design does not create a material schema or framework.

## Assets Contract

Vertical C reuses `fabric.item_assets` for language, item model and texture
reference/path obligations. Assets prove that the item can be packaged and
identified; they do not prove client rendering correctness.

If a platform requires a minimum Armor equipment asset for functional loading,
the RFC must define that requirement as a conceptual obligation. The exact
resource shape remains RFC work. Advanced/custom armor rendering is
POST-ALPHA.

## Recipe Contract

Vertical C reuses `fabric.recipe` exclusively. Recipes may output Tool, Weapon
or Armor item instances and may use vanilla items or typed references to
own-task items as ingredients. There is no second recipe subsystem.

`RECIPE_LOADED` remains the reusable load evidence. Recipe load does not by
itself prove Tool, Weapon or Armor semantics.

## PRE_BUILD Requirements

PRE_BUILD must fail closed, before build when reasonably deterministic, for:

- invalid family or subtype;
- missing required properties;
- incompatible properties;
- invalid material or tier reference;
- invalid repair reference;
- invalid Armor slot;
- missing referenced `fabric.item`;
- inconsistent asset or recipe references.

PRE_BUILD validates the product contract and bounded resource expectations. It
does not replace the compiler, build failure normalizer or runtime semantic
validation, and this document does not define failure codes or algorithms.

## Runtime Semantic Evidence

`REGISTRY_ENTRY_PRESENT` remains necessary but is insufficient. Vertical C
runtime acceptance must additionally provide structured semantic evidence:

- Tool: expected family/subtype and relevant MUST mining properties;
- Weapon: expected family/subtype and relevant MUST attack properties;
- Armor: expected family, slot and relevant MUST armor properties.

The evidence must be tied to the current artifact, task contract, source/build
revision and stable requirement IDs. No gameplay simulation, mining
simulation, combat simulation, automated equipping or client automation is
required. The probe name and serialized schema are RFC/06 work.

## Platform Equivalence

### Fabric/Minecraft 1.21.11

The product must use the supported remapped/Yarn platform profile and its
version-compatible Brain context. The exact APIs, constructors and component
details are not fixed by this DESIGN.

### Fabric/Minecraft 26.2

The product must use the supported unobfuscated/no-Yarn profile, Java 25 and
its version-compatible Brain context. The current repository has bounded
registry, association and recipe runtime evidence, but no proven semantic
Tool/Weapon/Armor probe. Targeted research and a later bounded Harness delta
are prerequisites.

The observable product behavior must be equivalent across the two certified
platforms even where source APIs, mappings and resource details differ.

26.1.2 is not certified.

## Brain

Brain must provide bounded, provenance-backed knowledge for:

- Tool semantics and supported subtypes;
- Weapon semantics and supported subtypes;
- Armor semantics and bounded slots;
- material and repair references;
- version-specific APIs and resource conventions for both certified profiles;
- semantic failure repair where later evidence requires it.

The existing single Brain remains authoritative and `max_needs = 8` remains
unchanged. If RFC/tests demonstrate that the minimum three-family contract
cannot be represented without semantic loss within eight needs, work stops and
returns to Direction; no second Brain or silent bound change is permitted.

## Failure and Repair

Vertical C reuses FailureFact normalization, Semantic Repair,
FailureReconciler, currentness, TaskProgressLedger and CompletionGate. It must
recognize structured failures for invalid references, invalid Tool/Weapon/
Armor configuration, build/API mismatch and runtime semantic mismatch.

The repair loop remains:

`failure -> compatible knowledge -> mutation -> PRE_BUILD/rebuild -> artifact
revalidation -> runtime revalidation -> reconciliation`

Repair never resolves a failure without later current authoritative PASS
evidence. Failure correlation remains narrow to the affected requirement IDs.

## Positive Acceptance

The minimum mandatory composed acceptance creates, in one task:

- one representative Tool, preferably pickaxe;
- one sword-like Weapon;
- one representative Armor item, preferably helmet;
- supported material/reference data;
- authoritative `fabric.item` identities;
- `fabric.item_assets` obligations;
- `fabric.recipe` obligations;
- typed and cross-item references;
- `REGISTRY_ENTRY_PRESENT` evidence;
- `RECIPE_LOADED` evidence;
- structured semantic runtime evidence for all three families;
- current PRE_BUILD, build, artifact and CompletionGate evidence.

The acceptance is one composition, not three unrelated requests. It must prove
that the underlying item identity is reused and that Delivery cannot precede
CompletionGate PASS.

## Negative Acceptance

The minimum negative matrix must fail closed for:

- nonexistent or incompatible material/reference;
- invalid Tool semantics;
- invalid Weapon semantics;
- invalid Armor slot/configuration;
- missing referenced `fabric.item`;
- semantic runtime mismatch.

For a runtime mismatch, CompletionGate must remain non-complete until current
repair/revalidation evidence reconciles the affected requirement.

## MUST / SHOULD / POST-ALPHA

### MUST

- `fabric.tool`, `fabric.weapon` and `fabric.armor` semantic surfaces;
- reuse of authoritative `fabric.item` identity and registration;
- one bounded Tool subtype and sword-like Weapon acceptance;
- all four Armor slots represented contractually;
- required material/reference and repair semantics;
- required assets and recipes through existing capabilities;
- semantic PRE_BUILD validation;
- structured semantic runtime evidence;
- equivalent behavior on certified 1.21.11 and 26.2 profiles;
- currentness, failure reconciliation and CompletionGate authority.

### SHOULD

- all four Tool subtype values through the same bounded contract;
- mining speed/tier detail beyond the minimum;
- Armor defense, toughness, knockback resistance and enchantability where
  platform research supports them;
- individual regression coverage for all Armor slots;
- a representative own-task typed ingredient in the positive recipe.

### POST-ALPHA

- custom Tool material framework;
- custom Armor material framework;
- generic attribute/equipment framework;
- complex combat mechanics;
- mining or combat simulation;
- equipment gameplay simulation;
- advanced/custom armor rendering;
- client animation;
- support for uncertified platforms.

## Non-goals

Vertical C does not include:

- a combat simulator;
- a mining simulator;
- a generic attribute framework;
- a generic equipment framework;
- duplicate item registration or a second item identity;
- a second planner, runtime, Brain, CompletionGate or ledger;
- a custom client rendering framework;
- a custom material framework unless a later DESIGN decision proves it
  mandatory;
- Multi-Agent;
- Paper, NeoForge or Velocity;
- support outside Fabric 1.21.11 and 26.2 for this vertical.

## Dependencies Before RFC

Before RFC, the following owners must confirm the remaining boundaries:

- **03 Minecraft Brain:** confirm that the minimum three-family knowledge
  composition fits `max_needs = 8`; escalate only if it does not.
- **05 Build & Debug:** define the exact PRE_BUILD versus compiler boundary
  for semantic properties and reference failures.
- **06 Minecraft Test Harness:** design bounded Tool, Weapon and Armor semantic
  evidence for both certified platforms.
- **01 Architecture:** no action unless a real cross-authority contradiction
  appears.

## Open Technical Questions

The following require targeted research and must not be guessed in RFC/IMP:

1. Exact 1.21.11 item component/material construction and runtime inspection
   needed for the MUST Tool, Weapon and Armor properties.
2. Exact 26.2 unobfuscated construction and inspection APIs, including the
   minimum Armor equipment asset/resource requirement.
3. Whether one bounded Armor slot contract is sufficient to certify all four
   slots without separate runtime pipelines.
4. The smallest structured semantic probe that proves properties without
   gameplay simulation.
5. Which material and repair references are portable across both certified
   profiles.
6. How ArtifactValidator should express arbitrary required item resources and
   semantic evidence without becoming a second authority.
7. How the three-family knowledge set is prioritized within eight pre-code
   needs without dropping version or repair context.
8. Which PRE_BUILD checks are deterministic before compilation and which must
   remain compiler/runtime responsibilities.

## Internal Review

This DESIGN:

- covers Tools, Weapons and Armor honestly;
- reuses `fabric.item` identity and registration;
- avoids a custom material framework;
- avoids gameplay simulation;
- requires one composed three-family acceptance;
- describes product behavior and acceptance, not implementation mechanics;
- requires equivalent observable behavior on both certified platforms;
- preserves `max_needs = 8`;
- leaves asset subsystem expansion, schemas, algorithms and exact probes to
  RFC/06;
- does not convert Vertical B's current observations into unsupported semantic
  claims.

## Change Matrix

| Area | Changed by this lot |
| --- | --- |
| DESIGN | YES - this document only |
| RFC | NO |
| IMP | NO |
| Product code | NO |
| Tests | NO |
| Fixtures/caches | NO |

## Decision

Vertical C is ready for a bounded RFC only after the open technical questions
above are answered with version-specific evidence. This document authorizes no
implementation by itself.

`PD_AGENT_V0.12_M3_VERTICAL_C_DESIGN_READY`
