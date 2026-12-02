# PI Vision display: 2-EH Syngas Reformer (asset-relative)

Build this display **once** against `SMR-01`. Because every symbol binds to template attributes,
the asset switcher (top-left asset list / "Change asset") works for every element made from
`2EH Syngas Reformer`.

Why this isn't a ready-made display import file: PI Vision's display export/import JSON
format is undocumented and version-specific, so a hand-written file is likely to fail import.
**Export any one display from your PI Vision** (display ••• menu > Export) and share it.
That gives me the exact schema for your version, and I can then generate this display as an importable file.

## Setup
1. New display > Assets pane > browse to `SMR-01`.
2. Turn on **Asset-relative display** (the display settings default when you drag from an AF element).
3. Canvas size: 1920×1080. Background: dark grey (#1E1E1E) for control-room use.

## Layout (left to right, follows the process flow)

```
+-------------------------------------------------------------------------------------------+
|  [Asset name]   S/C ratio [big value]   H2/CO [big value]   CH4 slip [big value]  Time bar|
+------------------+-------------------------------+-------------------+--------------------+
| FEED & STEAM     | RADIANT / FIREBOX             | SYNGAS            | CONVECTION & WHB   |
| NG Feed Flow     | Outlet Temp  (multi-state)    | Syngas Flow       | Stack Temp         |
| Process Steam    | Tube Skin A/B/C/D (bar chart  | H2 / CO / CO2     | Steam Drum P       |
| Mixed Feed Temp  |   with Hi limit marker)       |   (value table)   | Drum Level (multi- |
| Desulf Out Temp  | Arch / Bridgewall Temp        |                   |   state vs Lo/Hi)  |
| Feed Pressure    | Catalyst dP (multi-state)     |                   | BFW / SH Steam T   |
|                  | Draft / O2 / CO / Fuel Gas    |                   |                    |
+------------------+-------------------------------+-------------------+--------------------+
| Trend 1: Outlet Temp + 4 Tube Skin Temps (limits ON)   | Trend 2: S/C ratio, NG, Steam   |
+--------------------------------------------------------+---------------------------------+
| Trend 3: Flue Gas O2, CO, Draft                        | Trend 4: H2/CO, CH4 slip        |
+--------------------------------------------------------+---------------------------------+
```

## Symbol recipe

| Element | Symbol | Bind to | Notes |
|---|---|---|---|
| Header KPIs | Value (large font) | S/C Ratio, H2 to CO Ratio, Methane Slip | Multi-state on S/C using its `Lo` limit |
| Tube skin temps | Vertical bar / gauge | Tube Skin Temp Row A–D | Max = 1000; multi-state: >= Hi = red, >= Hi−20 = amber |
| Outlet temp, dP, drum level, O2, flue CO | Value + multi-state | the attribute | Multi-state "Use limits" binds the `LimitLo`/`LimitHi` traits automatically |
| Process sections | Value table / Table symbol | drag the AF category | Dragging a category (for example "Firing") onto the canvas creates a table with all its attributes |
| Trends | Trend | as shown above | Trend config > "Show limits" draws the trait limits; time range 8 h |
| Process graphics | Shapes / Graphics library (furnace, heat exchanger, drum) | — | Draw a simple box for the firebox with tubes, a stack and a drum, then place values on it |

## Tips
- Add **Collection** symbol (Table or grid) if you have more than one reformer: search
  `Template:"2EH Syngas Reformer"` and show Outlet Temp, max tube skin, S/C per asset.
- Use **Event Frames** (optional): create an AF analysis on the template that opens an
  event frame when any tube skin temp > Hi; drop an Event Table symbol at the bottom.
- Save to a folder like `Reformer/` and share with the operations group.
