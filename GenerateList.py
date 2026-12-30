#!/usr/bin/env python3
"""Export Space Engineers block IDs and localized names to txt."""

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
            block_pair_name = child_text(definition, "BlockPairName")
            blocks.append(
                {
                    "TypeID": type_id,
                    "SubtypeID": subtype_id,
                    "SBC File": sbc_path.name,
                    "In-game Name": localization.get(display_key, display_key),
                    "BlockPairName": block_pair_name,
                    "_CubeSize": child_text(definition, "CubeSize"),
                }
            )

    # A definition should only occur once, but avoid duplicate rows if a
    # wrapper element happens to expose the same IDs while walking the tree.
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for block in blocks:
        key = (block["TypeID"], block["SubtypeID"], block["SBC File"])
        unique[key] = block
    return sorted(
        unique.values(),
        key=lambda row: (
            (row["BlockPairName"] or row["In-game Name"]).casefold(),
            {"Small": 0, "Large": 1}.get(row["_CubeSize"], 2),
            row["In-game Name"].casefold(),
            row["SubtypeID"].casefold(),
        ),
    )


def combine_block_sizes(blocks: list[dict[str, str]]) -> list[dict[str, str]]:
    """Merge paired Small/Large definitions into one readable row."""
    paired: dict[str, list[dict[str, str]]] = {}
    for block in blocks:
        if block["BlockPairName"]:
            paired.setdefault(block["BlockPairName"], []).append(block)

    merge_keys = {
        key
        for key, members in paired.items()
        if any(member["_CubeSize"] == "Small" for member in members)
        and any(member["_CubeSize"] == "Large" for member in members)
    }

    combined: list[dict[str, str]] = []
    emitted: set[str] = set()
    for block in blocks:
        key = block["BlockPairName"]
        if key not in merge_keys:
            small = block["_CubeSize"] == "Small"
            combined.append({
                **block,
                "Small TypeID": block["TypeID"] if small else "",
                "Small SubtypeID": block["SubtypeID"] if small else "",
                "Large TypeID": block["TypeID"] if block["_CubeSize"] == "Large" else "",
                "Large SubtypeID": block["SubtypeID"] if block["_CubeSize"] == "Large" else "",
            })
            continue
        if key in emitted:
            continue
        emitted.add(key)
        members = paired[key]
        size_values: dict[str, tuple[str, str]] = {}
        for size in ("Small", "Large"):
            size_members = [member for member in members if member["_CubeSize"] == size]
            type_ids_for_size = sorted({member["TypeID"] for member in size_members}, key=str.casefold)
            subtype_ids = sorted({member["SubtypeID"] for member in size_members}, key=str.casefold)
            size_values[size] = (", ".join(type_ids_for_size), ", ".join(subtype_ids))
        names = list(dict.fromkeys(member["In-game Name"] for member in members))
        files = list(dict.fromkeys(member["SBC File"] for member in members))
        type_ids = list(dict.fromkeys(member["TypeID"] for member in members))
        combined.append({
            "In-game Name": " / ".join(names),
            "BlockPairName": block["BlockPairName"],
            "TypeID": " / ".join(type_ids),
            "SubtypeID": "",
            "Small TypeID": size_values["Small"][0],
            "Small SubtypeID": size_values["Small"][1],
            "Large TypeID": size_values["Large"][0],
            "Large SubtypeID": size_values["Large"][1],
            "SBC File": ", ".join(files),
            "_CubeSize": "Paired",
        })

    return sorted(
        combined,
        key=lambda row: (
            row["In-game Name"].casefold(),
            row["BlockPairName"].casefold(),
            row["SubtypeID"].casefold(),
        ),
    )


def extract_hand_tools(physical_items: Path, localization: dict[str, str]) -> list[dict[str, str]]:
    """Read the player welder, grinder, and hand drill definitions."""
    root = ET.parse(physical_items).getroot()
    prefixes = (
        "DisplayName_Item_Welder",
        "DisplayName_Item_AngleGrinder",
        "DisplayName_Item_HandDrill",
    )
    tools: list[dict[str, str]] = []
    for item in root.iter():
        if tag_name(item) != "PhysicalItem":
            continue
        item_id = next((child for child in item if tag_name(child) == "Id"), None)
        if item_id is None:
            continue
        type_id = child_text(item_id, "TypeId")
        subtype_id = child_text(item_id, "SubtypeId")
        display_key = child_text(item, "DisplayName")
        if type_id != "PhysicalGunObject" or not display_key.startswith(prefixes):
            continue
        tools.append({
            "TypeID": type_id,
            "SubtypeID": subtype_id,
            "SBC File": physical_items.name,
            "In-game Name": localization.get(display_key, display_key),
        })
    return sorted(tools, key=lambda row: (row["In-game Name"].casefold(), row["SubtypeID"].casefold()))


def write_report(
    path: Path,
    title: str,
    rows: list[dict[str, str]],
    include_block_pair: bool = False,
) -> None:
    if include_block_pair:
        columns = ["In-game Name", "BlockPairName", "Small TypeID", "Small SubtypeID", "Large TypeID", "Large SubtypeID", "SBC File"]
    else:
        columns = ["In-game Name", "TypeID", "SubtypeID", "SBC File"]

    def markdown_cell(value: str) -> str:
        return value.replace("|", "\\|").replace("\n", " ").strip()

    with path.open("w", encoding="utf-8") as output_file:
        output_file.write(f"# {title}\n\nGenerated {date.today().isoformat()}\n\n")
        output_file.write("| " + " | ".join(columns) + " |\n")
        output_file.write("| " + " | ".join("---" for _ in columns) + " |\n")
        for row in rows:
            values = [markdown_cell(row.get(column, "")) for column in columns]
            output_file.write("| " + " | ".join(values) + " |\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game-root", type=Path, default=DEFAULT_GAME_ROOT,
        help="SpaceEngineers install directory (default: standard Steam location)",
    )
    parser.add_argument(
        "--output", "-o", type=Path, default=Path("BlockList.md"),
        help="Markdown output path (default: ./BlockList.md)",
    )
    args = parser.parse_args()

    cube_blocks = args.game_root / "Content" / "Data" / "CubeBlocks"
    physical_items = args.game_root / "Content" / "Data" / "PhysicalItems.sbc"
    localization_file = args.game_root / "Content" / "Data" / "Localization" / "MyTexts.resx"
    for path in (cube_blocks, physical_items, localization_file):
        if not path.exists():
            parser.error(f"Could not find game data at {path}")

    localization = load_localization(localization_file)
    blocks = combine_block_sizes(extract_blocks(cube_blocks, localization))
    hand_tools = extract_hand_tools(physical_items, localization)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    hand_tools_output = args.output.with_name("HandTools.md")
    write_report(args.output, "Space Engineers Block List", blocks, include_block_pair=True)
    write_report(hand_tools_output, "Space Engineers Hand Tools", hand_tools)

    print(f"Wrote {len(blocks)} block definitions to {args.output.resolve()}")
    print(f"Wrote {len(hand_tools)} hand tools to {hand_tools_output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
