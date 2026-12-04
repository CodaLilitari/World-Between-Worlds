# October 3 development checkpoint

WBW remains at released version **0.2.0-rc7**. This continuation changes a
development candidate, not the selectable catalog or published binaries.
The goal remains the frozen 50 multiplayer / 50 singleplayer / 50 mod queue.
The stock JK campaign remains separately planned work.

## Chaos Eternal: complete candidate builds

The three-world campaign now passes its complete pack build and strict resource
union. Its original Academy, Club and Catacombs episode graph is retained, and
its required Force startup overlay remains separate from the episode archive.
The candidate is still unregistered pending runtime qualification.

The previous blocker was world-dependent rewriting of resource-looking names
inside comments in shared puppet and sound files. The explicit candidate rule
`resource_text_profile: pup-snd-comments-v1` now preserves PUP/SND comments while
renaming active resource references. It follows the inspected config reader's
`#` inline comments and column-zero `;` comment lines, with LF-only line
boundaries. It does not apply a COG-string parser to these formats. Other text
formats and recipes without the profile retain their previous rewrite rule.

The verifier reconstructs the complete text independently. The pack merger
still requires identical bytes at every shared full virtual path; it neither
chooses an arbitrary provider nor ignores comment differences at merge time.
The manifest records the explicit transformation profile.

All 63 distinct PUP/SND sources used by the candidate were checked against their
original hashes. None contains a resource-bearing semicolon comment, a resource
literal after an active `//`, or a non-LF control separator that would expose a
difference from the existing generic dependency scanner. This source audit
bounds the candidate; broader adoption needs its own grammar/closure review.

Two fresh builds from untouched, pinned originals produced identical complete
file sets, including the episode, startup overlay, manifests and notices.
The episode SHA-256 is
`cc39742a0e84bae87451167d5990c1eb385c2a251ee86450d821c6328c0fa09f`.
Each component passes its independent verifier before the final strict union
and closure checks. No new game execution is claimed by these builds.

Validation on the final source:

- Windows source suite: 493 tests run, 434 passed, 59 optional-fixture or
  platform skips; no failures.
- Targeted pack, resource-text and pinned-original Chaos tests: all 82 passed.
- Nine focused text-profile tests cover world-map independence, active aliases,
  exact comments, line endings/control separators, legacy opt-out, unknown
  profiles, independent tamper rejection and continued strict-union rejection.
- All five existing multiplayer packs (6000 Block, DBZ: TDIR Tournament,
  Gladiator, MLP3 and The Matrix) rebuilt from before/current converter sources
  with identical complete archive bytes, canonical manifests, README text and
  original notices. A separate reviewer ran the sequential replay; the primary
  agent then reread and compared the actual saved output bytes and source
  hashes. Existing map revisions remain unchanged; source locks were refreshed.

## Runtime gate and next work

The exact Chaos test profile now passes the real frontend gate. The purple
Mysteries of the Sith profile and main menus were inspected, followed by its
native multiplayer host selector showing Chaos Eternal and Academy, Club and
Catacombs in order. The executable SHA-256 is
`4b208d7455223e1d6dd059938cb9c128b2dc4d97ff76ca1f00c891cc24ffdf94`;
the launch explicitly used `-motsCompat -path startup`, pinned native MotS
resources and the paired Chaos startup archive. The title bar still says
OpenJKDF2: the actual purple MotS frontend and explicit data/mode establish the
target. This does not assert that the frozen binary matches today's engine
checkout.

A first launch from a newly copied executable path encountered a Windows
Firewall prompt and did not qualify. Reusing the existing frozen executable
path with an isolated resource/profile root allowed frontend inspection.
No firewall rules were changed. Existing inbound block rules remain; this
menu check is not a network-connectivity test.

All three converted worlds then rendered through the engine's hidden capture
path in the same inspected root/profile, with explicit MotS multiplayer mode,
the matching startup archive and unchanged immutable inputs. Each process
exited successfully, reported the expected world and mode, and produced no
resource diagnostics. Original/converted views use the same frozen executable
and exact camera metadata. The initial views show matching static geometry,
materials and lighting. Catacombs is pixel-identical; Club has 13 differing
pixels; Academy differs mainly in a green particle effect visible in the
original frame. These captures are not deterministic simulations, and the
effect's timing/cause is not established by the images alone. A focused source
comparison confirms both player controllers still create multiplayer teleport
particles using the same material bytes. The native template's configured life
is 0.119 seconds versus the original's 0.120; source evidence does not identify
the emitter or event age of this particular captured cluster.

Three separate 35-second passive runs now confirm the following in the exact
MotS multiplayer profile, from 1,017 active read-only samples:

| World | Authored rank | Native maximum mana | Observed mana |
| --- | ---: | ---: | --- |
| Academy | 1 | 50 | 50, plus the authored temporary reset to 200 |
| Club | 2 | 100 | 100, plus the authored temporary reset to 200 |
| Catacombs | 4 | 200 | 200 |

