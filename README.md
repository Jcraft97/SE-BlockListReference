# SE Block List

## What the tool does

- Creates a MediaWiki table of Space Engineers blocks.
- Writes the generated table to `BlockList.wiki`.
- Groups Small and Large block variants into one entry when they share a block pair.
- Adds block variant group (`BVG`) and block tag (`Tag`) values when available.
- Keeps `BVG` and `Tag` values size-specific; values present on one side are labeled `(small only)` or `(large only)`.
- Uses `BlockList.template.wiki` for the output layout.

## How to run it

- Run `python GenerateList.py` from this folder.
- Paste the contents of `BlockList.wiki` into a wiki page.
- Edit `BlockList.template.wiki` to change the table or row markup without editing the Python script.
- The generator fills in `__GENERATED_DATE__`, `__TABLE_ROWS__`, and the row field tokens.

## When generation stops with an error

- An `.sbc` file contains invalid XML.
- A block definition is missing its ID, TypeID, or DisplayName.
- A `DisplayName_*` localization key is missing from the localization file.
- A referenced localization value is empty.
- A block has an unexpected CubeSize.
- A TypeID and SubtypeID pair is duplicated.
- A block variant group or tag definition is malformed.
- A required template marker or token is missing or malformed.

Empty `SubtypeId` values are allowed because Space Engineers uses them for some default blocks.

## Data sources

- `C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\CubeBlocks` — block definitions.
- `C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\BlockVariantGroups.sbc` — BVG values.
- `C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\BlockTags.sbc` — Tag values.
- `C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\Localization\MyTexts.resx` — English in-game names.
