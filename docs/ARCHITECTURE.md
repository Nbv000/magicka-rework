# Engine notes

Facts read from the binaries of Steam build 1.10.4.2 and from the crash
reports. Names of namespaces, types and methods come from the assembly
metadata; no code is reproduced here.

To reproduce the binary facts:

    python -I tools/assembly_info.py --pinvoke "<Magicka install directory>\Magicka.exe"

## Runtime

| | |
|---|---|
| Executable | `Magicka.exe`, 3,524,096 bytes, version 1.10.4.2 |
| Kind | .NET assembly, pure IL, x86-only (`32BITREQ`), not large-address-aware, no strong name |
| CLR | v2.0.50727, the runtime of .NET Framework 3.5 (its installer is bundled in `Dependencies\`) |
| Graphics | XNA Game Studio 3.1 (`xnafx31_redist.msi`), Direct3D 9 |
| Code size | 2,054 types, 15,788 methods, 18,141 fields, 1.69 MiB of IL — roughly 150 to 200 thousand lines of C# |

The assembly is not obfuscated: namespaces, types and methods carry the names
the developers gave them.

## Assemblies in the game directory

| File | Kind | Role |
|---|---|---|
| `Magicka.exe` | managed, IL-only | the game: logic, levels, UI, networking, web services |
| `PolygonHead.dll` | managed, IL-only | the team's rendering library: scene, render manager, effects, particles, lights, content pipeline (191 types) |
| `JigLibX.dll` | managed, IL-only | physics; open-source JigLibX |
| `XNAnimation.dll` | managed, IL-only | skinned-model animation; open-source XNAnimation |
| `SteamWrapper.dll` | managed, mixed-mode (C++/CLI) | wrapper over `steam_api.dll`; 193 types in the `SteamWrapper` namespace |
| `XInputHelper.dll` | managed, mixed-mode (C++/CLI) | XInput controller input |
| `GameSparks.dll`, `GameSparks.Api.dll`, `BouncyCastle_GameSparks.dll` | managed, IL-only | SDK of a backend that was shut down on 30 September 2022 |
| `PopsApiWrapper.dll` | managed, IL-only | 119 P/Invokes into `pops_api.dll`: accounts, achievements, telemetry, store, mods, social features |
| `pops_api.dll` | native | Paradox online services SDK |
| `PdxConnect.dll` | native | Paradox Connect |
| `Interop.UPNPLib.dll` | managed, COM interop | UPnP port mapping for hosting |
| `steam_api.dll` | native | Steamworks |

`Magicka.exe` itself declares six P/Invokes: `QueryPerformanceCounter`,
`QueryPerformanceFrequency`, `GetCurrentThreadId`, `LoadCursorFromFile`,
`TranslateMessage` and `MapVirtualKey`.

The executable has no DRM wrapper: it is a plain .NET assembly accompanied by
`steam_appid.txt`.

## Threads

Four named threads appear in every crash report:

- `RenderThread`: XNA's `Game.Run` on the main thread; `Magicka.Game.Draw`.
- `LogicThread`: `Magicka.Game.ThreadedUpdate`; the simulation.
- `LoaderThread`: `Magicka.Game.LoaderFunction`; runs queued tasks such as
  reading the profile, starting a level and changing scenes.
- `WebCalls`: `Magicka.Achievements.AchievementsManager.Worker`.

Network clients additionally use thread-pool threads.

How they cooperate, from `Magicka.Game`:

- The logic thread writes each simulation step into one of three data
  channels; the render thread renders them in order, inside a lock on the
  graphics device.
- While a level loads, the render thread is switched off. The loader thread
  then owns the screen and draws the loading screen itself.
- When the device is about to reset, the logic thread is suspended until the
  reset is over. The loader thread is not.

XNA 3.1's `GraphicsDevice` is not thread-safe, and not every path respects
that; see [PHASE0-FINDINGS.md](PHASE0-FINDINGS.md), classes 2 and 5.

## Integrity checks

The game checks its own files in two places; neither looks at the code.

- `Magicka.DRM.HackHelper.CoreCheck` hashes 329 item files under
  `content/data`. If one differs, the game runs in a "modified" state: the
  menu says so, achievements and some profile progress are not awarded, and
  "VAC" lobbies stay closed.
- `Program.Main` compares the SHA-256 of `steam_api.dll` with an expected
  value and refuses to start on a mismatch.

## Multiplayer compatibility

A client sends its game version, built from the assembly's version string,
and a server refuses a different one. Lobbies are filtered on the same
string. A patched build therefore plays with an unpatched one as long as it
keeps `1.10.4.2`.

## Code map

Types per namespace group, from the assembly metadata. Nested types are not
counted here.

| Namespace group | Types | Content |
|---|---|---|
| `Magicka.GameLogic.Entities.*` | 316 | characters, avatars, items, bosses, abilities, buffs |
| `Magicka.Levels.*` | 181 | levels, triggers, trigger actions and conditions |
| `Magicka.GameLogic.UI.*` | 174 | menus, HUD, popups, the Tome |
| `Magicka.WebTools.*` | 79 | Paradox account and telemetry, GameSparks, monetisation, GDPR consent |
| `Magicka.GameLogic.GameStates.*` | 68 | menu, play state, loading screen, in-game menus |
| `Magicka.Network` | 84 | multiplayer |
| `Magicka.Graphics.*` | 47 | effects, lights |
| `Magicka.AI.*` | 35 | agents and agent states |
| `Magicka.CoreFramework.*` | 33 | game system, JSON, HUD customisation, error handling |
| `Magicka.GameLogic.Spells.*` | 28 | spells and spell effects |
| `Magicka.Physics` | 15 | JigLibX integration |
| `Magicka.Achievements` | 14 | achievements |
| `Magicka.GameLogic.Controls.*` | 12 | input, DirectInput |
| `Magicka.PathFinding` | 8 | path finding |
| `Magicka.ContentReaders` | 4 | custom XNA content readers |

## Content

`Content\` is about 1.4 GB:

- 4,308 `.xnb` files: XNA binary assets in container format version 4 (XNA
  Game Studio 3.1), LZX-compressed, loaded through
  `Magicka.SharedContentManager` and custom content readers.
- 1,440 XML files: spell, effect, dialogue and cut-scene data.
- 48 `.lvl` level files.
- XACT audio (`.xwb` wave banks, `.xsb` sound banks, `.xgs` settings): 652 MB.
- About 50 compiled effects in `Content\Shaders`: deferred shading,
  post-processing, skinning, particles, lights.

## Online services

| Service | Evidence | State |
|---|---|---|
| Paradox Connect | `Magicka.WebTools.Paradox.*`, `PdxConnect.dll`; hosts `connect.paradoxplaza.com` and `api.paradoxplaza.com` | the login host did not answer in December 2026; its failure path crashes (triage class 1) |
| POPS | `pops_api.dll`, `PopsApiWrapper.dll` | not checked |
| GameSparks | `GameSparks*.dll` | shut down on 30 September 2022; its reconnect crashes (triage class 4) |
| Steam | `SteamWrapper.dll`, `steam_api.dll` | the only backend still in operation |

## Storage

Saves, the profile and settings live in `SaveData\` inside the game directory
(`campaign.sav`, chapter saves `ch_*.sav`, `Profile.sav`, `Settings.sav`,
`DLCData.sav`). Crash reports are written to the game directory itself.

## What follows from this

1. The executable is plain IL. It can be rewritten with Mono.Cecil, edited in
   a managed debugger, and decompiled to something close to its source.
2. XNA 3.1 exists for x86 only. A 64-bit build needs a different framework.
3. Three threads reach one Direct3D 9 device.
4. Two of the game's online backends are gone, and the failure path of one of
   them crashes the game.
5. The integrity checks cover content, not code, so a bug-fix patch to the
   executables leaves the game's "unmodified" state intact.
