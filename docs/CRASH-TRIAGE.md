# Crash triage: unmodified Magicka 1.10.4.2

## Where the data comes from

When an unhandled .NET exception kills Magicka, the game writes a file named
`errorReport_<date>_<time>_(<n>).txt` into its own directory before it exits.
The file holds the exception with its managed stack trace, followed by a stack
snapshot of every named thread.

The figures below come from 23 such files, collected on one unmodified Steam
installation over three play days in April and July 2026. Three files are
empty; the other 20 contain an exception. None comes from a community patch.

Reproduce the summary on any installation:

    python -I tools/crash_triage.py "<Magicka install directory>"

Every statement below is marked **fact** (read from the reports or from the
binaries) or **hypothesis** (a proposed mechanism, to be confirmed against
decompiled code in phase 0).

Which hypotheses phase 0 confirmed, and where the defects sit in the code:
[PHASE0-FINDINGS.md](PHASE0-FINDINGS.md).

## Threads named in the reports

| Thread | Role |
|---|---|
| `RenderThread` | XNA's `Game.Run` loop on the process's main thread; `Magicka.Game.Draw` |
| `LogicThread` | `Magicka.Game.ThreadedUpdate`: simulation |
| `LoaderThread` | `Magicka.Game.LoaderFunction`: loads levels and starts the play state |
| `WebCalls` | `Magicka.Achievements.AchievementsManager.Worker` |
| `UnNamed` | a thread-pool thread |

## Summary

| # | Exception | Reports | Crashing thread | Where it dies |
|---|---|---|---|---|
| 1 | `NullReferenceException`: "An instance of ParadoxAccountSaveData singleton does not exists." | 9 | `LogicThread` | failure callback of the Paradox account login |
| 2 | `InvalidOperationException` from `GraphicsDevice.Clear`: "no DepthStencilBuffer surface exists" | 3 | `LoaderThread` | `LoadingScreen.EndDraw` |
| 3 | `OutOfMemoryException` | 3 | `LoaderThread` | `PlayState.Initialize` |
| 4 | `SocketException` (WSAENOBUFS, 10055) | 2 | thread pool | GameSparks WebSocket connect |
| 5 | `DeviceLostException` | 2 | `LoaderThread` | `LoadingScreen.Draw` |
| 6 | `NullReferenceException` | 1 | `RenderThread` | `SubMenuCharacterSelect.DrawAvatar` |

Two clusters account for 19 of the 20 reports:

- **Dead online backends** (classes 1 and 4): 11 reports.
- **Scene transition on the loader thread** (classes 2, 3 and 5): 8 reports.
  All three are raised on `LoaderThread` from inside `PlayState.Initialize`.

## Class details

### 1. Failure callback of the Paradox account login: 9 reports

Seven reports end in this stack; the other two differ only in the callback,
`AccountGetDetailsFailedCallback` instead of
`AccountLoginWithSteamTicketFailedCallback`.

```
Magicka.Misc.ScopedSingleton`1.get_Instance()
Magicka.WebTools.Paradox.AccountSequence.GameStartupSequence.AccountLoginWithSteamTicketFailedCallback(String iReason)
Magicka.WebTools.Paradox.ParadoxServices.PendingAsyncOperation`1.EndIfComplete()
Magicka.WebTools.Paradox.ParadoxServices.Update()
Magicka.Game.Update(Single iDeltaTime)
Magicka.Game.ThreadedUpdate()
```

**Facts**

- The message is the game's own: `ScopedSingleton<T>.get_Instance` throws it
  when no instance exists. So `ParadoxAccountSaveData` was not alive when the
  callback ran.
- Both callbacks are failure branches of the startup sequence that talks to
  Paradox: logging in with a Steam ticket, and fetching account details.
- The failure is delivered asynchronously: `ParadoxServices.Update` completes
  the pending operation on the logic thread.
- In December 2026, from one network, `connect.paradoxplaza.com` timed out on
  both HTTP and HTTPS while other `paradoxplaza.com` hosts answered. As things
  stand, the login cannot succeed.

**Hypothesis.** Every game start ends in a failed login. Whether that crashes
depends on timing: if the callback is delivered while the scope that owns
`ParadoxAccountSaveData` is not active, the accessor throws.

**Fix direction.** The failure path must not require the singleton, and a
login to a service that is gone should not be attempted at all.

**How to verify.** Force a login failure at different moments (main menu,
during a level load, in game) and observe whether the callback crashes.

### 2. `GraphicsDevice.Clear` from the loader thread: 3 reports

```
Microsoft.Xna.Framework.Graphics.GraphicsDevice.Clear(ClearOptions options, Color color, Single depth, Int32 stencil, Rectangle[] regions)
Microsoft.Xna.Framework.Graphics.GraphicsDevice.Clear(ClearOptions options, Color color, Single depth, Int32 stencil)
Magicka.GameLogic.GameStates.LoadingScreen.EndDraw()
Magicka.GameLogic.GameStates.PlayState.TryDestroyLoadingScreen()
Magicka.Levels.Level.ChangeScene()
Magicka.Game.LoaderFunction()
```

