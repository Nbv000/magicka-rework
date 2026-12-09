# Policy: what may be published, and why

## The short version

This repository holds analysis, documentation and, later, a patcher. It never
holds anything taken from the game.

## Rules

1. **No game material.** No decompiled or original source, no assets, no
   patched or original executables, no save files. Decompiled sources exist
   only on a contributor's machine, in the git-ignored `work/` directory.
2. **A fix is shipped as a patcher.** The patcher modifies the player's own
   installed copy, as an IL rewriter or as a runtime patch. Nothing from the
   game is redistributed.
3. **No DRM or anti-cheat work.** The game's executable has no DRM wrapper
   beyond the Steam API. This project does not touch `steam_api.dll`, copy
   protection, or anything of that kind.
4. **No cheats.** Patches fix defects. They do not change game balance and
   they do not give an advantage in multiplayer.
5. **Third-party material.** The community projects named in the README are
   published without a licence. Their notes are studied and cited; their code
   and text are not copied here.
6. **No personal data.** No local paths containing user names, no account
   identifiers, no e-mail addresses, no raw crash reports or logs.

## Why reverse engineering at all

The game is closed source, no longer maintained, and depends on online
services that have been shut down. Repairing it requires reading its code.

The right to decompile software you own differs by jurisdiction. Among the
provisions usually cited are the exceptions for study and for
interoperability in the EU software directive (2009/24/EC, Articles 5 and 6),
the US fair-use decisions on reverse engineering for interoperability
(*Sega v. Accolade*, *Sony v. Connectix*), and the right of a lawful owner to
decompile for interoperability in the Russian Civil Code (Article 1280).
Whether repairing a defect falls inside those provisions is a legal question
this project cannot answer. This page is not legal advice.

If you hold rights to the game and object to this project, open an issue and
it will be taken seriously.
