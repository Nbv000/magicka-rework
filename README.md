# magicka-rework

Source-level repair of **Magicka** (Arrowhead Game Studios / Paradox
Interactive, 2011): make solo play stable first, then co-op, and eventually
move the game off its 32-bit XNA runtime to native Linux.

**Status: phase 0, recon. Nothing is patched yet and there is nothing to
download.** Five of the six known crash classes are traced to a defect in the
code; none has been reproduced on demand yet, and no fix has been written.
What exists today is crash triage, code-level findings, engine notes, analysis
tooling and a plan.

## The problem

Magicka's current Steam build (1.10.4.2) is a 32-bit .NET 3.5 game on XNA 3.1.
It crashes for reasons that are built into its code:

- it talks to two online backends that no longer exist;
- three of its threads reach one Direct3D 9 device, which is not thread-safe;
- long sessions leak until the process runs out of address space.

20 crash reports from one unmodified installation over three play days:

| Cluster | Reports | Crash classes |
|---|---|---|
| Dead online backends | 11 | failed Paradox login callback (9), GameSparks reconnect (2) |
| Scene transition on the loader thread | 8 | `GraphicsDevice.Clear` (3), out of memory (3), device lost (2) |
| Menu | 1 | null reference in character select |

Stacks and analysis: [docs/CRASH-TRIAGE.md](docs/CRASH-TRIAGE.md).

## Why this is tractable

The game is unobfuscated C#. `Magicka.exe` is pure IL with its original names:
2,054 types, 15,788 methods, about 1.7 MiB of IL. It decompiles to something
close to its original source, it can be debugged with an ordinary managed
debugger, and its defects can be fixed in code instead of by binary hooks.

## Goals, in order

1. **Solo stability.** Remove every known crash class, the leaks, and the
   alt-tab and device-loss failures.
2. **Co-op.** Understand the netcode, fix disconnects and timeouts, replace
   the dead matchmaking.
3. **Native Linux**, later. Move off XNA 3.1 and x86 onto a modern runtime.

## Principles

- **Fix on the original runtime first.** Porting is the last phase, not the first.
- **Prove every fix.** A crash class is closed when it reproduces on the
  unmodified game and no longer reproduces on the patched build.
- **Defect fixes only.** Patches keep the network protocol intact and add no cheats.
- **Nothing from the game is published here.** Fixes will ship as a patcher
  applied to your own copy. See [docs/POLICY.md](docs/POLICY.md).

## Layout

| Path | Content |
|---|---|
| `docs/PHASE0-FINDINGS.md` | What the code shows for each crash class |
| `docs/ROADMAP.md` | Phases, exit criteria, risks |
| `docs/CRASH-TRIAGE.md` | The six crash classes, with stacks |
| `docs/ARCHITECTURE.md` | Assemblies, threads, content, online services |
| `docs/POLICY.md` | What may be published, and why |
| `tools/` | Read-only analysis scripts, Python standard library only |
| `work/` | Local only, git-ignored: decompiled sources, game copies, logs |

## Tooling

    python -I tools/crash_triage.py "<Magicka install directory>"
    python -I tools/assembly_info.py --pinvoke "<Magicka install directory>\Magicka.exe"

## Prior art

- **[magicka-patch](https://github.com/Alexander-Aue-Johr/magicka-patch)**
  (Alexander Aue-Johr): reverse-engineered fixes, distributed as a patched
  executable. Its published notes independently describe several of the leak
  mechanisms this project is after.
- **JigLibX** and **XNAnimation**: the open-source physics and animation
  libraries Magicka is built on.

## Disclaimer

This is an unofficial project by players of the game. It is not affiliated
with or endorsed by Paradox Interactive or Arrowhead Game Studios. Magicka is
a trademark of its respective owner. You need your own copy of the game.
