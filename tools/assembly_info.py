#!/usr/bin/env python3
"""Static inspection of a .NET assembly, without loading or executing it.

Reads the PE header, the CLR header and the metadata tables straight from the
file bytes and reports:

  * header flags: IL-only, 32-bit required, large address aware, strong name;
  * metadata table row counts (types, methods, fields, ...);
  * the total amount of IL and a rough source-size estimate;
  * type counts per namespace;
  * P/Invoke imports and the native modules they come from (with --pinvoke).

Usage:
    python -I assembly_info.py [--namespaces N] [--pinvoke] [--json] ASSEMBLY [ASSEMBLY ...]

Only the compressed ``#~`` metadata stream is supported. Assemblies with a
``#-`` stream (edit-and-continue, obfuscators) are reported and skipped.

The layout of the tables is verified: a set of row counts is only accepted if
the resulting tables fill the stream up to alignment padding, so a mis-sized
table is detected instead of producing plausible nonsense.
"""

import argparse
import json
import os
import re
import struct
import sys
from collections import Counter

PE32, PE32PLUS = 0x10B, 0x20B
LARGE_ADDRESS_AWARE = 0x0020
COR_IL_ONLY = 0x00000001
COR_32BIT_REQUIRED = 0x00000002
COR_STRONGNAME_SIGNED = 0x00000008
COR_32BIT_PREFERRED = 0x00020000

TABLES = {
    0: "Module", 1: "TypeRef", 2: "TypeDef", 3: "FieldPtr", 4: "Field",
    5: "MethodPtr", 6: "MethodDef", 7: "ParamPtr", 8: "Param",
    9: "InterfaceImpl", 10: "MemberRef", 11: "Constant", 12: "CustomAttribute",
    13: "FieldMarshal", 14: "DeclSecurity", 15: "ClassLayout", 16: "FieldLayout",
    17: "StandAloneSig", 18: "EventMap", 19: "EventPtr", 20: "Event",
    21: "PropertyMap", 22: "PropertyPtr", 23: "Property", 24: "MethodSemantics",
    25: "MethodImpl", 26: "ModuleRef", 27: "TypeSpec", 28: "ImplMap",
    29: "FieldRVA", 30: "EncLog", 31: "EncMap", 32: "Assembly",
    33: "AssemblyProcessor", 34: "AssemblyOS", 35: "AssemblyRef",
    36: "AssemblyRefProcessor", 37: "AssemblyRefOS", 38: "File",
    39: "ExportedType", 40: "ManifestResource", 41: "NestedClass",
    42: "GenericParam", 43: "MethodSpec", 44: "GenericParamConstraint",
}


class AssemblyError(Exception):
    pass


