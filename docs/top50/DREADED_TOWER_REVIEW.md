# The Dreaded Tower — unregistered development candidate

[Massassi entry 1](https://www.massassi.net/levels/files/1.shtml), by Luke
Skywalker, is rank 46 in the frozen JK singleplayer queue. The
[candidate recipe](candidates/dreaded-tower.json) is **not in the selectable
catalog**. It contains source identities and conversion instructions, not game
assets. Users must supply the exact original ZIP and owned JK/MotS archives.

The complete one-world episode now builds through the existing SP converter
and its independent verifier. Both fresh builds have identical archive,
manifest, original notice and generated instructions. The output SHA-256 is
`b4faf370c757b568b6495a8787725dfe9925b966772f057df8d31c3172f475ec`.
No generated archive is included here.

## Preserved scope and compatibility work

- Preserve Tower7, its sole episode row, all three goal-sector bindings
  (30, 227 and 245), independent terminal surface 1756, objective strings and
  original notice. Jerec remains optional; completing the third objective is
  not silently changed into the level's exit trigger.
- Preserve the authored startup's rank 0, mana 200 and 15-second timer.
  Bounded rank/maximum observations are recorded below; Force allocation
  mechanics, casting and regeneration after spending remain unqualified.
  This is not a new neutral-Force campaign implementation.
- Bind ordinary reviewed pickups to native MotS controllers. This includes
  the native saber pickup and power-cell script, which handle the different
  saber/bowcaster weapon slots. Do not package JK copies under those native
  controller paths.
- Keep the original mission data-disk controller and the original 30-second
  supershield effect. The native supershield uses a different duration; it is
  not an equivalent substitution for this candidate's preservation policy.
- Apply counted, source-locked Jerec Pull edits. Native bowcaster ordinal 15
  selects the original pickup-array entry 5 and removes native inventory
  descriptor 135. The other original supported weapons retain their matching
  native descriptors. Native EWEB, saber and unrelated extras are excluded.
  Recheck the current weapon after the existing sleep before indexing the
  array or removing inventory. Other event bodies remain unchanged.

The actual owned stock Jerec source hash is
`f9f189f845d90681e06a1e2631a78f4b74c51ea7d15309dc1b237c94d63be236`.
It matches the previously inspected Dark Emperor II Jerec source. An earlier
private worklist's statement that these particular sources had different
hashes was incorrect; identity was checked directly before this transformation.

## Evidence and remaining work

The original literal walk reached 1,403 names and 66 COGs. The resulting
verifier resolved 3,486 literal references through the selected episode and
pinned native resource archives. It independently checked source-derived
resource transformations and native dependency ownership.

All six focused [validation checks](dreaded-tower-validation.json) passed:
complete repeated output bytes and notices, objective/exit bindings, native
pickup ownership, actual native weapon descriptors, Jerec's post-sleep check
and preserved surrounding events, and verifier rejection of a deliberately
incorrect bowcaster descriptor with the builder disabled.

Those six checks are structural and source checks, not a COG VM execution or
completed gameplay test. The first headless load was stopped before world observation
when the foreground-ownership guard tripped during bootstrap. Every sampled
owned window was hidden; no visible gameplay is claimed. Further tests must
remain headless, as the user instructed.

Pending work includes actor and pickup behavior, doors/elevators, the data disk
and red-key path, optional boss combat, saves and reloads, and reaching the actual
exit. No rendered comparison, retail-engine parity or full playthrough is
established by this candidate.

The [October 7 SED review](CHECKPOINT_2026-10-07.md) independently confirms the
exit, goal and Jerec bindings. Its two nonplanar-surface warnings also occur in
the original, with matching geometry and UVs. The soundtrack schema limitation
likewise reproduces on the untouched stock COG. No recipe edit was justified
by those findings. A second headless startup attempt, using the October 3
non-focusable-window test build, again stopped on foreground ownership before
world load; no visible owned window was observed.

A subsequent isolated windowless engine build passed the
[35-second load and simulation observation](tower-headless-2026-10-07.json)
after correcting an omitted owned installation marker in the test staging.
All 304 active samples verified MotS singleplayer mode and the expected native
resources/world, with no sampled owned windows or foreground takeover. Rank
stayed zero and maximum-mana bin 69 stayed 400. Mana rose from zero to 200 at
the authored approximately 15-second timer and remained there. This is a bounded
loading/simulation result; player health, Force casting and progression remain
unqualified, and the candidate remains unregistered.
