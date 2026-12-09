#!/usr/bin/env python3
"""Group Magicka's crash reports into crash classes and print a summary.

Whenever an unhandled .NET exception kills the game, it writes a file named
``errorReport_<date>_<time>_(<n>).txt`` into its own directory. The file starts
with a header line::

    Version: 1.10.4.2	Thread: LoaderThread

followed by the exception, its managed stack trace and per-thread stack
snapshots. This tool reads those files and nothing else. It clusters them by
exception type and message, so the result does not depend on file names, local
paths or the game's UI language (localised frame prefixes such as "at" or "в"
are stripped).

Usage:
    python -I crash_triage.py [--stack N] GAME_DIRECTORY

Output is Markdown. The directory path itself is never printed.
"""

import argparse
import os
import re
import sys
from collections import Counter

REPORT_NAME = re.compile(
    r"^errorReport_(\d{4}\.\d{2}\.\d{2})-[\d.]+_\(\d+\)\.txt$", re.IGNORECASE)
HEADER = re.compile(r"Version:\s*(\S+)\s+Thread:\s*(\S+)")
EXCEPTION = re.compile(
    r"^(?P<type>[A-Za-z][\w.]*(?:Exception|Error))\s*:?\s*(?P<message>.*)$")
FRAMEWORK_PREFIXES = ("System.", "Microsoft.", "mscorlib")


def clean_frame(frame):
    """Drop the localised keyword ("at", "в", ...) that precedes the method name."""
    head, _, tail = frame.partition(" ")
    return tail if tail and "(" not in head and "." not in head else frame


def read_report(path):
    """Return the parsed report, or None if the file holds no exception."""
    with open(path, "rb") as handle:
        raw = handle.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1251", "replace")
    lines = text.splitlines()
    if not lines:
        return None
    header = HEADER.search(lines[0])
    index = 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    if index == len(lines):
        return None
    match = EXCEPTION.match(lines[index].strip())
    if not match:
        return None
    frames = []
    # The managed stack is the indented block that follows the exception line.
    for line in lines[index + 1:]:
        if not line.strip():
            break
        if line[:1].isspace():
            frames.append(clean_frame(line.strip()))
    return {
        "version": header.group(1) if header else "?",
        "thread": header.group(2) if header else "?",
        "type": match.group("type"),
        "message": match.group("message").strip(),
        "frames": frames,
    }


def class_key(report):
    """Reports with the same exception type and message are one crash class."""
    return report["type"], re.sub(r"\d+", "#", report["message"])


def first_game_frame(report):
    """The first frame outside the base class library and XNA, without parameters."""
    for frame in report["frames"]:
        if not frame.startswith(FRAMEWORK_PREFIXES):
            return frame.split("(")[0]
    return None


def truncate(text, width):
    return text if len(text) <= width else text[:width - 1] + "…"


def print_summary(found, parsed, stack_depth):
    versions = Counter(report["version"] for _, report in parsed)
    dates = sorted({date for date, _ in found})
    empty = len(found) - len(parsed)
    print("# Crash report summary")
    print()
    print("- Reports: %d files, %d with an exception, %d without" % (len(found), len(parsed), empty))
    print("- Game version: %s" % ", ".join(sorted(versions)))
    print("- Dates: %s to %s" % (dates[0], dates[-1]))
    print()
    classes = {}
    for date, report in parsed:
        classes.setdefault(class_key(report), []).append((date, report))
    ordered = sorted(classes.items(), key=lambda item: -len(item[1]))
    print("| # | Reports | Exception | Message | Crashing thread | First non-framework frame |")
    print("|---|---|---|---|---|---|")
    for number, (_, members) in enumerate(ordered, 1):
        reports = [report for _, report in members]
        threads = ", ".join(sorted({report["thread"] for report in reports}))
        frames = Counter(first_game_frame(report) for report in reports)
        frame, count = frames.most_common(1)[0]
        # A generic type name contains a backtick, which ends a one-backtick code span.
        shown = "``%s``" % truncate(frame, 56) if frame else "none: framework code only"
        if len(frames) > 1:
            shown += " (+%d other)" % (len(frames) - 1)
        print("| %d | %d | %s | %s | %s | %s |" % (
            number, len(reports), reports[0]["type"], truncate(reports[0]["message"], 70), threads, shown))
    print()
    print("## Classes")
    for number, (_, members) in enumerate(ordered, 1):
        reports = [report for _, report in members]
        class_dates = sorted({date for date, _ in members})
        print()
        print("### %d. %s × %d" % (number, reports[0]["type"], len(reports)))
        print()
        print("- Message: %s" % reports[0]["message"])
        print("- Threads: %s" % ", ".join("%s (%d)" % kv for kv in Counter(r["thread"] for r in reports).most_common()))
        print("- Dates: %s" % ", ".join(class_dates))
        for frame, count in Counter(first_game_frame(report) for report in reports).most_common():
            print("- First non-framework frame (%d): ``%s``" % (count, frame))
        print()
        print("Example stack, outermost call last:")
        print()
        print("```")
        for frame in reports[0]["frames"][:stack_depth]:
            print(frame)
        print("```")


def main(argv):
    parser = argparse.ArgumentParser(description="Summarise Magicka errorReport_*.txt files.")
    parser.add_argument("game_dir", help="the game's installation directory")
    parser.add_argument("--stack", type=int, default=12, metavar="N",
                        help="frames to print per class (default 12)")
    args = parser.parse_args(argv)
    # Reports are UTF-8 and the output mixes languages: never depend on the console code page.
    sys.stdout.reconfigure(encoding="utf-8")
    found = []
    for name in sorted(os.listdir(args.game_dir)):
        match = REPORT_NAME.match(name)
        if match:
            found.append((match.group(1), read_report(os.path.join(args.game_dir, name))))
    if not found:
        print("No errorReport_*.txt files found.", file=sys.stderr)
        return 1
    print_summary(found, [(date, report) for date, report in found if report], args.stack)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