**Facts**

- The loader thread issues a GPU call at the end of a level change.
- While it does, the render thread is inside `PolygonHead.RenderManager.RenderScene`.
- XNA 3.1's `GraphicsDevice` is not thread-safe.
- The message is what XNA raises when `Clear` is asked to clear the depth or
  stencil buffer while no depth-stencil surface is bound to the device.

**Hypothesis.** A race: at the moment of the call the render thread has a
render target bound that has no depth buffer. The game renders deferred, with
post-processing effects (`RenderDeferredEffect`, `BasicPostProcessingEffect`,
`BloomEffect`), so much of its frame is spent in that state.

**Fix direction.** The loader thread must not touch the device; see phase 3 of
the roadmap.

### 3. Out of memory: 3 reports

All three are raised on `LoaderThread` in `PlayState.Initialize`, called from
`Game.LoaderFunction`. The allocation that fails differs:

- `CharacterTemplate.InitialisePlayerAvatarCache` → `SharedContentManager.Load`
  → `ContentManager.ReadAsset` → `ContentReader.PrepareStream` → `DecompressStream..ctor`
- `Avatar.InitializeCache` → `Avatar..ctor` → `Character..ctor` → `AnimationController..ctor`
- `Avatar.InitializeCache` → `Avatar..ctor` → `MissileEntity..ctor` → `ConditionCollection..ctor`

**Facts**

- The allocations that fail are small.
- The machine has 16 GB of RAM.
- The executable is 32-bit and not large-address-aware, so the process has
  2 GB of user address space.

**Hypothesis.** The address space is exhausted by memory that accumulates
across levels and is never released. The report merely shows where the next
allocation happened to land.

**Fix direction.** The large-address-aware flag is a stopgap that doubles the
address space. The fix is to find what accumulates and release it.

**How to verify.** Log private bytes and managed heap size across repeated
level loads of the unmodified game.

### 4. GameSparks reconnect: 2 reports

```
System.Net.Sockets.Socket.DoBind(EndPoint endPointSnapshot, SocketAddress socketAddress)
System.Net.Sockets.Socket.InternalBind(EndPoint localEP)
System.Net.Sockets.Socket.ConnectAsync(SocketAsyncEventArgs e)
SuperSocket.ClientEngine.ConnectAsyncExtension.OnGetHostAddresses(IAsyncResult result)
...
System.Threading._ThreadPoolWaitCallback.PerformWaitCallbackInternal(...)
```

**Facts**

- `SuperSocket.ClientEngine` is the WebSocket client used by the GameSparks SDK
  the game ships (`GameSparks.dll`, `GameSparks.Api.dll`).
- The exception is thrown on a thread-pool thread. Under .NET 2.0 an unhandled
  exception on a thread-pool thread ends the process.
- The original GameSparks service shut down on 30 September 2022.

**Hypothesis.** The SDK keeps reconnecting to a service that no longer exists;
the attempts exhaust socket buffers, and nothing catches the exception.

**Fix direction.** Remove the dependency, or make its failure silent.

### 5. Device lost while the loader thread presents: 2 reports

```
Microsoft.Xna.Framework.Graphics.GraphicsDevice.Present()
Magicka.GameLogic.GameStates.LoadingScreen.Draw()
Magicka.GameLogic.GameStates.LoadingScreen.FadeIn(Single iTime)
Magicka.GameLogic.GameStates.PlayState.Initialize()
Magicka.Game.LoaderFunction()
```

**Facts**

- `PlayState.Initialize` runs a fade-in loop that draws and presents from the
  loader thread.
- The device is lost at `Present`: focus change, display mode change or a
  driver reset.

**Hypothesis.** The device is lost during that loop, typically after an
alt-tab from exclusive full-screen, and this path has no reset handling.

**Fix direction.** As for class 2, plus real device-lost recovery.

### 6. Null reference in the character-select menu: 1 report

```
Magicka.GameLogic.GameStates.Menu.Main.SubMenuCharacterSelect.DrawAvatar(Texture2D iTexture, Boolean iCustom, Vector3 pColor, Vector2& iPos, Single iScale)
Magicka.GameLogic.GameStates.Menu.Main.SubMenuCharacterSelect.DrawAvatars(Int32 iID, Vector2& iPos)
Magicka.GameLogic.GameStates.Menu.Main.SubMenuCharacterSelect.Draw(Viewport iLeftSide, Viewport iRightSide)
Magicka.GameLogic.UI.Tome.OpenState.Draw(GUIBasicEffect iEffect, Tome iOwner, SubMenu iMenu)
Magicka.GameLogic.UI.Tome.RenderData.PreRenderUpdate(...)
PolygonHead.Scene.UpdatePreRenderRenderers(...)
PolygonHead.RenderManager.RenderScene(...)
```

**Facts.** One occurrence, on the render thread, in the character-select menu.

**Hypothesis.** A texture or an avatar entry is read before an asynchronous
load has filled it.

## Not yet known

- How readily each class reproduces on demand. A stress harness belongs to
  phase 0.
- What grows during a long session (class 3).
