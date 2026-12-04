# October 7 development checkpoint

Work resumed from the [October 3 checkpoint](CHECKPOINT_2026-10-03.md).
WBW remains at released version **0.2.0-rc7**; this review does not register
Chaos Eternal or Dreaded Tower, change recipe revisions, or qualify new release
binaries. The frozen 50 MP / 50 SP / 50 mod queue remains the goal.

## Independent SED inspection

The complete SED package `0.4.0-mots.16-dev+e3379f233e98f3c5ed88c039ed8011bd5114d108`
was used through its headless CLI. A newer `.17` directory lacked the package's
provenance/checksum documents and was not executed. Four executable/library
hashes were checked before and after inspection; the primary agent independently
rechecked those hashes and the saved original/converted validation results.
No editor changes or game assets were added to WBW.

| World | SED findings | Original versus conversion |
| --- | --- | --- |
| Dreaded Tower | Valid, with two nonplanar-surface warnings | Exact same issue list |
| Chaos Academy | Four zero-length-edge errors | Exact same issue list |
| Chaos Club | Five zero-length-edge errors | Exact same issue list |
| Chaos Catacombs | Two zero-length-edge errors and one nonplanar warning | Exact same issue list |

Geometry, UVs and vertices in all eight reported sectors also match the
originals. These findings do not justify modifying converted geometry merely
to satisfy the editor. SED's structural rejection of the Chaos levels is
separate from the earlier, explicitly pinned engine loading/rendering results.

For Tower, 42 of 43 placed COGs have complete typed schemas and matching
parameter counts. These resolve 64 level references, 69 null references and
97 ordinary values. The exit is global surface 1756 (sector 246, local face 6),
the goals retain sectors 30, 227 and 245, and Jerec remains thing 285.
The soundtrack COG's three rows remain untyped because SED rejects the original
stock `desc_track_to_loop_back_to` annotation. The same parser limitation is
reproduced with the untouched stock source; it is not a WBW conversion defect.

Tower's 1,776 surfaces retain their serialized 4N color rows. SED's different
retail/OpenMotS storage inferences are not gameplay or rendered-lighting proof.
No color perturbation or geometry repair was introduced.

## Headless startup test

The October 3 test executable was launched once in an isolated Tower root with
explicit `-headless -autostart -sp -motsCompat`, the pinned MotS resources and
the candidate episode, without a startup overlay or input replay. A new
read-only observer binds eleven globals to the executable's embedded symbols
and uses a freshly compiled source-layout certificate. Its numeric guard accepts
large finite values, including the native Force-well COG's requested 1,000,000.
That request is not the stored maximum: the stock descriptor caps bin 69 at
400 and the engine's inventory setter clamps to that descriptor.

The runtime guard terminated its owned child at approximately 0.34 seconds
because that process acquired foreground ownership. All sampled owned windows
were hidden. No active world was observed, and no Tower load, Force result or
gameplay pass is claimed. Source files and staged immutable inputs remained
unchanged; the child was cleaned up. This demonstrates that adding SDL's
non-focusable flag to the hidden bootstrap window is insufficient on this
machine. The foreground guard remains enabled while startup is investigated.

This executable has no newly inspected purple frontend. Under the user's
headless-only instruction, the previous frontend evidence remains specific to
the older pinned executable/profile. Actual runtime mode/resource checks must
still pass before accepting a new build's simulation results.

## Windowless build and successful Tower observation

An isolated engine patch now skips SDL device/video initialization and the
entire GL bootstrap for headless mode. It retains CPU surfaces and native
simulation/input state, suppresses audio and installer UI, keeps the explicit
staged working directory, and refuses interactive menu fallback with a logged
error. The existing rendered/capture branches were inspected but not launched.
This patch remains in the private engine development area; it is not a
published engine release or a WBW recipe change.

All twelve compile/archive/link commands succeeded, with all 1,043 pinned inputs
unchanged. The primary agent independently rehashed all six build artifacts.
The executable SHA-256 is
`449eafac32972acc268e9cd31847a400b646340e07dcb6c37f10fcf1aa9e25ab`.
The new observer binds eleven embedded symbols and a source-derived 41-field
layout. Current retained-object hashes do not reconstruct their historical
compilation provenance.

The first windowless attempt correctly refused an insert-disc dialog. The
isolated staging list had omitted the owned donor's `resource/JK_.CD` marker.
The failed run was retained, and a new observer revision copied and pinned the
existing marker; no marker was synthesized and no disc check was bypassed.
The same executable then passed the bounded Tower test:

- 35.03 seconds observed, with 304 active samples and simulation time advancing
  from 15 to 34,196 milliseconds.
- Headless, MotS compatibility and singleplayer flags verified in every active
  sample; Tower7, the intended profile, native MotS archives and selected episode
  verified. No startup overlay was mounted.
- Zero owned windows in 2,652 sampled window checks; no sampled foreground
  takeover. The observer terminated only its owned child at the planned bound.
- All source and staged immutable hashes remained unchanged. No matched failure
  diagnostic; native string-table count/duplicate-key notices remain in the logs.
- Rank stayed zero; bin 69 stayed 400. Mana started at zero, became 200 at game
  time 15,070 ms, and stayed 200 through the end. Speed and Pull were unavailable.

The [asset-free result](tower-headless-2026-10-07.json) was independently derived
from the saved trace. An initial conversational update reversed the order of
the mana values; the time-ordered trace above is the corrected result. Player
health was not sampled, and no power was cast, so the trace does not establish
regeneration, combat, survival, progression or a completed playthrough. Brief
window events between samples also cannot be excluded. Tower stays unregistered.

## Force test expectations and remaining work

The COG workflow review traces Speed through native MotS inventory descriptor
22, semantic control 43, the loaded profile's digital binding, native inventory
dispatch and the native Speed COG. The ordinary test character has Speed level
1; that allocation is distinct from Academy's authored Jedi rank of 1.
At the observed rank-1 cap of 50, the candidate's well restores 0.5 mana per
one-second pulse. Native Speed normally spends 20 and lasts 7.5 seconds at
level 1, with a conditional sound-fade delay before cleanup. Key release alone
does not stop its effect.

The staged test therefore presses Speed after the authored 15-second mana
reset and checks spending, activated-state changes and recovery separately
from successful input delivery. It has **not been run**. The possible Windows
Firewall prompt from a fresh MP executable path also needs resolution without
opening UI or weakening firewall settings. No firewall rule was changed.

Next: complete headless failure-path qualification and integrate the tested
engine changes without overwriting unrelated current-fork work; resolve the
MP firewall prompt prerequisite, then perform the native-control Chaos Force
test. Add player health to subsequent gameplay observations. Authored progression,
pickups, combat, death/respawn, movement,
doors/elevators, saves, exit transitions and connected peers remain separate
qualification work. Neither candidate is promoted by this structural review.