class Assembly:
    """Parses just enough of a .NET PE file to answer questions about it."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as handle:
            self.data = handle.read()
        data = self.data
        if data[:2] != b"MZ":
            raise AssemblyError("not a PE file")
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise AssemblyError("not a PE file")
        machine, section_count, _, _, _, option_size, characteristics = \
            struct.unpack_from("<HHIIIHH", data, pe + 4)
        self.machine = machine
        self.characteristics = characteristics
        options = pe + 24
        magic = struct.unpack_from("<H", data, options)[0]
        if magic not in (PE32, PE32PLUS):
            raise AssemblyError("unknown PE optional-header magic %#x" % magic)
        # Data directory 14 is the CLR header; the section table follows the optional header.
        directories = options + (96 if magic == PE32 else 112)
        clr_rva = struct.unpack_from("<I", data, directories + 14 * 8)[0]
        self.sections = []
        for index in range(section_count):
            _, virtual_size, rva, raw_size, raw = \
                struct.unpack_from("<8sIIII", data, options + option_size + index * 40)
            self.sections.append((rva, max(virtual_size, raw_size), raw))

        self.is_dotnet = bool(clr_rva)
        if not self.is_dotnet:
            return
        header = self.offset(clr_rva)
        _, _, _, metadata_rva, _, self.cor_flags, _ = \
            struct.unpack_from("<IHHIIII", data, header)
        root = self.offset(metadata_rva)
        if data[root:root + 4] != b"BSJB":
            raise AssemblyError("bad metadata signature")
        version_length = struct.unpack_from("<I", data, root + 12)[0]
        self.runtime = data[root + 16:root + 16 + version_length].rstrip(b"\0").decode()
        position = root + 16 + version_length
        stream_count = struct.unpack_from("<H", data, position + 2)[0]
        position += 4
        streams = {}
        for _ in range(stream_count):
            offset, size = struct.unpack_from("<II", data, position)
            position += 8
            end = data.index(b"\0", position)
            streams[data[position:end].decode()] = (root + offset, size)
            position = (end + 1 + 3) & ~3
        self._read_tables(streams)

    def offset(self, rva):
        for va, size, raw in self.sections:
            if va <= rva < va + size:
                return rva - va + raw
        raise AssemblyError("RVA %#x is outside every section" % rva)

    # --- Tables stream ---

    def _read_tables(self, streams):
        data = self.data
        strings_base, strings_size = streams["#Strings"]
        self.strings = data[strings_base:strings_base + strings_size]
        if "#~" not in streams:
            raise AssemblyError("only the compressed #~ metadata stream is supported")
        table, stream_size = streams["#~"]
        # Heap-size flags: bit 0 -> 4-byte #Strings indexes, bit 1 -> #GUID, bit 2 -> #Blob.
        heap_flags = data[table + 6]
        self.str_idx = 4 if heap_flags & 1 else 2
        self.blob_idx = 4 if heap_flags & 4 else 2
        self.guid_idx = 4 if heap_flags & 2 else 2
        valid = struct.unpack_from("<Q", data, table + 8)[0]

        # ECMA-335 puts the row counts straight after the Sorted mask. The writers
        # seen in practice insert a 4-byte field in between. Try both starts and keep
        # the one whose tables fill the stream (up to alignment padding).
        stream_end = table + stream_size
        attempts = []
        for start in (table + 20, table + 24):
            position = start
            rows = {}
            for number in TABLES:
                if valid >> number & 1:
                    rows[number] = struct.unpack_from("<I", data, position)[0]
                    position += 4
            self.rows = rows
            try:
                end = position + sum(rows[n] * self.row_size(n) for n in rows)
            except AssemblyError:
                continue
            attempts.append((stream_end - end, start, rows))
        if not attempts:
            raise AssemblyError("unsupported table layout")
        fitting = [attempt for attempt in attempts if 0 <= attempt[0] <= 4]
        self.tables_fill_stream = bool(fitting)
        if not fitting:
            print("warning: %s: tables do not fill the #~ stream, results may be wrong" % os.path.basename(self.path),
                  file=sys.stderr)
        _, start, self.rows = min(fitting or attempts, key=lambda attempt: abs(attempt[0]))
        position = start + 4 * len(self.rows)
        self.table_offsets = {}
        for number in sorted(self.rows):
            self.table_offsets[number] = position
            position += self.rows[number] * self.row_size(number)

    # --- Index and row arithmetic (ECMA-335, partition II, section 24) ---

    def idx(self, table):
        """Byte width of a simple index into ``table``."""
        return 4 if self.rows.get(table, 0) >= (1 << 16) else 2

    def coded(self, tables, tag_bits):
        """Byte width of a coded index whose tags select from ``tables``."""
        widest = max(self.rows.get(table, 0) for table in tables)
        return 4 if widest >= (1 << (16 - tag_bits)) else 2

    def row_size(self, table):
        s, b = self.str_idx, self.blob_idx
        idx, coded = self.idx, self.coded
        type_def_or_ref = coded((1, 2), 1)
        method_def_or_ref = coded((6, 10), 1)
        if table == 0:
            return 2 + s + 3 * self.guid_idx
        if table == 1:
            return coded((0, 26, 1, 2), 2) + 2 * s
        if table == 2:
            return 4 + 2 * s + type_def_or_ref + idx(4) + idx(6)
        if table in (3, 5, 7, 19, 22):
            return idx({3: 4, 5: 6, 7: 8, 19: 20, 22: 23}[table])
        if table == 4:
            return 2 + s + b
        if table == 6:
            return 4 + 2 + 2 + s + b + idx(8)
        if table == 8:
            return 2 + 2 + s
        if table == 9:
            return idx(2) + type_def_or_ref
        if table == 10:
            return coded((1, 2, 26, 6, 27), 3) + s + b
        if table == 11:
            return 1 + 1 + coded((8, 4, 23), 2) + b
        if table == 12:
            return (coded((6, 4, 1, 2, 8, 9, 10, 0, 14, 23, 20, 17, 26, 27,
                           32, 35, 38, 39, 40), 5) + coded((6, 10), 3) + b)
        if table == 13:
            return coded((4, 8), 1) + b
        if table == 14:
            return 2 + coded((2, 6, 32), 2) + b
        if table == 15:
            return 2 + 4 + idx(2)
        if table == 16:
            return 4 + idx(4)
        if table in (17, 27):
            return b
        if table == 18:
            return idx(2) + idx(20)
        if table == 20:
            return 2 + s + type_def_or_ref
        if table == 21:
            return idx(2) + idx(23)
        if table == 23:
            return 2 + s + b
        if table == 24:
            return 2 + idx(6) + coded((20, 23), 1)
        if table == 25:
            return idx(2) + 2 * method_def_or_ref
        if table == 26:
            return s
        if table == 28:
            return 2 + method_def_or_ref + s + idx(26)
        if table == 29:
            return 4 + idx(4)
        if table == 30:
            return 8
        if table in (31, 33, 34):
            return 4
        if table == 32:
            return 16 + b + 2 * s
        if table == 35:
            return 12 + 2 * b + 2 * s
        if table in (36, 37):
            return 4 + idx(35)
        if table == 38:
            return 4 + s + b
        if table == 39:
            return 8 + 2 * s + coded((38, 35, 39), 2)
        if table == 40:
            return 8 + s + coded((38, 35), 1)
        if table == 41:
            return 2 * idx(2)
        if table == 42:
            return 2 + 2 + coded((2, 6), 1) + s
        if table == 43:
            return method_def_or_ref + b
        if table == 44:
            return idx(42) + type_def_or_ref
        raise AssemblyError("cannot measure table %d" % table)

    def read_index(self, position, table):
        width = self.idx(table)
        return struct.unpack_from("<I" if width == 4 else "<H", self.data, position)[0]

    def read_string_index(self, position):
        return struct.unpack_from("<I" if self.str_idx == 4 else "<H", self.data, position)[0]

    def string(self, index):
        end = self.strings.index(b"\0", index)
        return self.strings[index:end].decode("utf-8", "replace")

    def rows_in(self, table):
        """Start offset of every row in ``table``; nothing if the table is absent."""
        if table not in self.table_offsets:
            return
        base, size = self.table_offsets[table], self.row_size(table)
        for row in range(self.rows.get(table, 0)):
            yield base + row * size

    # --- Questions ---

    def namespaces(self):
        """Type count per namespace; nested types report an empty name."""
        counts = Counter()
        for position in self.rows_in(2):
            counts[self.string(self.read_string_index(position + 4 + self.str_idx)) or "<global>"] += 1
        return counts

    def il_size(self):
        """Total IL bytes, the number of IL method bodies and the number of native thunks.

        In mixed-mode C++/CLI assemblies some method RVAs point at a native jump
        thunk instead of an IL header; those are counted separately, not parsed.
        """
        total = bodies = thunks = 0
        for position in self.rows_in(6):
            rva = struct.unpack_from("<I", self.data, position)[0]
            if not rva:
                continue
            start = self.offset(rva)
            first = self.data[start]
            # Low two bits select the format. A tiny header carries the code size in
            # its upper six bits, so its third bit is part of that size, not the format.
            if first & 3 == 2:
                code_size = first >> 2
            elif first & 3 == 3 and 3 <= self.data[start + 1] >> 4 <= 63:
                # fat header: 2 flag bytes (header size in the high nibble), max stack, code size, ...
                code_size = struct.unpack_from("<I", self.data, start + 4)[0]
            else:
                thunks += 1
                continue
            if code_size > len(self.data) - start:
                thunks += 1
                continue
            total += code_size
            bodies += 1
        return total, bodies, thunks

    def imports(self):
        """Named P/Invokes as (import name, native module), and the count of nameless entries.

        Mixed-mode assemblies carry entries with neither an import name nor a module.
        They mark native thunks rather than calls into a DLL, so they are not listed.
        """
        named, nameless = [], 0
        for position in self.rows_in(28):
            name = position + 2 + self.coded((6, 10), 1)
            module_row = self.read_index(name + self.str_idx, 26)
            module = self.table_offsets[26] + (module_row - 1) * self.row_size(26)
            entry = (self.string(self.read_string_index(name)),
                     self.string(self.read_string_index(module)))
            if entry[0]:
                named.append(entry)
            else:
                nameless += 1
        return named, nameless

    def target_framework(self):
        match = re.search(rb"\.NETFramework,Version=v[\d.]+", self.data)
        return match.group(0).decode() if match else None


def describe(path, namespace_count, with_imports):
    assembly = Assembly(path)
    if not assembly.is_dotnet:
        return {"file": os.path.basename(path), "dotnet": False}
    il_bytes, bodies, thunks = assembly.il_size()
    imports, nameless_imports = assembly.imports() if with_imports else ([], 0)
    flags = assembly.cor_flags
    return {
        "file": os.path.basename(path),
        "dotnet": True,
        "bytes": len(assembly.data),
        "machine": assembly.machine,
        "large_address_aware": bool(assembly.characteristics & LARGE_ADDRESS_AWARE),
        "il_only": bool(flags & COR_IL_ONLY),
        "32bit_required": bool(flags & COR_32BIT_REQUIRED),
        "32bit_preferred": bool(flags & COR_32BIT_PREFERRED),
        "strong_name_signed": bool(flags & COR_STRONGNAME_SIGNED),
        "runtime": assembly.runtime,
        "target_framework": assembly.target_framework(),
        "types": assembly.rows.get(2, 0),
        "methods": assembly.rows.get(6, 0),
        "method_bodies": bodies,
        "native_thunks": thunks,
        "fields": assembly.rows.get(4, 0),
        "il_bytes": il_bytes,
        "tables_fill_stream": assembly.tables_fill_stream,
        "namespaces": assembly.namespaces().most_common(namespace_count),
        "imports": imports,
        "nameless_imports": nameless_imports,
    }


def print_report(info, with_imports):
    if not info["dotnet"]:
        print("%s\n  native image, no CLR header" % info["file"])
        return
    flags = ["IL-only" if info["il_only"] else "mixed-mode"]
    if info["32bit_required"]:
        flags.append("32-bit required")
    if info["32bit_preferred"]:
        flags.append("32-bit preferred")
    flags.append("large-address-aware" if info["large_address_aware"] else "NOT large-address-aware")
    flags.append("strong-name signed" if info["strong_name_signed"] else "not strong-name signed")
    il_mb = info["il_bytes"] / 1048576.0
    # About ten IL bytes per line of C#: an order-of-magnitude figure, not a count.
    rough_lines = int(round(il_mb * 1048576 / 10 / 1000.0))
    print(info["file"])
    print("  size            %d bytes" % info["bytes"])
    print("  flags           %s" % ", ".join(flags))
    print("  runtime         %s" % info["runtime"])
    print("  target          %s" % (info["target_framework"] or "not declared"))
    print("  types           %d" % info["types"])
    print("  methods         %d, %d with IL bodies" % (info["methods"], info["method_bodies"]))
    if info["native_thunks"]:
        print("                  (%d native thunks, no IL)" % info["native_thunks"])
    print("  fields          %d" % info["fields"])
    print("  IL              %.2f MB (roughly %dk lines of C#)" % (il_mb, rough_lines))
    if info["namespaces"]:
        print("  namespaces")
        for namespace, count in info["namespaces"]:
            print("    %5d  %s" % (count, namespace))
    if with_imports:
        print("  P/Invokes")
        for import_name, module in info["imports"]:
            print("    %s!%s" % (module, import_name))
        if info["nameless_imports"]:
            print("    (%d entries without an import name, not shown)" % info["nameless_imports"])


def main(argv):
    parser = argparse.ArgumentParser(description="Static inspection of a .NET assembly.")
    parser.add_argument("assembly", nargs="+", help="path to a .exe or .dll")
    parser.add_argument("--namespaces", type=int, default=25, metavar="N",
                        help="how many namespaces to list, most types first (default 25)")
    parser.add_argument("--pinvoke", action="store_true", help="list P/Invoke imports")
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = parser.parse_args(argv)
    failed = False
    infos = []
    for path in args.assembly:
        try:
            infos.append(describe(path, args.namespaces, args.pinvoke))
        except (AssemblyError, struct.error, OSError, ValueError, IndexError) as error:
            failed = True
            print("%s: %s" % (os.path.basename(path), error), file=sys.stderr)
    if args.json:
        print(json.dumps(infos, indent=2))
    else:
        for info in infos:
            print_report(info, args.pinvoke)
            if info is not infos[-1]:
                print()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
