# 2-EH Syngas Reformer: PI AF, PI Vision and PI DataLink template

This template covers the steam methane reformer that makes CO/H2 syngas for the 2-EH (oxo) unit.
`tags.csv` is the only file you edit. `build.py` uses it to generate everything else.

| File | What it is | Where it goes |
|---|---|---|
| `tags.csv` | Tag map: 30 attributes with category, unit, tag suffix, example limits and a "Key" flag | Edit this |
| `build.py` | Generator script (needs Python 3 and `openpyxl`) | Run after editing the CSV |
| `reformer_af_template.xml` | AF element template `2EH Syngas Reformer` plus example element `SMR-01` | PI System Explorer: **File > Import from File** |
| `reformer_datalink.xlsx` | Excel workbook with Setup, Tag Map, Live Overview, Shift Report and Trend 24h sheets | Excel with PI DataLink |
| `PI_VISION_BUILD.md` | How to build a PI Vision display on top of the AF template that works for any reformer asset | PI Vision |

## Quick start

1. In `tags.csv`, replace each `TagSuffix` with your real PI tag names. Use the full tag name, or a suffix plus `--prefix`.
2. Replace the example `LoLimit`/`HiLimit` values with your own operating envelope or IOW limits. **The values shipped here are only placeholders. They are not design limits.**
3. Run `python build.py --prefix "U200." --element-name "SMR-01"`.
4. Import the XML in PSE and check in. Open `SMR-01`. Every PI Point attribute should resolve, with no red X icons.
5. Open the workbook. On the Setup sheet, set the PI server name, then press Ctrl+Alt+F9.

## What the AF template contains

- **PI Point attributes.** Each attribute's config string is `\\%Server%\%@Tag Prefix%<suffix>`, so one template serves several reformers.
- **Limit child attributes** with the `LimitLo`/`LimitHi` traits. PI Vision picks these up automatically for trend limit lines and multi-state symbols.
- **Formula attributes:**
  - Molar steam-to-carbon ratio: `(steam kg/h / 18.015) / (NG Nm3/h / 22.414 × carbon number)`
  - Syngas H2/CO ratio
- **Configuration attributes** for `Tag Prefix` and `Feed Carbon Number`.

Units are given in each attribute's description rather than as AF `DefaultUOM`, because UOM abbreviations differ between AF UOM databases. You can set a UOM after import if you want AF to do unit conversion.

## Things to check after the first import
- If the Formula attributes show an error, open them in PSE and re-pick variables A, B and C with the attribute browser. The formula syntax is the same.
- `PITimeFilter` on the Shift Report sheet calculates hours above the Hi limit. It needs a PI DataLink version that includes the Time Filtered function.
