#!/usr/bin/env python3
"""Export Space Engineers block IDs and localized names as a MediaWiki table."""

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
            type_id = child_text(id_element, "TypeId").removeprefix("MyObjectBuilder_")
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
            combined.append({
                **block,
                "NameLarge": "",
                "TypeLarge": "",
                "SubtypeId Small": block["SubtypeID"] if block["_CubeSize"] == "Small" else "",
                "SubtypeId Large": block["SubtypeID"] if block["_CubeSize"] == "Large" else "",
            })
            continue
        if key in emitted:
            continue
        emitted.add(key)
        members = paired[key]
        subtype_ids_by_size: dict[str, str] = {}
        for size in ("Small", "Large"):
            ids = sorted(
                {member["SubtypeID"] for member in members if member["_CubeSize"] == size},
                key=str.casefold,
            )
            subtype_ids_by_size[size] = ", ".join(ids)
        type_ids_by_size = {
            size: ", ".join(sorted(
                {member["TypeID"] for member in members if member["_CubeSize"] == size},
                key=str.casefold,
            ))
            for size in ("Small", "Large")
        }
        names_by_size = {
            size: " / ".join(dict.fromkeys(
                member["In-game Name"]
                for member in members
                if member["_CubeSize"] == size and member["In-game Name"]
            ))
            for size in ("Small", "Large")
        }
        files = list(dict.fromkeys(member["SBC File"] for member in members))
        primary_type = type_ids_by_size["Small"] or type_ids_by_size["Large"]
        large_type = type_ids_by_size["Large"]
        primary_name = names_by_size["Small"] or names_by_size["Large"]
        large_name = names_by_size["Large"]
        combined.append({
            "In-game Name": primary_name,
            "NameLarge": large_name if large_name != primary_name else "",
            "BlockPairName": block["BlockPairName"],
            "TypeID": primary_type,
            "TypeLarge": large_type if large_type != primary_type else "",
            "SubtypeId Small": subtype_ids_by_size["Small"],
            "SubtypeId Large": subtype_ids_by_size["Large"],
            "SBC File": ", ".join(files),
            "_CubeSize": "Paired",
        })

    return sorted(
        combined,
        key=lambda row: (
            row["In-game Name"].casefold(),
            row["BlockPairName"].casefold(),
            row.get("SubtypeId Small", "").casefold(),
            row.get("SubtypeId Large", "").casefold(),
        ),
    )


def render_wikitable(rows: list[dict[str, str]], template_path: Path) -> str:
    """Fill the wiki table and row layout from one editable template file."""
    table_template = template_path.read_text(encoding="utf-8")
    row_start = "<!-- ROW_TEMPLATE_START -->"
    row_end = "<!-- ROW_TEMPLATE_END -->"
    if row_start not in table_template or row_end not in table_template:
        raise ValueError("Template must include ROW_TEMPLATE_START and ROW_TEMPLATE_END markers")
    before_row, template_and_after = table_template.split(row_start, 1)
    row_template, after_row = template_and_after.split(row_end, 1)
    row_template = row_template.strip("\r\n")
    table_template = before_row.rstrip("\r\n") + "\n" + after_row.lstrip("\r\n")

    def cell(value: str) -> str:
        # Pipes delimit MediaWiki table cells, so encode data pipes explicitly.
        return value.replace("|", "&#124;").replace("\n", "<br>").strip()

    rendered_rows = []
    fields = {
        "INGAME_NAME": "In-game Name",
        "NAME_LARGE": "NameLarge",
        "BLOCK_PAIR_NAME": "BlockPairName",
        "TYPE_ID": "TypeID",
        "TYPE_LARGE": "TypeLarge",
        "SUBTYPE_SMALL": "SubtypeId Small",
        "SUBTYPE_LARGE": "SubtypeId Large",
        "SBC_FILE": "SBC File",
    }
    for row in rows:
        rendered_row = row_template
        for token, field in fields.items():
            rendered_row = rendered_row.replace(f"__{token}__", cell(row.get(field, "")))
        optional_fields = {
            "NAME": "In-game Name",
            "NAME_LARGE": "NameLarge",
            "TYPE_LARGE": "TypeLarge",
        }
        for optional_token, field in optional_fields.items():
            optional_start = f"<!-- IF_{optional_token} -->"
            optional_end = f"<!-- END_IF_{optional_token} -->"
            if optional_start in rendered_row and optional_end in rendered_row:
                before, optional_and_after = rendered_row.split(optional_start, 1)
                optional_content, after = optional_and_after.split(optional_end, 1)
                rendered_row = before + (optional_content if row.get(field) else "") + after
        rendered_rows.append(rendered_row.rstrip("\r\n"))

    return (
        table_template
        .replace("__GENERATED_DATE__", date.today().isoformat())
        .replace("__TABLE_ROWS__", "\n".join(rendered_rows))
    )


def write_wikitable(
    path: Path,
    rows: list[dict[str, str]],
    template_path: Path,
) -> None:
    path.write_text(
        render_wikitable(rows, template_path), encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game-root", type=Path, default=DEFAULT_GAME_ROOT,
        help="SpaceEngineers install directory (default: standard Steam location)",
    )
    parser.add_argument(
        "--output", "-o", type=Path, default=Path("BlockList.wiki"),
        help="MediaWiki output path (default: ./BlockList.wiki)",
    )
    template_dir = Path(__file__).resolve().parent
    parser.add_argument(
        "--template", type=Path, default=template_dir / "BlockList.template.wiki",
        help="MediaWiki table template file",
    )
    args = parser.parse_args()

    cube_blocks = args.game_root / "Content" / "Data" / "CubeBlocks"
    localization_file = args.game_root / "Content" / "Data" / "Localization" / "MyTexts.resx"
    for path in (cube_blocks, localization_file):
        if not path.exists():
            parser.error(f"Could not find game data at {path}")

    localization = load_localization(localization_file)
    blocks = combine_block_sizes(extract_blocks(cube_blocks, localization))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.template.is_file():
        parser.error(f"Could not find template file: {args.template}")
    write_wikitable(args.output, blocks, args.template)

    print(f"Wrote {len(blocks)} block rows to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
