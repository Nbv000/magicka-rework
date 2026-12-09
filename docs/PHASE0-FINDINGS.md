# Phase 0 findings: the crash classes in the code

This page records what a read-only pass over the decompiled, unmodified game
established for each crash class of [CRASH-TRIAGE.md](CRASH-TRIAGE.md).
Method and type names are quoted; no code is reproduced.

"Confirmed" below means the defect was read in the code and matches the crash
stacks. None of it has been reproduced on demand yet; that is the remaining
work of this phase.

| Class | Status | Defect |
|---|---|---|
| 1. Paradox login callback | Confirmed | A singleton that lives only in the menu is used by callbacks that arrive after the menu is gone |
| 2. `Clear` without depth buffer | Confirmed | The scene-change loading screen starts before the render thread is stopped |
| 3. Out of memory | Partly | Address-space exhaustion is certain; three contributors found in code, growth not yet measured |
| 4. GameSparks reconnect | Confirmed | The reconnect delay of a dead service overflows and the connect attempts are never caught |
| 5. Device lost at `Present` | Confirmed | During a level load only the loader thread draws, and nothing resets a lost device |
| 6. Null reference in the menu | Hypothesis | Avatar thumbnails are read while the profile is still being loaded |

## How the game uses its threads

Facts from `Magicka.Game`.

- **Render thread** (the main thread). `Game.Draw` renders inside a lock on
  the graphics device. It consumes *data channels* A, B and C that the logic
  thread has filled. `DisableRendering` makes it skip frames; it confirms
  that it has stopped, and `RenderingEnabled` then reads false.
- **Logic thread**. `Game.ThreadedUpdate` runs the simulation steps:
  game states, networking, achievements, Paradox and GameSparks updates.
- **Loader thread**. `Game.LoaderFunction` runs queued tasks, among them
  reading the profile, `PlayState.Initialize` and `Level.ChangeScene`.
- **Level-loading protocol.** The render thread is disabled, the loader waits
  for its confirmation, and from then on the loader thread owns the screen:
  `LoadingScreen` draws and presents the loading screen.
- **Device reset.** When the device is about to reset, the game suspends the
  logic thread until the reset is over. The loader thread is not suspended.

## Class 1: the Paradox login callback — confirmed

- `ParadoxAccountSaveData` is a `ScopedSingleton`. `MenuState.OnEnter` creates
  it and `MenuState.OnExit` destroys it: it exists only while the menu is
  showing.
- The main menu starts `GameStartupSequence`, the account login
  (`Tome.ShowNextLegalDocument`, once the legal documents are out of the way).
  Its requests are asynchronous; every one of its callbacks, successful or
  not, reads `ScopedSingleton<ParadoxAccountSaveData>.Instance` without
  checking that the instance exists.
- Callbacks are delivered by `ParadoxServices.Update`, which the logic thread
  calls once per frame, for as long as the game runs.
- `ParadoxAccountSaveData.Instance` throws the exact exception of the reports
  when no instance exists.

So the failure is: the player leaves the menu before the login sequence has
finished, the menu destroys the singleton, and the next callback crashes the
logic thread.

Two details explain the stacks:

- Both reported callbacks are failure branches, `AccountLoginWithSteamTicketFailedCallback`
  and `AccountGetDetailsFailedCallback`.
- `ParadoxServices.PendingAsyncOperation.EndIfComplete` invokes the normal
  callback inside a `try`. When that callback throws, the `catch` calls the
  failure callback, which throws the same exception again, this time unguarded.
  That is why the reports always name a failure callback.

Because the login service no longer answers, the login takes the failure
branch, so the sequence is running while the player is in the menu and may
still be running when they press Play.

Side finding: `GameStartupSequence.AccountGetMergeStatusCallback` sleeps the
logic thread for two seconds while it polls the merge status.

Fix direction: guard every access with `ScopedSingleton.HasInstance`, and stop
the sequence when the menu is left.

