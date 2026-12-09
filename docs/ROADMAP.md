# Roadmap

Work proceeds in phases, in a fixed order: solo stability, then co-op, then a
native Linux build. Each phase has an exit criterion that can be checked, and
each one leaves the game playable. No dates are promised.

## Principles

- **Fix on the original runtime first.** Phases 0 to 4 stay on .NET 3.5 and
  XNA 3.1, where the game's code compiles as it is. Porting is the last phase.
- **Prove every fix.** A crash class is closed when it reproduces on the
  unmodified game and no longer reproduces on the patched build.
- **Defect fixes only.** Patches keep the network protocol intact and add no
  cheats.
- **Keep the version string.** A patched build must still report `1.10.4.2`,
  otherwise unpatched players cannot join it.
- **Nothing from the game is published.** See [POLICY.md](POLICY.md).

## Phase 0: recon (in progress)

Turn the crash reports into located code paths.

- Done: the managed assemblies are decompiled into a local, unpublished tree.
- Done: five of the six crash classes are traced to a defect in the code; the
  sixth has three known contributors and needs measurement. Findings:
  [PHASE0-FINDINGS.md](PHASE0-FINDINGS.md).
- Done: the unmodified game is compared with the published community patch.
- Done: the integrity checks and the compatibility rules are established.
- Open: a stress harness — repeated scene changes, alt-tab during a load,
  leaving the menu while the login sequence is still running.
- Open: a memory baseline across repeated level loads, on the unmodified game.

Exit: every crash class reproduces on demand on the unmodified game.

## Phase 1: rebuild spike

Decide how fixes are authored. Decompiled code is not a project: the question
is whether it can be compiled back into a working game on the original
runtime.

- Export the decompiled code to a C# project and make it compile.
- Smoke-test the result against the original: menu, a level, save and load.

Exit: a rebuilt executable that passes the smoke test, or a written decision
to author fixes as IL rewrites instead.

## Phase 2: solo stability

Close the six known crash classes.

- Dead backends: stop the game from depending on services that are gone
  (classes 1 and 4).
- Address space: the large-address-aware flag as a stopgap; find and release
  what accumulates (class 3).
- Device loss: recover from it, or make it not happen (class 5).
- Scene transition: the loading screen that starts before the render thread
  has stopped (class 2).
- The character-select menu (class 6).

Exit: in a stress loop (repeated level transitions, alt-tab, a long session)
none of the six classes reproduces on the patched build, while the unmodified
game still shows them.

## Phase 3: one thread owns the GPU

Remove the class of races, not only its known instances.

XNA 3.1's `GraphicsDevice` is not thread-safe. Today the loader thread clears
and presents while the render thread draws. Route all GPU work to the render
thread. The same goes for GPU resources: the community patch guards the
render loop against vertex buffers that a scene unload has already disposed,
a race this project has yet to trace.

Exit: a harness that perturbs the timing of scene transitions cannot make the
game crash.

## Phase 4: co-op

Make multiplayer dependable.

- Recon first: transport, protocol, what is simulated where, how timeouts work.
- Fix disconnects on long cut-scenes and slow hosts.
- Replace the dead matchmaking with something that works for direct and
  Steam-friends play.
- Constraint: patched and unpatched clients stay compatible unless a change is
  explicitly marked as breaking.

Exit: a two-player run through a chapter with no unexplained disconnect, and
written protocol notes.

## Phase 5: native Linux (exploratory)

A 64-bit build on a modern runtime, FNA or MonoGame.

Obstacles that are known but not yet sized:

- Content is XNA 3.1 XNB (container format version 4); the port targets expect
  XNA 4.0 content.
- Compiled shaders are Direct3D 9 effects and must be recompiled.
- Audio is XACT sound banks.
- Steam integration goes through a mixed-mode wrapper.
- Thirty-two-bit assumptions, if any, across roughly 175 thousand lines.

Exit: the game runs a level on Linux without a compatibility layer.

## Risks

- The crashes depend on timing, so they are hard to reproduce. The harness
  matters as much as the fixes.
- A decompile-and-recompile round trip can change behaviour silently:
  floating-point evaluation order, compiler-generated code. The rebuild spike
  is gated by a smoke test for that reason.
- A multiplayer change that alters the protocol splits the players. Avoided by
  default.
