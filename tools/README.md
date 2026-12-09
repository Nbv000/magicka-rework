# tools/

Read-only analysis scripts. They take paths as arguments, use only the Python
standard library, and never load or execute game code: the game's files are
read as bytes.

Run them with `python -I` so that nothing in the current directory can shadow
an imported module, and keep the scripts here rather than copying them next to
the game.

## crash_triage.py

Clusters the `errorReport_*.txt` files in a game directory into crash classes
and prints a Markdown summary with one example stack per class.

    python -I crash_triage.py "<Magicka install directory>"

## assembly_info.py

Static inspection of a .NET assembly: header flags (IL-only, 32-bit required,
large-address-aware), type and method counts, IL volume, type counts per
namespace, and P/Invoke imports.

    python -I assembly_info.py --pinvoke "<Magicka install directory>\Magicka.exe"

## Decompiling (local only)

Decompiled sources never leave `work/`. The console decompiler of dnSpyEx, in
its .NET Framework build, needs no installation:

1. Download `dnSpy-netframework.zip` from the latest release of
   <https://github.com/dnSpyEx/dnSpy> and check it against the `sha256`
   digest GitHub lists for the asset.
2. Unpack it into `work/tools/dnspy/`.
3. Copy the assemblies to decompile into `work/bin/<name>/` and run:

       work/tools/dnspy/dnSpy.Console.exe --no-sln --threads 4 --asm-path work/bin/<name> -o work/src/<name> work/bin/<name>/Magicka.exe work/bin/<name>/PolygonHead.dll

The output carries the metadata token and RVA of every member in comments.
Strip those lines before comparing two decompilations of the same assembly,
otherwise every file differs.
