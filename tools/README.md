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
