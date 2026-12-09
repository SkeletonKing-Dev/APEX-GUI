---
title: Drawing lines and polylines in AutoCAD
platform: autocad
commands: LINE, PLINE, ORTHO
---
Line (Home tab > Draw panel, type L): click or type the first point, then the next point. LINE keeps asking for the next point, so you can draw connected segments one after another, for example 0,0 then @80,0 then @0,50 then @-80,0, then type C and Enter to close back to the start. Press Enter to finish, and U removes the last segment while the command runs. Each segment is a separate line object.

## Polyline and straight lines
Polyline (Home > Draw, type PL) works the same way but makes one connected object, which is easier to offset, fillet and measure; the A option switches to arc segments and W sets a width. Turn on Ortho (F8, status bar) to keep the cursor horizontal or vertical, then point the mouse in a direction and type a distance, for example 80 and Enter.