The Academy and Club samples observe the roughly 15-second authored reset and
the controller returning mana to the world cap. Pull is unavailable in every
active sample. The observer verifies the running mode, world, profile, startup
mount and advancing clock; immutable inputs remain unchanged. A separate fresh
compile-time layout certificate and embedded-symbol checks bind the read-only
probe to this exact executable. No game-memory writes or input were used.

The first Academy attempt retained missing-MUSIC diagnostics and failed its
strict diagnostic gate. The three subsequent runs use the supported local
`musicVolume=0` setting, with null game audio, and have no diagnostics or visible
owned windows. This is silent mechanical testing, not an audio qualification.
The selected default character has zero Jump/Speed/Seeing/Pull allocations, so
these traces do not establish Force casting or regeneration after spending.

A subsequent synthetic, normal-format Jedi character loaded with Jump, Speed,
Seeing and Pull each at level 1. A 180-second rendered Academy observation
completed with 1,769 active samples, rank 1, cap/mana 50 and Pull unavailable;
all immutable-input and mode checks passed with no resource diagnostics.
One normal F3 input attempt produced no sampled mana change. This establishes
character loading and continued host simulation, not successful Force casting.
Earlier interrupted and observer-initialization-failed attempts remain separate
failed/incomplete receipts; they are not counted as passes.

The user now requires **headless-only game tests**. No further visible game or
menu launch is authorized. The existing purple-menu evidence remains specific
to its pinned build/profile. Next: establish ordinary-control input through a
headless engine path and test Force use/regeneration, then cooperative AI,
death/respawn, timed transitions and matching multiplayer peers. Keep Chaos out
of the selectable catalog until its declared runtime requirements are met.
Dark Emperor II remains a source-reviewed singleplayer adapter with a private,
hash-gated inventory/Pull prototype; it has no converted campaign build here.

The separate [Dreaded Tower candidate](DREADED_TOWER_REVIEW.md) now has two
identical complete episode builds, independent structural/ownership validation,
and six focused source/output checks. It remains unregistered. Its first
headless launch was stopped during bootstrap on foreground ownership, with all
sampled windows hidden and no active world observed. The private headless input
adapter and bootstrap focus guard are under development in the engine work;
neither is a published or runtime-qualified engine fix yet.

## User-requested stopping point: isolated headless build

The headless control adapter now has a completed, isolated Windows x64 test
build. Its executable SHA-256 is
`9413de2daefabe76ec707504746a5ec6b17197d97c21744c594f38f21facc891`.
All eight compile/archive/link commands completed successfully; all 1,016
pinned build inputs remained unchanged. The primary agent independently
rehashed the resulting executable, symbols, map and three runtime DLLs against
the build receipt. The frozen source, retained build and current engine
checkout were not modified by this build.

The opt-in `-controlReplay` path requires headless autostart and accepts SP or
MP. It resolves semantic controls through the loaded native bindings and calls
the existing key-state handler; it does not grant inventory or invoke gameplay
COGs directly. Bounded simulation-time events require explicit press/release
pairs and all keys released at completion. The headless bootstrap also adds
SDL's non-focusable flag to its hidden window.

The portable core passed 94 cases / 332 assertions, and the native adapter
boundary tests and six translation-unit syntax checks passed before the full
build. These checks do not establish actual Force casting or no-focus behavior.
**This new executable has not been launched.** Its new executable/symbol pins
require a separate observer; the older v3 observer's guards remain intact.
Current pins verify retained object bytes, but no historical per-object v3
build manifest was available.

Andrei requested a checkpoint and pause before another game test. Resume with
a bounded, headless-only no-focus/load check, then a Chaos Academy Force Speed
replay after its authored 15-second mana reset. The inspected native script
costs 20 mana; the candidate's rank-1 well regenerates 0.5 mana per second.
Observe the actual spend, activation and recovery rather than inferring them
from delivered input. Tower load and authored mechanics, Chaos progression and
peer tests, Dark Emperor II, and the rest of the 150-entry queue remain open.

Catalog coverage remains 40 exact-input matches out of 150 entries, with 39
selectable. Chaos Eternal and Dreaded Tower remain unregistered candidates.
Released WBW remains **0.2.0-rc7**; no new release or deployment is asserted.

## Workspace handling

Bulk originals, conversion outputs and test evidence stay outside the source
checkouts. Both engine and converter ignores now exclude `/artifacts/` as a
whole directory, and repository checks are bounded and serialized. The former
problematic engine `artifacts` status check returned one ignored directory in
0.078 seconds after this configuration; this is a scoped Git check, not a
system-wide stress test.

Only original source, recipe metadata, tests and documentation are changed in
the repositories. No downloaded originals, game assets or final conversions
are added. The pre-existing deletion of `docs/screenshots/workbench.png` is
preserved as unrelated work. No release or portfolio deployment is made by
this development checkpoint.
