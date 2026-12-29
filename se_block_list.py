#!/usr/bin/env python3
"""Export Space Engineers block IDs and localized names to CSV."""

from __future__ import annotations

import argparse
from datetime import date
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


DEFAULT_GAME_ROOT = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers"
)


def tag_name(element: ET.Element) -> str:
    """Return an XML tag without an optional namespace prefix."""
    return element.tag.rsplit("}", 1)[-1]


def child_text(element: ET.Element, wanted: str) -> str:
    for child in element:
        if tag_name(child) == wanted:
            return (child.text or "").strip()
    return ""


def load_localization(path: Path) -> dict[str, str]:
    root = ET.parse(path).getroot()
    result: dict[str, str] = {}
    for item in root:
        if tag_name(item) != "data":
            continue
        key = item.get("name", "")
        value = next(
            ((node.text or "").strip() for node in item if tag_name(node) == "value"),
            "",
        )
        if key:
            result[key] = value
    return result


def extract_blocks(cube_blocks: Path, localization: dict[str, str]) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    for sbc_path in sorted(cube_blocks.rglob("*.sbc")):
        try:
            root = ET.parse(sbc_path).getroot()
        except ET.ParseError as error:
            print(f"Skipping invalid XML {sbc_path}: {error}", file=sys.stderr)
            continue

        # Space Engineers nests both IDs inside <Id> in a <Definition>.
        # Ignore other records in CubeBlocks (such as BlockPositions).
        for definition in root.iter():
            if tag_name(definition) != "Definition":
                continue
            id_element = next(
                (child for child in definition if tag_name(child) == "Id"), None
            )
            if id_element is None:
                continue
            type_id = child_text(id_element, "TypeId")
            subtype_id = child_text(id_element, "SubtypeId")
            if not type_id or not subtype_id:
                continue
            display_key = child_text(definition, "DisplayName")
            blocks.append(
                {
                    "TypeID": type_id,
                    "SubtypeID": subtype_id,
                    "SBC File": sbc_path.name,
                    "In-game Name": localization.get(display_key, display_key),
                }
            )

    # A definition should only occur once, but avoid duplicate rows if a
    # wrapper element happens to expose the same IDs while walking the tree.
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for block in blocks:
        key = (block["TypeID"], block["SubtypeID"], block["SBC File"])
        unique[key] = block
    return sorted(unique.values(), key=lambda row: (row["TypeID"].casefold(), row["SubtypeID"].casefold()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game-root", type=Path, default=DEFAULT_GAME_ROOT,
        help="SpaceEngineers install directory (default: standard Steam location)",
    )
    parser.add_argument(
        "--output", "-o", type=Path, default=Path("SE_Block_List.txt"),
        help="Text output path (default: ./SE_Block_List.txt)",
    )
    args = parser.parse_args()

    cube_blocks = args.game_root / "Content" / "Data" / "CubeBlocks"
    localization_file = args.game_root / "Content" / "Data" / "Localization" / "MyTexts.resx"
    for path in (cube_blocks, localization_file):
        if not path.exists():
            parser.error(f"Could not find game data at {path}")

    blocks = extract_blocks(cube_blocks, load_localization(localization_file))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    columns = ["TypeID", "SubtypeID", "SBC File", "In-game Name"]
    widths = {
        column: max(len(column), *(len(block[column]) for block in blocks))
        for column in columns
    }
    with args.output.open("w", encoding="utf-8") as output_file:
        output_file.write(f"Space Engineers Block List — Generated {date.today().isoformat()}\n\n")
        output_file.write("    ".join(column.ljust(widths[column]) for column in columns) + "\n")
        output_file.write("    ".join("-" * widths[column] for column in columns) + "\n")
        for block in blocks:
            output_file.write(
                "    ".join(block[column].ljust(widths[column]) for column in columns) + "\n"
            )

    print(f"Wrote {len(blocks)} block definitions to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
