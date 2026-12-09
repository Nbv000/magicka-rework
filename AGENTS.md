# Notes for AI agents and contributors

This project repairs a closed-source game from the outside. The rules below
exist because one careless commit can put someone else's intellectual property
or a user's private data into a public repository.

## Hard rules

1. **Nothing from the game goes into git.** No decompiled source, no assets,
   no executables, no save files, no raw crash reports. All of that lives in
   `work/`, which is git-ignored. Before committing, look at `git status` and
   `git ls-files`.
2. **The game installation is read-only by default.** Never modify, move or
   delete files in the installed game directory unless its owner asks for it
   in the current session. Experiments run on a copy under `work/`.
3. **Projects without a licence are read, not copied.** `magicka-patch` and
   `MagickaFix` have no licence: cite them by link and describe what you
   learned in your own words. Do not paste their text or code.
4. **No personal data.** No user names in paths, no account identifiers, no
   e-mail addresses.
5. **Say what is verified.** In `docs/`, mark each claim as a fact or a
   hypothesis. A fix counts as done only after the failure was reproduced on
   the unmodified game and no longer reproduces on the patched build.

## Working habits

- Scripts live in `tools/`, take paths as arguments, and are run with
  `python -I`. They read game files as bytes; they never load or execute them.
- Findings go in `docs/`. Everything that must not be published goes in `work/`.
- Documents are written in English. Code comments explain why, not what.
- When a tool or a claim turns out wrong, fix the cause and record the lesson
  next to the code or claim, not only in the conversation.
