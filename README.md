# SE Block List

This tool creates a MediaWiki table of Space Engineers blocks.

Run `python GenerateList.py` to generate `BlockList.wiki`, which can be pasted into a wiki page.
The complete output layout is controlled by `BlockList.template.wiki`. Edit the table
and row markup there without changing the Python script. The generator replaces
`__GENERATED_DATE__`, `__TABLE_ROWS__`, and the row field tokens in that template.

Generation stops with an error if an `.sbc` file is invalid, a definition is missing
required fields, a `DisplayName_*` localization key is missing, a cube size is unknown,
or a block definition is duplicated. Empty `SubtypeId` values are allowed because
Space Engineers uses them for some default blocks.

Data is pulled from:
- C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\CubeBlocks (Using the many sbc files in here)
- C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\BlockVariantGroups.sbc (BVG values)
- C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\BlockTags.sbc (Tag values)
- C:\Program Files (x86)\Steam\steamapps\common\SpaceEngineers\Content\Data\Localization\MyTexts.resx (Ingame names in English)
