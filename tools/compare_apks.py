"""Compare APK contents and optional JADX exports without executing either app.

DEX class inventories and archive member digests are exact. Normalized Java
comparisons remove only JADX's DEX-location comments and newline differences;
they do not prove source equivalence or recover failed decompilations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import zipfile


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def uleb128(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    for shift in range(0, 35, 7):
        value = data[offset]
        offset += 1
        result |= (value & 127) << shift
        if not value & 128:
            return result, offset
    raise ValueError("Invalid DEX ULEB128")


def app_classes(data: bytes) -> list[str]:
    if not re.match(rb"dex\n0[0-9]{2}\x00", data[:8]):
        raise ValueError("Unsupported DEX header")
    string_count, string_offset = struct.unpack_from("<II", data, 56)
    type_count, type_offset = struct.unpack_from("<II", data, 64)
    class_count, class_offset = struct.unpack_from("<II", data, 96)
    strings: list[str] = []
    for index in range(string_count):
        start = struct.unpack_from("<I", data, string_offset + index * 4)[0]
        _, start = uleb128(data, start)
        end = data.index(b"\x00", start)
        # Class descriptors are ASCII; unrelated MUTF-8 strings are unused here.
        strings.append(data[start:end].decode("utf-8", errors="replace"))
    types = [strings[struct.unpack_from("<I", data, type_offset + i * 4)[0]] for i in range(type_count)]
    result = []
    for index in range(class_count):
        type_id = struct.unpack_from("<I", data, class_offset + index * 32)[0]
        descriptor = types[type_id]
        if descriptor.startswith("Lcn/taprunner/"):
            result.append(descriptor)
    return sorted(result)


def inventory(path: Path) -> dict:
    members = {}
    classes = []
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            if member.filename in members:
                raise ValueError(f"Duplicate ZIP entry: {member.filename}")
            content = archive.read(member)
            members[member.filename] = {"size": len(content), "sha256": sha256(content)}
            if re.fullmatch(r"classes(?:[0-9]+)?\.dex", member.filename):
                classes.extend(app_classes(content))
    return {
        "name": path.name,
        "size": path.stat().st_size,
        "sha256": sha256(path.read_bytes()),
        "members": members,
        "app_classes": sorted(classes),
    }


def compare_maps(left: dict, right: dict) -> dict:
    return {
        "equal": sorted(k for k in left.keys() & right.keys() if left[k] == right[k]),
        "different": sorted(k for k in left.keys() & right.keys() if left[k] != right[k]),
        "left_only": sorted(left.keys() - right.keys()),
        "right_only": sorted(right.keys() - left.keys()),
    }


def source_inventory(directory: Path) -> dict[str, str]:
    if not directory.is_dir():
        raise ValueError(f"Source directory does not exist: {directory}")
    result = {}
    for path in directory.rglob("*.java"):
        text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
        text = re.sub(r"/\* JADX INFO: loaded from: [^*]*\*/\n?", "", text)
        result[path.relative_to(directory).as_posix()] = sha256(text.encode("utf-8"))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--source-left", type=Path)
    parser.add_argument("--source-right", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if bool(args.source_left) != bool(args.source_right):
        parser.error("Specify both source directories or neither")
    left, right = inventory(args.left), inventory(args.right)
    left_classes, right_classes = set(left["app_classes"]), set(right["app_classes"])
    report = {
        "left": left,
        "right": right,
        "archive_diff": compare_maps(left["members"], right["members"]),
        "class_diff": {
            "equal": sorted(left_classes & right_classes),
            "left_only": sorted(left_classes - right_classes),
            "right_only": sorted(right_classes - left_classes),
        },
        "limitations": [
            "Class names and member digests do not by themselves prove behavioral equivalence.",
            "Compiler-generated and debug/release differences require separate review.",
            "JADX source comparisons retain decompiler failures and are not original source recovery.",
        ],
    }
    if args.source_left:
        report["source_diff"] = compare_maps(source_inventory(args.source_left), source_inventory(args.source_right))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "left_sha256": left["sha256"], "right_sha256": right["sha256"],
        "class_counts": [len(left_classes), len(right_classes)],
        "diff_counts": {section: {kind: len(values) for kind, values in report[section].items()}
                        for section in ("archive_diff", "class_diff", "source_diff") if section in report},
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