## Class 2: `Clear` without a depth buffer — confirmed

`LoadingScreen` has three properties that matter here:

- `Initialize` in managed mode saves the device's depth-stencil buffer and
  then sets the device's depth-stencil buffer to none. It also saves the
  current render state.
- `Draw` changes render state, draws and presents. It never takes the lock
  that the render thread holds while rendering.
- `EndDraw` takes the lock, clears the target, depth and stencil buffers, and
  only afterwards restores the saved depth-stencil buffer. XNA raises exactly
  the reported exception when a clear includes depth or stencil and the device
  has no depth-stencil buffer.

There are two callers, and they differ:

- `PlayState.Initialize` does it right: it disables rendering, creates the
  loading screen under the device lock, and waits until `RenderingEnabled`
  is false.
- `PlayState.HookupLoadingScreen`, used by `Level.ChangeScene`, calls
  `Initialize` first and disables rendering afterwards, without the lock and
  without waiting. It then calls `FadeIn`, which presents, still without
  waiting for the render thread to stop.

So at a scene change the loading screen captures the device state and removes
its depth buffer while the render thread is still drawing. What the device
looks like by the time `EndDraw` runs depends on how the last render frame
interleaved with it; in the unlucky ordering the depth buffer is gone, and
`EndDraw` throws. That matches the report path exactly:
`Level.ChangeScene` → `TryDestroyLoadingScreen` → `LoadingScreen.EndDraw`.

Fix direction: give `HookupLoadingScreen` the order and the handshake that
`PlayState.Initialize` already has, and restore the depth buffer before
clearing in `EndDraw`.

## Class 5: device lost at `Present` — confirmed

- The reported path is `PlayState.Initialize` → `LoadingScreen.FadeIn` →
  `LoadingScreen.Draw` → `Present`, on the loader thread.
- `LoadingScreen.Draw` presents and does not handle a lost device.
- XNA resets a lost device from the game's `BeginDraw`, which Magicka calls
  from `Game.Draw`. During a level load `Game.Draw` returns early, so nobody
  resets the device for as long as the load takes.

So a device loss during a level load, typically an alt-tab from exclusive
full-screen, reaches the loader thread's `Present` and kills the game. The
last point rests on XNA's documented behaviour and has to be confirmed by
reproduction.

Fix direction: handle device loss on the loader-thread path, or make device
loss rare by defaulting to a windowed or borderless mode.

## Class 4: GameSparks reconnect — confirmed

- `Game.Initialize` starts the GameSparks SDK and `Game.Update` drives it
  once per logic frame.
- The SDK's reconnect delay is a random value below the base delay times two
  to the power of the attempt, capped at a maximum. The product is computed in
  32-bit integers before the cap is applied (`GSInstance.ComputeSleepPeriod`).
  The base is 2000 ms and the maximum is 60000 ms, so at the 21st attempt the
  product overflows to −100 663 296: the delay comes out negative and the
  random draw over it throws.
- The SDK's `EnsureConnected` reopens the WebSocket whenever it is neither
  open nor connecting. The endpoint it uses is `ws.gamesparks.net`.
- The connect runs on a thread-pool thread, which is where the reported
  `SocketException` (socket buffers exhausted) is raised, and nothing on that
  path catches it.
- The service was shut down on 30 September 2022, so the attempts never
  succeed.

What is not established is the exact step from the overflow to exhausted
socket buffers; a reconnect on every timer tick is the likely link.

Fix direction: do not start the SDK. Every consumer in the game already has a
branch for "GameSparks unavailable"; those branches have to be checked one by
one.

## Class 3: out of memory — partly confirmed

What is certain:

- The process is 32-bit and not large-address-aware: 2 GB of address space.
- The reports show small allocations failing, so the space was already gone
  when the level started loading.

Three behaviours found in the code that work in that direction:

1. `LoadingScreen.Initialize` creates a full-screen render target that it
   never uses and never disposes. At 1920 by 1080 that is about 8 MB of
   address space per managed-mode loading screen, and one is started at every
   scene change. The same method creates a new `GUIBasicEffect` each time
   without disposing the previous one.
2. `CharacterTemplate.InitialisePlayerAvatarCache` loads a character template
   for every avatar in the player's profile at every level start, whether or
   not anyone plays it. One of the reports fails inside this call.
3. `PlayState` has a finalizer, and the finalizer calls `Dispose`. `Dispose`
   clears caches and singletons that belong to whichever level is current.
   If a stale `PlayState` is finalized while a new level runs, the finalizer
   thread clears the new level's state.

Not yet known: what actually grows over a long session. The memory baseline
across repeated level loads is the next step, and the large-address-aware
flag is a stopgap in the meantime.

## Class 6: null reference in the menu — hypothesis

`SubMenuCharacterSelect.DrawAvatar` dereferences the texture it is given.
Its caller takes that texture from the `Thumb` of an entry in the profile's
avatar list, indexed by position. The profile is read on the loader thread
(`Profile.Read`, queued by `Game.Initialize`) and that read locks the
collection. The drawing code reads the collection without that lock. The
supposition is a thumbnail that is not loaded yet; one occurrence is too
little to say more.

## Integrity checks and multiplayer compatibility

Facts that decide how fixes may be shipped.

- **The game's integrity check covers content, not code.** `HackHelper.CoreCheck`
  hashes 329 files, all of them item data under `content/data`. A modified
  `Magicka.exe` or `PolygonHead.dll` does not change the result.
- **The game has an explicit mode for modified content.** If a core file is
  modified, the menu shows the version with " (Modified)", achievements and
  some profile progress are no longer awarded, and "VAC" lobbies are closed
  to the player. This project does not touch that mechanism.
- **The startup check in `Program.Main` hashes `steam_api.dll` only**, to
  make sure the Steam API is the expected version.
- **Multiplayer compatibility is decided by version, not by hash.** The client
  sends `Game.Version`, built from the assembly's version string, and the
  server refuses a different one. The SHA-256 of the executable is computed
  by `AchievementsManager` and is not used by the network code.

Consequences for this project:

1. Bug-fix patches to the executables leave the game in its unmodified state.
2. A patched build can play with an unpatched one as long as it keeps the
   version string `1.10.4.2`. This is a rule for every patch.

## What the published community patch changes

Read from a comparison of the unmodified assemblies with the MagickaFix v1.4
binaries, after decompiling both. Stated in our own words.

Defect fixes that match our findings:

- the client timeout of a host is raised from 60 to 120 seconds, so that long
  cut-scenes no longer get clients kicked;
- the achievements worker thread, which only talked to dead services, is no
  longer started;
- requests to the dead Paradox store and wallet are removed;
- downloading files from dead URLs no longer throws;
- in the render library's scene, the render loop stops binding vertex buffers
  that have already been disposed, and inserting a post-effect takes the
  render lock. This points at a race this project has not yet traced: the
  render thread drawing objects that a scene unload has already released;
- the loop that collects characters is changed to skip the last entity. The
  comparison does not show why;
- the controller scan survives a missing DirectX, for Wine and Proton.

Changes this project will not take, because they bypass the game's licensing
and integrity checks rather than fix a defect:

- the integrity check is disabled;
- a DLC avatar is marked licensed for everyone;
- locked DLC robes are shown as unlocked;
- the `steam_api.dll` version check is removed.

The large-address-aware flag and the decompilation artefacts (enumerations
printed as numbers) account for the rest of the differences.

## What remains for phase 0

- A stress harness: repeated scene changes, alt-tab during a load, leaving
  the menu at different moments after start.
- A memory baseline across repeated level loads, on the unmodified game.
- Reproduction of each class on demand, so that fixes can be proven.
