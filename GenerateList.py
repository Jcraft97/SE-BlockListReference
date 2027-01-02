#!/usr/bin/env python3
"""Export Space Engineers block IDs and localized names as a MediaWiki table."""

from __future__ import annotations

import argparse
from datetime import date
import re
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


def add_block_references(
    index: dict[tuple[str, str], list[str]],
    block_element: ET.Element,
    reference_name: str,
    source_path: Path,
    owner_name: str,
) -> None:
    type_id = block_element.get("Type", "").removeprefix("MyObjectBuilder_")
    subtype_id = block_element.get("Subtype", "")
    if not type_id or "Subtype" not in block_element.attrib:
        raise ValueError(
            f"{source_path}: {owner_name} has a <Block> missing Type or Subtype"
        )
    values = index.setdefault((type_id, subtype_id), [])
    if reference_name not in values:
        values.append(reference_name)


def load_block_metadata(
    variant_groups_path: Path, tags_path: Path
) -> tuple[dict[tuple[str, str], list[str]], dict[tuple[str, str], list[str]]]:
    """Map block TypeID/SubtypeID pairs to their variant groups and tags."""
    variant_groups: dict[tuple[str, str], list[str]] = {}
    tags: dict[tuple[str, str], list[str]] = {}

    try:
        variants_root = ET.parse(variant_groups_path).getroot()
    except ET.ParseError as error:
        raise ValueError(f"Invalid XML in {variant_groups_path}: {error}") from error
    for group in variants_root.iter():
        if tag_name(group) != "BlockVariantGroup":
            continue
        group_id = next((child for child in group if tag_name(child) == "Id"), None)
        group_name = group_id.get("Subtype", "") if group_id is not None else ""
        if not group_name:
            raise ValueError(f"{variant_groups_path}: BlockVariantGroup has no Id Subtype")
        block_list = next((child for child in group if tag_name(child) == "Blocks"), None)
        if block_list is None:
            raise ValueError(f"{variant_groups_path}: variant group {group_name!r} has no Blocks")
        for block_element in block_list:
            if tag_name(block_element) == "Block":
                add_block_references(
                    variant_groups, block_element, group_name, variant_groups_path, group_name
                )

    try:
        tags_root = ET.parse(tags_path).getroot()
    except ET.ParseError as error:
        raise ValueError(f"Invalid XML in {tags_path}: {error}") from error
    for block_tag in tags_root.iter():
        if tag_name(block_tag) != "BlockTag":
            continue
        tag_id = next((child for child in block_tag if tag_name(child) == "Id"), None)
        tag_name_value = child_text(tag_id, "SubtypeId") if tag_id is not None else ""
        if not tag_name_value:
            raise ValueError(f"{tags_path}: BlockTag has no Id/SubtypeId")
        block_list = next((child for child in block_tag if tag_name(child) == "Blocks"), None)
        if block_list is None:
            raise ValueError(f"{tags_path}: block tag {tag_name_value!r} has no Blocks")
        for block_element in block_list:
            if tag_name(block_element) == "Block":
                add_block_references(tags, block_element, tag_name_value, tags_path, tag_name_value)

    if not variant_groups:
        raise ValueError(f"No block references found in {variant_groups_path}")
    if not tags:
        raise ValueError(f"No block references found in {tags_path}")
    return variant_groups, tags


def extract_blocks(
    cube_blocks: Path,
    localization: dict[str, str],
    variant_groups: dict[tuple[str, str], list[str]],
    tags: dict[tuple[str, str], list[str]],
) -> list[dict[str, str]]:
    blocks: list[dict[str, str]] = []
    for sbc_path in sorted(cube_blocks.rglob("*.sbc")):
        try:
            root = ET.parse(sbc_path).getroot()
        except ET.ParseError as error:
            raise ValueError(f"Invalid XML in {sbc_path}: {error}") from error

        # Space Engineers nests both IDs inside <Id> in a <Definition>.
        # Ignore other records in CubeBlocks (such as BlockPositions).
        definition_number = 0
        for definition in root.iter():
            if tag_name(definition) != "Definition":
                continue
            definition_number += 1
            id_element = next(
                (child for child in definition if tag_name(child) == "Id"), None
            )
            if id_element is None:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} has no <Id> element"
                )
            type_id = child_text(id_element, "TypeId").removeprefix("MyObjectBuilder_")
            # Empty SubtypeId is valid for default blocks (for example Door).
            subtype_id = child_text(id_element, "SubtypeId")
            if not type_id:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} has no TypeId"
                )
            display_key = child_text(definition, "DisplayName")
            if not display_key:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} ({type_id}/{subtype_id}) "
                    "has no DisplayName"
                )
            if display_key.startswith("DisplayName_") and display_key not in localization:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} ({type_id}/{subtype_id}) "
                    f"references missing localization key {display_key!r}"
                )
            if display_key in localization and not localization[display_key]:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} ({type_id}/{subtype_id}) "
                    f"has an empty localization value for {display_key!r}"
                )
            cube_size = child_text(definition, "CubeSize")
            if cube_size not in {"Small", "Large"}:
                raise ValueError(
                    f"{sbc_path}: Definition #{definition_number} ({type_id}/{subtype_id}) "
                    f"has unexpected CubeSize {cube_size!r}"
                )
            block_pair_name = child_text(definition, "BlockPairName") or display_key
            blocks.append(
                {
                    "TypeID": type_id,
                    "SubtypeID": subtype_id,
                    "SBC File": sbc_path.stem.removeprefix("CubeBlocks_"),
                    "In-game Name": localization.get(display_key, display_key),
                    "BlockPairName": block_pair_name,
                    "_BVGs": variant_groups.get((type_id, subtype_id), []),
                    "_Tags": tags.get((type_id, subtype_id), []),
                    "_CubeSize": cube_size,
                }
            )

    unique: dict[tuple[str, str], dict[str, str]] = {}
    for block in blocks:
        key = (block["TypeID"], block["SubtypeID"])
        if key in unique:
            first_file = unique[key]["SBC File"]
            raise ValueError(
                f"Duplicate block definition {block['TypeID']}/{block['SubtypeID']} "
                f"in {first_file} and {block['SBC File']}"
            )
        unique[key] = block
    if not unique:
        raise ValueError(f"No block definitions found under {cube_blocks}")
    return sorted(
        unique.values(),
        key=lambda row: (
            (row["BlockPairName"] or row["In-game Name"]).casefold(),
            {"Small": 0, "Large": 1}.get(row["_CubeSize"], 2),
            row["In-game Name"].casefold(),
            row["SubtypeID"].casefold(),
        ),
    )


