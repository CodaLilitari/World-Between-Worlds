# Ninja Kage 7.0 — MotS multiplayer prototype

World Between Worlds builds an **experimental local MotS multiplayer conversion of ShadowX's Ninja Kage 7.0**. RC8 retains all 55 stock player skins and adds 29 Ninja choices. The production fork's character editor saved all 84 selections. On Tibanna Mining Outpost, a Ninja character created in the original JK mod carried its Throw and Lightning allocations into MotS. Both powers responded to their direct controls. Lightning produced player-owned projectiles on the stock map, and Throw moved debris toward a target in a separate controlled map fixture. The recipe remains a prototype for Jedi multiplayer characters.

The original package is a full startup mod: modeled Ninja To, shuriken, caltrops, kunai, grappling hook, jump/handspring, kick, custom Force scripts, skins, animations and sound. It contains no episode map geometry. Its `static.jkl` contains shared resource definitions and fifteen custom templates, so a map-surface lighting conversion is not applicable to this package itself.

## Original source and authorship

The primary source is [Massassi's Ninja Kage 7.0 listing](https://www.massassi.net/levels/files/1333.shtml), which identifies **ShadowX** and the **Jedi Knight Mod** category. Its [download page](https://www.massassi.net/levels/download/1333/) links to the [original `ninjakage_v7.zip`](https://www.massassi.net/media/levels/files/jkmod/ninjakage_v7.zip). The catalog dates the upload 7 January 2001; the included readme records creation on 25 December 2000.

| Original | Bytes | SHA256 |
|---|---:|---|
| `ninjakage_v7.zip` | 999,829 | `1d71863e564e75278eecd44244ef3a103692c49b4bf11fdbc2de591ccbf05764` |
| `Ninja Kage.gob` | 3,966,542 | `23bd8e18eae4df637a34ddf4f98ed3602c490de521e0cc147bf8e79bb9fe23af` |
| `Ninja Kage.txt` | 15,326 | `de4c8f16f3fe3b48f9b25f582f6760091fd9892e8bdf358145b698b2a270735c` |

The GOB has 311 entries, including 31 original COG scripts. The builder requires these exact source versions. One historical GOB directory entry begins with a root separator; only that complete hash-pinned GOB receives a narrowly defined virtual-name normalization in memory. General archive path checks remain strict.

ShadowX and the contributors named in the original readme retain their authorship. The readme permits credited modification/reuse while identifying borrowed components and their exceptions; this tool does not relicense their work. Generated local output retains the exact original readme when built from the ZIP. Converter source and source releases contain no original mod payloads, retail assets, complete original scripts, or original readme reproduction.

The converter and compatibility work are by Andrei Pemberton with Coda Lilitari. This is a human-facing credit, not an invented account or additional original-mod author.

The recovered package is explicitly a JK release. Contemporary comments on its original listing request a MotS version; current primary-source searches did not locate an authored MotS edition. That does not establish that no private or unindexed conversion ever existed.

## What the recipe preserves and changes

The recipe retains all 23 applicable original multiplayer COGs and the authored assets. Seven original campaign/actor scripts are excluded. The original JK player script is replaced by a native MotS player script with thirteen exact, counted adaptations that preserve Ninja Kage's kit, fall immunity, wall-stick behavior, transparent green blade materials, shields, goggles and weapon selection. Native MotS networking, cleanup, timers, extra weapon handling and personality parameters remain.

These distinctions are deliberate:

- Weapon inventory IDs and selection ordinals are different in MotS. The Ninja To is inventory **131**, but `GetCurWeapon` reports ordinal **11**. Dynamic weapon selection explicitly converts ordinals with `GetWeaponBin`.
- The five authored weapon COGs and both authored thermal pickup COGs use the corresponding native MotS `_m` entry names. Their original behavior remains, subject to exact slot corrections.
- Kunai/bin **124** keeps the authored maximum **200**, allowing the original starting grant of **50**. Native MotS's maximum of 30 would clamp that grant.
- Authored Force Push remains bin **27**, under the distinct `nk_force_push.cog` name. Native MotS Force Push/bin **38** and concussion rifle/bin **129** remain unchanged. No extra concussion weapon is added.
- Ninja's Force well initializes native maximum mana/bin **69** to the original **rank * 50** limit at startup. This single counted insertion leaves current mana untouched and preserves the original **rank * 2 per second** regeneration, dead-player guard, maximum clamp and all power costs. Removing that line must recover the exact original script bytes.
- Original Throw/bin **30**, Lightning/bin **32**, Hook/bin **116**, Jump/bin **117**, Kick/bin **118**, and the network helper/bin **119** are registered without renumbering native MotS inventory.
- The original 55 MotS rows retain their indices, filenames, soundclasses, personality columns and picker labels. All 29 authored choices follow with distinct model registrations and an explicit Jedi-personality column. Kage uses `nk_ky.3do`, so existing MotS Kyle profiles still resolve `ky.3do`. The recipe isolates 202 conflicting resource names, including the materials and sounds used by both rosters. The first reviewed setup is a fresh Jedi multiplayer character using the authored green saber materials.
- Authored string changes are merged into native MotS string tables. Native personality/UI keys remain, and the 25 hotkey labels follow the actual inventory enumeration.
- The package includes the exact original JK Throw and Lightning HUD icons in 8-bit and 16-bit form. These assets are required by Ninja Kage's own descriptors. The verifier follows every active inventory descriptor's runtime-derived icon name, checks both depths and validates the required fallback/bracket bitmaps.
- The complete typed resource dependency set is preloaded in `static.jkl`. Native preload rows keep their order and indices; computed capacities accommodate the additional resources. The fourteen applicable authored templates retain their parent order and fields. Their global `+sspks_blood` definition intentionally changes native map blood effects as part of the original full-mod behavior.

Native MotS damage multipliers, Force Defense, carbonite, flash, bubble effects, velocity parameters and saber-only restrictions remain. The reviewed Jedi setup retains Ninja's authored mana limit and regeneration. These are MotS adaptation semantics; the tool does not claim identical JK-engine behavior.

## Local build and launch

Use the original Ninja Kage ZIP and clean, supported copies of both JK and MotS. The six normal pinned retail archives are sufficient; Ninja Kage does not require the JK single-player archive. Generated assets must remain outside the converter source directory.

Select Ninja Kage under **Gameplay mods** in the workbench, or use the source
API below. The prototype label and Force compatibility limits remain visible.
Conversion creates this mod's own output folder; it does not launch the game,
enable the mod, modify an installation, or combine it with selected map outputs.

An optional original JK Ninja multiplayer character (`.mpc`) can accompany a build. In the source API, pass `character_path=Path(...)` to the same build call. The separate `Ninja-Character/NinjaImport.mpc` export comes with a receipt recording the original and output hashes, allocations and spendable stars. Copy the new character to a MotS profile only when you want to use it. The source API is:

```python
from pathlib import Path
import bridge
import ninja_converter

archives = bridge.pinned_archives(
    jk_root=Path(r"C:\Games\Jedi Knight"),
    mots_root=Path(r"C:\Games\Mysteries of the Sith"),
)
result = ninja_converter.build_to_directory(
    archives,
    Path(r"C:\Downloads\ninjakage_v7.zip"),
    Path(r"C:\GameConversions\NinjaKagePrototype"),
)
print(result["verification"])
```

Install the generated **entire `blackwing-ninja-kage` folder** beside the runtime's `resource/` and `episode/` folders. That stable internal folder name remains for recipe replay even though the converter is now called World Between Worlds. Launch the engine with:

```text
-motsCompat -path blackwing-ninja-kage
```

Select Multiplayer and use either a fresh Jedi character or your exported existing Ninja Jedi character. The authored saber is green. Every peer must use the same startup mod. Restart without this `-path` before using another mod. Do not combine it with SBX, Manowars, or another startup/inventory overlay.

The Controls menu receives the correct labels. Its relevant action order is:

| Action | Inventory bin | Control function |
|---|---:|---|
| Authored Force Push | 27 | `ACTIVATE6` |
| Force Throw | 30 | `ACTIVATE9` |
| Direct Force Lightning | 32 | `ACTIVATE11` |
| Bacta | 40 | `ACTIVATE19` |
| IR Goggles | 41 | `ACTIVATE20` |
| Field Light | 42 | `ACTIVATE21` |
| Grappling Hook | 116 | `ACTIVATE22` |
| Jump/Handspring | 117 | `ACTIVATE23` |
| Kick | 118 | `ACTIVATE24` |

Native Restore Defaults assumes the normal twenty-action inventory. For this mod, explicitly bind **F2 to Field Light, F3 to IR Goggles, and F4 to Bacta**, then choose keys for the three new movement/attack actions. Existing user profiles are not silently rewritten.

Ordinary headless `-autostart -mp` uses the engine's dummy character path and does not load a Jedi MPC/PER merely because those files exist. A test must use the normal character-loading host/join flow before claiming a Jedi multiplayer result. Private test adapters are separate from the distributable converter and engine.

## The original mod's Force powers

Ninja Kage already includes its own Throw and Lightning COGs. The conversion preserves those authored scripts, descriptors, HUD assets and control labels. This preserves original mod content; World Between Worlds does not install a general Force-restoration add-on or add Force-allocation features to the engine.

Ordinary native MotS allocation and power cycling omit bins **30** and **32**. The current prototype therefore does **not** claim that a fresh MotS character can allocate those powers through its native screen. The optional character export accepts an existing JK Ninja multiplayer character. It preserves the original rank, every allocated power (bins 20 through 34), and spendable stars, adds Jedi personality and zeroes MotS-only bins 19 and 35 through 39. The new file uses the corresponding Ninja skin aliases. Selecting the existing exported character preserves the supplied allocation route. Use the original JK Ninja menu to change allocations, then export a new copy. Native MotS Force cycling omits these two slots, so bind Throw and Lightning directly in Controls. No ranks, extra stars or artificial starting powers are granted. General Force restoration is a separate project and is outside this converter's output.

## Validation and remaining limits

The raw roster conversion contains **1,016 resources / 19,709,114 bytes**, SHA256 `81269fc1345938e8cc1844466bbfce771643b53d4e3396bb82045f8cbfd52197`. The RC8 workbench adds the `wbw/recipe.json` tracking record and produces **1,017 resources / 19,709,502 bytes**, SHA256 `6cff5e40cf22d95b14ed41c2986c6b3b3cb5138d9ab2e0c692eb30884c1563f6`. The RC8 results below used that workbench-stamped archive.

In the unmodified production OpenJKDF2-MotS-Fixes Windows build (`3c6814b7`), the MotS **Multiplayer / Edit Character** menu cycled through every entry. Each selection was saved through the game and reopened. The saved model and soundclass matched the registration for **55 of 55 stock MotS skins** and **29 of 29 Ninja skins**. Native Kyle still uses `ky.3do`, and Kage uses `nk_ky.3do`.

In the original JK Ninja editor, a player created and saved a rank-8 character with two stars each in Throw and Lightning. The exported MotS character loaded as Kage on stock **Tibanna Mining Outpost** (`k1.jkl`) in a windowless diagnostic build of the fork. The host reported rank 8 and both power ranks at 2. Two `ACTIVATE11` holds each consumed 30 mana at onset and produced live Lightning projectiles attributed to Kage. On the same stock level, two `ACTIVATE9` holds toggled Throw's native activation flag on and off.

For the throw itself, a private copy of Tibanna added a multiplayer target actor and a physical debris object. Releasing `ACTIVATE9` reduced mana from 400 to 370 and moved the debris **0.115528 world units** toward the actor. In the otherwise identical run with the first Throw input omitted, both objects stayed still and mana stayed at 400 during the comparison interval. [RC8 release notes and validation records](https://github.com/CodaLilitari/World-Between-Worlds/blob/v0.2.0-rc8/docs/releases/0.2.0-rc8.md)

### Earlier v4 and v3 checkpoints

The previous v4 produced **1,016 resources / 19,703,607 bytes**, SHA256 `f65bded1d3db64602e8cc25a7c96a6e7c2328b2de33bedc7808f27295488806d`. Its only resource-payload difference from v3 is the 49-byte maximum-mana initialization in `cog/force_well.cog`. The generated receipt lists the exact source edit, records the bounded initialization result below, and preserves v3's action evidence as a separate predecessor record.

The maximum-mana correction follows a source and preserved-runtime audit. Across 192 full-inventory samples collected from the native Jedi peers in the three v3 sessions, both peers had rank 4 and mana 200 while native maximum mana/bin69 stayed zero. The observer read all 200 bins; it omitted only zero amount/zero state rows. Nine retained native power COGs use that field in their cost checks, so zero incorrectly satisfies their full-mana alternative. The original JK Force well has no MotS maximum field. The added startup line supplies Ninja's existing rank-based maximum after native character loading; it does not refill mana or grant power ranks.

The v4 initialization test used the unchanged, explicitly authored NinjaJedi parser fixture with rank 4 and zero allocated powers. During **75.025 seconds**, all **37 initialized host samples and 34 initialized client samples** showed rank **4**, current mana **200**, and maximum mana **200**. Both peers connected, clocks advanced, all 66 descriptor-bound COGs matched, the source spawn kit was present, and the input provider remained off. No parser failure or crash was detected. The exact archive, original character fixture, eleven runtime files and 48 baseline files retained their hashes. The engine saved only the isolated test lanes' profile configuration; their MPC files remained unchanged.

This used the **older private diagnostic executable** SHA256 `78c4ac380c55da5c8bf0e36f82c147bdcfef16576a192eb775f2cf4f81006ad0`, with no general Force extension. Its directly referenced build evidence does not establish a complete base commit, so the public record leaves that field unknown. This is not a current-production-engine or ability-use result. Separate e9 production v3/v4 hosts survived **30.092 / 30.094 seconds**, but ordinary autostart supplied personality 0/rank 0 placeholders; their positive-rank gate correctly failed. Positive-rank initialization on current e9, underfunded power rejection, regeneration recovery, other ranks and personalities remain unverified. The [sanitized initialization record](https://github.com/CodaLilitari/World-Between-Worlds/blob/v0.2.0-rc2/docs/validation/ninja-maxmana-20260908.json) preserves exact artifact, runtime, source, fixture and raw-evidence hashes and both tests' scopes. This report is repository-only and is not included in the application ZIPs. The app serves this document as plain text; copy the full release-tagged URL into a browser to read the external record.

The focused v4 source gate passed **42 Ninja tests** with owned inputs enabled, plus **six catalog-selection tests**. These include byte-exact original-script recovery, reconstruction of the canonical v3 archive from the other 1,015 unchanged payloads, and rejection of changed initialization, regeneration and misleading runtime receipts.

The preserved v3 contains **1,016 resources / 19,703,558 bytes**, SHA256 `50de33501041102606b5a6f879d61195d55c11898014e22e4d3148fbb133c6df`. It was assembled twice with identical bytes. This earlier hash identifies the exact artifact used for the gameplay results below.

At the v3 repair checkpoint, the Ninja test gate passed **43 tests**, including configured owned-asset integration and mutation tests. The final source release records its current suite separately in [VALIDATION.md](VALIDATION.md). The independent verifier checks original assets, exact COG edits and untouched text, native inventory invariants, controls, models, static template/preload structure, imported resource hashes, dependency reachability, HUD bitmap closure and manifest contents. Structural verification alone does not certify parser execution or gameplay.

The initial artifact failed real startup because it omitted four Throw/Lightning HUD icons. The native engine attempted to convert a missing bitmap. That failure was retained and the asset dependency repaired; it is not counted as a passing test. The corrected recipe also follows the native string parser's plain quote delimiters so the literal backslash key row is counted correctly and the final authored string is read. These repairs changed only the four HUD resources and string table.

Private tests used fresh Jedi MPC/PER characters, ordinary engine host/join initialization, two distinct connected peers, and input delivered through the loaded control mappings. The corrected artifact passed a **75.094-second idle session**, a **75.064-second action session** and a **75.056-second corrected grapple session**. All 66 descriptor-bound COGs were loaded and validated during the initialized samples; no parser failure or crash was found in those runs, game clocks advanced, and the 48 clean baseline files retained their hashes.

The first two sessions used a private runtime without the experimental Force extension. The grapple runtime contained a separate experimental extension, but v3's descriptors did not match its opt-in contract, so it remained inactive. Private input/observation code and experimental runtimes are not shipped in the converter or engine release.

The action session established the following bounded effects:

- Shuriken, caltrop and kunai selection/firing produced the corresponding live projectiles and consumed their authored ammunition. Both peers observed the weapon helper's network triggers.
- The stationary handspring produced its authored backward impulse; kick produced a transient punch projectile and returned its activation state to idle. These observations do not establish hit damage or every transient projectile.
- The standing Ninja To strike changed its authored attack state and saber flags. Rendered animation and collision damage were not measured.
- Normal turn/look controls aimed the hook at a real K1 wall. The same live hook remained stationary at that wall for **1.054 seconds** through the later detach press. During the authored pull, player-to-anchor distance fell from approximately **0.3225 to 0.2269 world units**. The normal second hook press removed that tracked hook, cleared its COG/inventory state and restored player gravity. This establishes local wall stop, pull and cleanup; it does not establish remote hook rendering or rope appearance.

Earlier hook observations exposed two private-test assumptions: the engine's highest occupied thing index was treated as a count, and a stationary wall hook was incorrectly required to retain an attachment flag. The corrected observer follows the inclusive occupied index and the original script's stationary-or-attached condition. The earlier apparent disappearance did not establish destruction or invalid-handle pulling. No hook COG or template repair was made.

The original had four missing-resource edges: `arimasen.wav` in the sword and Force Speed scripts, `shthrow.key` in the shuriken script, and `starm.3do` in an unused SP limb template. The current multiplayer recipe drops the unread shuriken keyframe declaration and the unused single-player limb template. The authored shuriken uses first-person `detvpst1.key` and third-person `PlayMode(15)`. The two original silent sound references remain. A separate pinned native script declares an absent `EC.3do` template but never uses that symbol; that unused declaration is retained. No replacement sound, animation, model or template is invented.

The original caltrop script contains assignment expressions where comparisons appear intended, and Force Pull has an inherited CTF-condition parenthesis issue. These are preserved and separately documented rather than silently attributed to the converter or declared parser failures.

The tested allocation route starts in the original JK Ninja menu and exports that character to MotS. Fresh allocation of these two powers in the native MotS menu remains unavailable. Combat damage, remote visual replication, audiovisual fidelity during play, other ranks and personalities, and campaign-wide behavior remain unverified.
