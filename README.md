# World Between Worlds

**Play reviewed Jedi Knight maps and mods in Mysteries of the Sith.**
Local recipe-book converter · Windows 11 / Linux · **Latest prerelease: 0.2.0-rc11 — experimental**

World Between Worlds (WBW) rebuilds selected **Jedi Knight: Dark Forces II** maps
and mods for **Mysteries of the Sith**, using your own game installations and
original downloads. Since RC11 it also rebuilds the stock MotS multiplayer maps for Jedi
Knight. It supplies exact, reviewed conversion recipes. **No retail
assets, community game/mod assets, or finished conversions are included.**

These 1997–98 classics still have a devoted community, preserved in places such
as [The Massassi Temple](https://www.massassi.net/). WBW borrows its name from the
[Star Wars World Between Worlds](https://www.starwars.com/databank/world-between-worlds):
paths connecting different times and places. Here, they connect two classic games
and the worlds their players built.

![The World Between Worlds RC7 workbench](docs/screenshots/workbench-rc7.jpg)

## Download and start

Get the portable packages from the
[GitHub RC11 release](https://github.com/CodaLilitari/World-Between-Worlds/releases/tag/v0.2.0-rc11).
Installed RC7 and later builds update from the portfolio, which serves RC11 once its
[downloads](https://richard-pemberton-research.darkahn.chatgpt.site/downloads/#world-between-worlds)
and update feed carry it; the [GitLab releases](https://gitlab.com/codalilitari/World-Between-Worlds/-/releases)
mirror follows separately. Installations from RC6 or earlier need a one-time manual download. The
[GitLab source mirror](https://gitlab.com/codalilitari/World-Between-Worlds) and
[GitHub release tag](https://github.com/CodaLilitari/World-Between-Worlds/tree/v0.2.0-rc11)
identify the release source. The [October checkpoint](docs/top50/CHECKPOINT_2026-10-07.md)
records ongoing level research.

- **Windows 11 x64:** extract the ZIP, then open `WBW.exe`.
- **Linux x86-64:** extract the ZIP, make `WBW` executable if necessary, then run
  `./WBW`. Requires a desktop session and glibc 2.35 or newer.

The app opens in your browser and runs locally. **Python is included in standalone
builds**; no Python setup, Gradio, PyTorch, GPU, API key, or paid service is needed.
Its illustrated gothic interface is completely silent.

## Convert a level

1. **Choose your games.** Click **Browse** for your legally owned Jedi Knight
   installation, then your MotS installation. Pasting folder paths also works.
2. **Check older conversions.** Click **Scan MotS folder** to see which installed
   WBW levels are current, older, unversioned, changed, or duplicated. Queue only
   the updates you want. The scan changes no files.
3. **Choose Levels or Mods.** Levels contains stock and custom maps; Mods contains
   optional gameplay conversions such as Ninja Kage. Add entries to your queue
   using the dropdown. Search and gameplay filters stay within that section.
4. **Supply the original when needed.** For a custom level or mod, select its
   original ZIP/GOB. **Download original** opens the reviewed author's/archive page;
   download it there, then come back and explicitly choose the file. Stock maps
   use your installed game files.
5. **Convert your queue.** Outputs go to `Documents/World Between Worlds conversions`
   unless you choose another folder under advanced settings. Follow each result's
   generated instructions to install and launch it in OpenJKDF2's **MotS mode**.

Nothing is selected by default. Converting several entries produces separate
results; it does not combine or automatically load mods. **Ninja Kage 7.0** is an
optional prototype recipe, with its remaining limits shown before conversion.

**CTF levels require an additional support mod.** For the three stock CTF maps,
WBW generates `bridge-ctf-ui` alongside the level. Every player must install that
folder and launch with `-motsCompat -path bridge-ctf-ui`; then select the **CTF**
episode in Multiplayer. The UI shows this requirement before and after conversion.
Custom CTF recipes must declare their own reviewed requirements; the stock mod
is not automatically compatible. [CTF installation](packaging/USER_GUIDE.md#capture-the-flag).

New GOOs carry a recipe revision, for example `bridge-canyon_wbw_v2.goo`.
The scanner checks the embedded record rather than trusting a renamed filename.
When replacing an older installation, follow the generated instructions and
update any required startup folder too; WBW does not delete or overwrite your
installed levels. [Revision details](RECIPES.md#installed-recipe-revisions).

## What's supported?

The **0.2.0-rc11** candidate contains **95 recipe records, 94 selectable**:
nine stock JK multiplayer maps, 34 custom multiplayer entries (including packs),
five custom singleplayer entries, twelve optional gameplay mods, two original Jedi Knight repairs,
and 32 MotS → JK conversions of the sixteen stock MotS multiplayer maps. Canyon Oasis,
the three stock CTF maps, Jedi's High School, Caesar's Palace, SM Purgatory, MLP3
and Imperial Siege are included. Castle Conflict remains unavailable pending its
engine prerequisite. Only the reviewed original versions are accepted.
Recipe availability is separate from gameplay qualification; see the
[release scope and remaining checks](docs/releases/0.2.0-rc11.md) and
[development checkpoint](docs/top50/WAVE3_CHECKPOINT.md).

**MotS → JK** (new in RC11) turns the sixteen stock Mysteries of the Sith multiplayer maps into Jedi Knight episodes from your own JK and MotS installations, with Jedi Knight pickups, MotS lighting baked to Jedi Knight's single light value and coloured rooms kept in tinted 16-bit textures. The carbon-freeze chambers freeze players with a script written for Jedi Knight. A **JKWeb enhanced** variant of each map keeps MotS's own wall colour and coloured ARCH lighting for JKWeb; it is never for retail `JK.EXE`. See [the reverse bridge](RECIPES.md#mots-multiplayer-maps-for-jedi-knight-reverse-bridge) and the [RC11 notes](docs/releases/0.2.0-rc11.md). **Space Soldiers 3 MP Beta 8.5b** joins **Gameplay mods** as a prototype.

**Mod Repairs** produces Jedi Knight GOBs from your original ZIP and your JK installation. Choose **Space Soldiers 3 Guns v3** to repair multiplayer shots or **Perfect Dark: Felicity** to restore its floor and wall tiles. Select **Gameplay mods** or **Custom levels** for their MotS conversions.

Both new December levels appear under **Custom levels** with the **Multiplayer** filter. Choose **GoldenEye Bunker** for the Severnaya map by ID_Junkguy and ID_Matt, or **Perfect Dark: Felicity** for SM Sith Lord’s map. Each works as a standalone episode. The GoldenEye and UWP 4: Perfect Darkness weapon sets are separate selections in **Mods**.

Space Soldiers 3 Guns v3 now uses recipe revision 3. Reconvert the original ZIP and equip every peer with the same v3 startup GOO. Its COG-based multiplayer firing works on both the December 2 and December 4 OpenJKDF2-MotS-Fixes builds. Host the map from its normal MotS multiplayer episode. Heart of the Forest and Shadow Caverns are in **Levels**, and Ninja Kage 7 is in **Mods**. [OpenJKDF2-MotS-Fixes releases](https://github.com/CodaLilitari/OpenJKDF2-MotS-Fixes/releases/tag/mots-fixes-2026.12.04.1)

- [Custom levels, authors and original download URLs](SUPPORTED_CUSTOM_SOURCES.txt)
- [Per-map details and known differences](COMMUNITY_RC1.md) · [Ninja Kage](NINJA_KAGE.md)
- [User guide, installing outputs and updates](packaging/USER_GUIDE.md)
- [Launch/testing guide](TESTING.md) · [Validation and limits](VALIDATION.md)
- [Exact recipes and optional command-line reference](RECIPES.md)
- [Comparison screenshots and artwork provenance](SCREENSHOTS.md)

This remains an experimental compatibility tool. Structural verification and
selected multiplayer host tests are documented; they do not establish complete
gameplay or multi-client parity for every map or mod. Use the recorded limitations
when deciding what to test.

## Updates, credits and terms

Development work: [50 Massassi entries per category](docs/top50/README.md), with
source review and test status tracked separately from released compatibility.

RC8 checks the [portfolio update feed](https://richard-pemberton-research.darkahn.chatgpt.site/downloads/wbw/releases.json)
on launch, downloads packages from that same site, verifies their size and hashes,
and keeps a working fallback. It runs offline; `--no-update` skips the check.
**Install RC8 manually once if you use RC6 or earlier**, then update your shortcut.
Those older launchers cannot discover the portfolio through their GitHub policy.
Application updates and individual recipe revisions remain separate. Optional
source/CLI use requires Python 3.10+: extract the RC8 source ZIP, then run
`python blackwing_launcher.py`. [Updater details](docs/PORTFOLIO_UPDATES.md).

Original tooling by **Andrei Pemberton**, with **Coda Lilitari in Astra Codex**.
Original map and mod authors retain their credits. WBW is separate from our
[OpenJKDF2-MotS-Fixes engine fork](https://github.com/CodaLilitari/OpenJKDF2-MotS-Fixes)
and from upstream OpenJKDF2. No Lucasfilm or LucasArts affiliation is claimed.

The [MIT license](LICENSE) covers our original software and documentation.
Original-content terms remain separate: requiring your originals and publishing
recipes avoids bundling or reuploading those assets, but grants no permission to
redistribute generated levels. See the [provenance and asset boundary](NOTICE.md).