def scoped_metadata(members: list[dict[str, str]], field: str) -> str:
    """Keep metadata size-specific and label values present on only one size."""
    small_values = list(dict.fromkeys(
        value
        for member in members if member["_CubeSize"] == "Small"
        for value in member[field]
    ))
    large_values = list(dict.fromkeys(
        value
        for member in members if member["_CubeSize"] == "Large"
        for value in member[field]
    ))
    small_set = set(small_values)
    large_set = set(large_values)
    output: list[str] = []
    for value in small_values:
        if value in large_set:
            output.append(value)
        else:
            output.append(f"{value} (small only)")
    for value in large_values:
        if value not in small_set:
            output.append(f"{value} (large only)")
    return ", ".join(output)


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
                "BVG": scoped_metadata([block], "_BVGs"),
                "Tag": scoped_metadata([block], "_Tags"),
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
            "BVG": scoped_metadata(members, "_BVGs"),
            "Tag": scoped_metadata(members, "_Tags"),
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
    if table_template.count(row_start) != 1 or table_template.count(row_end) != 1:
        raise ValueError("Template must include ROW_TEMPLATE_START and ROW_TEMPLATE_END markers")
    before_row, template_and_after = table_template.split(row_start, 1)
    row_template, after_row = template_and_after.split(row_end, 1)
    row_template = row_template.strip("\r\n")
    table_template = before_row.rstrip("\r\n") + "\n" + after_row.lstrip("\r\n")

    def cell(value: str) -> str:
        # Pipes delimit MediaWiki table cells, so encode data pipes explicitly.
        return value.replace("|", "&#124;").replace("\n", "<br>").strip()

    if table_template.count("__GENERATED_DATE__") != 1 or table_template.count("__TABLE_ROWS__") != 1:
        raise ValueError("Template must contain __GENERATED_DATE__ and __TABLE_ROWS__ exactly once")

    rendered_rows = []
    fields = {
        "INGAME_NAME": "In-game Name",
        "NAME_LARGE": "NameLarge",
        "BLOCK_PAIR_NAME": "BlockPairName",
        "TYPE_ID": "TypeID",
        "TYPE_LARGE": "TypeLarge",
        "SUBTYPE_SMALL": "SubtypeId Small",
        "SUBTYPE_LARGE": "SubtypeId Large",
        "BVG": "BVG",
        "TAG": "Tag",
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
            "SUBTYPE_SMALL": "SubtypeId Small",
            "SUBTYPE_LARGE": "SubtypeId Large",
            "BVG": "BVG",
            "TAG": "Tag",
        }
        for optional_token, field in optional_fields.items():
            optional_start = f"<!-- IF_{optional_token} -->"
            optional_end = f"<!-- END_IF_{optional_token} -->"
            if optional_start in rendered_row and optional_end in rendered_row:
                before, optional_and_after = rendered_row.split(optional_start, 1)
                optional_content, after = optional_and_after.split(optional_end, 1)
                rendered_row = before + (optional_content if row.get(field) else "") + after
        if re.search(r"__[A-Z0-9_]+__|<!-- (?:IF_|END_IF_)[A-Z0-9_]+ -->", rendered_row):
            raise ValueError(f"Unresolved or malformed token in row template: {rendered_row}")
        rendered_rows.append(rendered_row.rstrip("\r\n"))

    rendered_table = (
        table_template
        .replace("__GENERATED_DATE__", date.today().isoformat())
        .replace("__TABLE_ROWS__", "\n".join(rendered_rows))
    )
    if re.search(r"__[A-Z0-9_]+__|<!-- (?:IF_|END_IF_)[A-Z0-9_]+ -->", rendered_table):
        raise ValueError("Template contains an unresolved or malformed token")
    return rendered_table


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
    variant_groups_file = args.game_root / "Content" / "Data" / "BlockVariantGroups.sbc"
    block_tags_file = args.game_root / "Content" / "Data" / "BlockTags.sbc"
    for path in (cube_blocks, localization_file, variant_groups_file, block_tags_file):
        if not path.exists():
            parser.error(f"Could not find game data at {path}")

    try:
        localization = load_localization(localization_file)
        variant_groups, tags = load_block_metadata(variant_groups_file, block_tags_file)
        blocks = combine_block_sizes(
            extract_blocks(cube_blocks, localization, variant_groups, tags)
        )
    except (OSError, ET.ParseError, ValueError) as error:
        parser.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if not args.template.is_file():
        parser.error(f"Could not find template file: {args.template}")
    try:
        write_wikitable(args.output, blocks, args.template)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Wrote {len(blocks)} block rows to {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
