"""Generate PI AF and PI DataLink assets for the 2-EH syngas reformer from tags.csv.

Outputs:
  reformer_af_template.xml  - import in PI System Explorer (File > Import from File)
  reformer_datalink.xlsx    - Excel workbook driven by PI DataLink functions

Usage:  python build.py [--template-name NAME] [--element-name NAME] [--prefix PREFIX]
"""
import argparse
import csv
from pathlib import Path
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).parent

# Calculated attributes (AF Formula data reference). Variables reference sibling attributes by name.
FORMULAS = [
    {
        "Attribute": "Steam to Carbon Ratio",
        "Category": "Calculated",
        "UOM": "mol/mol",
        "Description": "Molar S/C = (steam kg/h / 18.015) / (NG Nm3/h / 22.414 * carbon number)",
        "Config": "A=Process Steam Flow;B=NG Feed Flow;C=Feed Carbon Number;"
                  "[(A/18.015)/(B/22.414*C)]",
        "LoLimit": "2.0", "HiLimit": "",
    },
    {
        "Attribute": "H2 to CO Ratio",
        "Category": "Calculated",
        "UOM": "mol/mol",
        "Description": "Syngas H2/CO molar ratio (dry basis)",
        "Config": "A=Syngas H2;B=Syngas CO;[A/B]",
        "LoLimit": "", "HiLimit": "",
    },
]


def load_tags():
    with open(HERE / "tags.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- AF XML
def _limit_children(lo, hi):
    out = []
    for trait, val in (("LimitLo", lo), ("LimitHi", hi)):
        if val:
            name = "Lo" if trait == "LimitLo" else "Hi"
            out.append(f"""      <AFAttributeTemplate>
        <Name>{name}</Name>
        <IsConfigurationItem>true</IsConfigurationItem>
        <Trait>{trait}</Trait>
        <Type>Double</Type>
        <DefaultValue type="Double">{escape(val)}</DefaultValue>
      </AFAttributeTemplate>""")
    return "\n".join(out)


def _attr(name, desc, category, dr, config, lo="", hi="", type_="Double"):
    children = _limit_children(lo, hi)
    return f"""    <AFAttributeTemplate>
      <Name>{escape(name)}</Name>
      <Description>{escape(desc)}</Description>
      <Type>{type_}</Type>
      <DataReference>{dr}</DataReference>
      <ConfigString>{escape(config)}</ConfigString>
      <AFAttributeCategoryRef>{escape(category)}</AFAttributeCategoryRef>
{children}
    </AFAttributeTemplate>"""


def build_af_xml(tags, template_name, element_name, prefix):
    categories = sorted({t["Category"] for t in tags} | {"Calculated", "Configuration"})
    attrs = [
        f"""    <AFAttributeTemplate>
      <Name>Tag Prefix</Name>
      <Description>Prepended to every tag suffix. Leave empty if TagSuffix holds full tag names.</Description>
      <IsConfigurationItem>true</IsConfigurationItem>
      <Type>String</Type>
      <DefaultValue type="String"></DefaultValue>
      <AFAttributeCategoryRef>Configuration</AFAttributeCategoryRef>
    </AFAttributeTemplate>""",
        f"""    <AFAttributeTemplate>
      <Name>Feed Carbon Number</Name>
      <Description>Average carbon atoms per molecule of NG feed (from feed analysis)</Description>
      <IsConfigurationItem>true</IsConfigurationItem>
      <Type>Double</Type>
      <DefaultValue type="Double">1.05</DefaultValue>
      <AFAttributeCategoryRef>Configuration</AFAttributeCategoryRef>
    </AFAttributeTemplate>""",
    ]
    for t in tags:
        desc = f"{t['Description']} [{t['UOM']}]"
        cfg = rf"\\%Server%\%@Tag Prefix%{t['TagSuffix']}"
        attrs.append(_attr(t["Attribute"], desc, t["Category"], "PI Point", cfg,
                           t["LoLimit"], t["HiLimit"]))
    for f in FORMULAS:
        attrs.append(_attr(f["Attribute"], f"{f['Description']} [{f['UOM']}]", f["Category"],
                           "Formula", f["Config"], f["LoLimit"], f["HiLimit"]))

    cat_xml = "\n".join(
        f"  <AFAttributeCategory>\n    <Name>{escape(c)}</Name>\n  </AFAttributeCategory>"
        for c in categories)
    return f"""<?xml version="1.0" encoding="utf-8"?>
<AF xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" SchemaVersion="2.0">
{cat_xml}
  <AFElementTemplate>
    <Name>{escape(template_name)}</Name>
    <Description>Steam methane reformer producing CO/H2 syngas for the 2-EH (oxo) unit</Description>
    <AllowElementToExtend>true</AllowElementToExtend>
    <InstanceType>Element</InstanceType>
{chr(10).join(attrs)}
  </AFElementTemplate>
  <AFElement>
    <Name>{escape(element_name)}</Name>
    <Template>{escape(template_name)}</Template>
    <AFAttribute>
      <Name>Tag Prefix</Name>
      <Value type="String">{escape(prefix)}</Value>
    </AFAttribute>
  </AFElement>
</AF>
"""


# ---------------------------------------------------------------- Excel / DataLink
HEAD = Font(bold=True, color="FFFFFF")
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
SECTION = Font(bold=True, size=12)


def _header(ws, row, cols):
    for i, c in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i, value=c)
        cell.font, cell.fill = HEAD, HEAD_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)


def build_workbook(tags, prefix):
    wb = Workbook()

    # Setup
    s = wb.active
    s.title = "Setup"
    s["A1"] = "2-EH Syngas Reformer - PI DataLink Workbook"
    s["A1"].font = Font(bold=True, size=14)
    rows = [
        ("PI Data Archive server", "MYPISERVER", "Exact name as shown in DataLink > Settings"),
        ("Tag prefix", prefix, "Prepended to every TagSuffix on the Tag Map sheet"),
        ("Shift start", "t-12h", "PI time string or Excel date/time (e.g. t+6h, *-12h)"),
        ("Shift end", "t+6h", "PI time string or Excel date/time"),
        ("Trend end", "*", "End of the 24 h trend grid on Trend 24h"),
        ("Feed carbon number", 1.05, "Average C atoms per NG molecule"),
    ]
    for i, (k, v, note) in enumerate(rows, 3):
        s.cell(row=i, column=1, value=k).font = Font(bold=True)
        s.cell(row=i, column=2, value=v).fill = PatternFill("solid", fgColor="FFF2CC")
        s.cell(row=i, column=3, value=note).font = Font(italic=True, color="666666")
    s["A11"] = ("PI DataLink must be installed and enabled. Formulas show #NAME? until the add-in "
                "is loaded; then press Ctrl+Alt+F9 to recalculate.")
    s["A12"] = ("Limits on Tag Map are EXAMPLES only - replace them with your unit's "
                "operating envelope / IOW limits before using for alarming.")
    s["A12"].font = Font(bold=True, color="C00000")
    for col, w in zip("ABC", (26, 20, 60)):
        s.column_dimensions[col].width = w
    SRV, PFX, SSTART, SEND, TEND, CN = ("Setup!$B$3", "Setup!$B$4", "Setup!$B$5",
                                       "Setup!$B$6", "Setup!$B$7", "Setup!$B$8")

    # Tag Map
    m = wb.create_sheet("Tag Map")
    _header(m, 1, ["Attribute", "Category", "UOM", "Tag Suffix", "Full Tag", "Lo Limit",
                   "Hi Limit", "Description", "Key"])
    for r, t in enumerate(tags, 2):
        m.cell(row=r, column=1, value=t["Attribute"])
        m.cell(row=r, column=2, value=t["Category"])
        m.cell(row=r, column=3, value=t["UOM"])
        m.cell(row=r, column=4, value=t["TagSuffix"])
        m.cell(row=r, column=5, value=f"={PFX}&D{r}")
        m.cell(row=r, column=6, value=float(t["LoLimit"]) if t["LoLimit"] else None)
        m.cell(row=r, column=7, value=float(t["HiLimit"]) if t["HiLimit"] else None)
        m.cell(row=r, column=8, value=t["Description"])
        m.cell(row=r, column=9, value=t["Key"])
    for col, w in zip("ABCDEFGHI", (26, 18, 9, 14, 22, 9, 9, 50, 5)):
        m.column_dimensions[col].width = w
    m.freeze_panes = "A2"
    tagrow = {t["Attribute"]: r for r, t in enumerate(tags, 2)}

    # Live Overview
    o = wb.create_sheet("Live Overview")
    o["A1"] = "Reformer Live Overview"
    o["A1"].font = Font(bold=True, size=14)
    o["A2"] = "=\"Server: \"&" + SRV
    _header(o, 4, ["Attribute", "Value", "UOM", "Lo", "Hi", "Status", "Tag"])
    r = 5
    for cat in dict.fromkeys(t["Category"] for t in tags):
        o.cell(row=r, column=1, value=cat).font = SECTION
        r += 1
        for t in (t for t in tags if t["Category"] == cat):
            mr = tagrow[t["Attribute"]]
            o.cell(row=r, column=1, value=t["Attribute"])
            o.cell(row=r, column=2, value=f"=PICurrVal('Tag Map'!$E${mr},0,{SRV})")
            o.cell(row=r, column=3, value=f"='Tag Map'!C{mr}")
            o.cell(row=r, column=4, value=f"=IF('Tag Map'!F{mr}=\"\",\"\",'Tag Map'!F{mr})")
            o.cell(row=r, column=5, value=f"=IF('Tag Map'!G{mr}=\"\",\"\",'Tag Map'!G{mr})")
            o.cell(row=r, column=6, value=(
                f'=IF(NOT(ISNUMBER(B{r})),"NO DATA",IF(AND(E{r}<>"",B{r}>E{r}),"HIGH",'
                f'IF(AND(D{r}<>"",B{r}<D{r}),"LOW","OK")))'))
            o.cell(row=r, column=7, value=f"='Tag Map'!E{mr}")
            o.cell(row=r, column=2).number_format = "0.00"
            r += 1
    # calculated rows
    o.cell(row=r, column=1, value="Calculated").font = SECTION
    r += 1
    steam, ng = tagrow["Process Steam Flow"], tagrow["NG Feed Flow"]
    h2, co = tagrow["Syngas H2"], tagrow["Syngas CO"]
    for name, uom, lo, formula in (
        ("Steam to Carbon Ratio", "mol/mol", 2.0,
         f"=IFERROR((B{_find(o, 'Process Steam Flow')}/18.015)/"
         f"(B{_find(o, 'NG Feed Flow')}/22.414*{CN}),\"NO DATA\")"),
        ("H2 to CO Ratio", "mol/mol", None,
         f"=IFERROR(B{_find(o, 'Syngas H2')}/B{_find(o, 'Syngas CO')},\"NO DATA\")"),
    ):
        o.cell(row=r, column=1, value=name)
        o.cell(row=r, column=2, value=formula).number_format = "0.00"
        o.cell(row=r, column=3, value=uom)
        o.cell(row=r, column=4, value=lo if lo is not None else "")
        o.cell(row=r, column=5, value="")
        o.cell(row=r, column=6, value=(
            f'=IF(NOT(ISNUMBER(B{r})),"NO DATA",IF(AND(E{r}<>"",B{r}>E{r}),"HIGH",'
            f'IF(AND(D{r}<>"",B{r}<D{r}),"LOW","OK")))'))
        r += 1
    rng = f"F5:F{r}"
    o.conditional_formatting.add(rng, FormulaRule(formula=['OR(F5="HIGH",F5="LOW")'],
                                                  fill=PatternFill("solid", fgColor="F8CBAD")))
    o.conditional_formatting.add(rng, FormulaRule(formula=['F5="OK"'],
                                                  fill=PatternFill("solid", fgColor="C6EFCE")))
    o.conditional_formatting.add(rng, FormulaRule(formula=['F5="NO DATA"'],
                                                  fill=PatternFill("solid", fgColor="D9D9D9")))
    for col, w in zip("ABCDEFG", (28, 12, 9, 8, 8, 10, 22)):
        o.column_dimensions[col].width = w
    o.freeze_panes = "A5"

    # Shift Report
    sr = wb.create_sheet("Shift Report")
    sr["A1"] = "Reformer Shift Report"
    sr["A1"].font = Font(bold=True, size=14)
    sr["A2"] = f"=\"From \"&{SSTART}&\" to \"&{SEND}"
    _header(sr, 4, ["Attribute", "UOM", "Average", "Minimum", "Maximum", "% Good",
                    "Time Above Hi (h)"])
    r = 5
    for t in (t for t in tags if t["Key"] == "Y"):
        mr = tagrow[t["Attribute"]]
        tag = f"'Tag Map'!$E${mr}"
        sr.cell(row=r, column=1, value=t["Attribute"])
        sr.cell(row=r, column=2, value=t["UOM"])
        for c, mode in ((3, "average"), (4, "minimum"), (5, "maximum"), (6, "pctgood")):
            sr.cell(row=r, column=c,
                    value=f'=PIAdvCalcVal({tag},{SSTART},{SEND},"{mode}","time-weighted",0,1,{SRV})'
                    ).number_format = "0.00"
        if t["HiLimit"]:
            expr = f"'Tag Map'!$E${mr}" + "&\"' > \"&'Tag Map'!$G$" + str(mr)
            sr.cell(row=r, column=7, value=(
                f"=PITimeFilter(\"'\"&{expr},{SSTART},{SEND},\"h\",{SRV})")).number_format = "0.00"
        r += 1
    for col, w in zip("ABCDEFG", (28, 9, 11, 11, 11, 9, 16)):
        sr.column_dimensions[col].width = w

    # Trend 24h (hourly interpolated grid, single-cell functions only)
    tr = wb.create_sheet("Trend 24h")
    tr["A1"] = "Hourly interpolated values, last 24 h before Setup 'Trend end'"
    tr["A1"].font = Font(bold=True)
    keys = [t for t in tags if t["Key"] == "Y"]
    _header(tr, 3, ["Time"] + [t["Attribute"] for t in keys])
    for i in range(25):
        row = 4 + i
        tr.cell(row=row, column=1, value=f'=IF({TEND}="*",NOW(),{TEND})-{24 - i}/24').number_format = \
            "yyyy-mm-dd hh:mm"
        for j, t in enumerate(keys, 2):
            mr = tagrow[t["Attribute"]]
            tr.cell(row=row, column=j,
                    value=f"=PIArcVal('Tag Map'!${'E'}${mr},$A{row},0,{SRV},\"interpolated\")"
                    ).number_format = "0.00"
    tr.column_dimensions["A"].width = 17
    for j in range(2, len(keys) + 2):
        tr.column_dimensions[get_column_letter(j)].width = 13
    tr.freeze_panes = "B4"

    return wb


def _find(ws, name):
    for row in ws.iter_rows(min_col=1, max_col=1):
        if row[0].value == name:
            return row[0].row
    raise KeyError(name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template-name", default="2EH Syngas Reformer")
    ap.add_argument("--element-name", default="SMR-01")
    ap.add_argument("--prefix", default="", help="tag prefix, e.g. 'U200.'")
    a = ap.parse_args()
    tags = load_tags()
    (HERE / "reformer_af_template.xml").write_text(
        build_af_xml(tags, a.template_name, a.element_name, a.prefix), encoding="utf-8")
    build_workbook(tags, a.prefix).save(HERE / "reformer_datalink.xlsx")
    print(f"Wrote reformer_af_template.xml and reformer_datalink.xlsx ({len(tags)} tags)")


if __name__ == "__main__":
    main()
