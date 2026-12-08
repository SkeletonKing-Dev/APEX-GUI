---
title: Typing commands and coordinates in AutoCAD
platform: autocad
commands: LINE, DYNMODE, ID
---
Every AutoCAD command can be typed: type its name or alias (L for LINE, C for CIRCLE, REC for RECTANG) and press Enter. The command line then shows a prompt such as "Specify next point or [Undo]:". Options are in square brackets: type the capital letters of one (U for Undo, C for Close, D for Diameter) and press Enter. Sizes and values such as a length, a radius or a distance are typed in the command line where you type commands, and confirmed with Enter.

## Absolute and relative coordinates
The first point is typed as absolute x,y, for example 0,0 for the origin. Following points are easiest as relative coordinates from the last point: @80,0 is 80 to the right, @0,50 is 50 up, and @50<90 is 50 at 90 degrees (straight up). With Dynamic Input on (F12, tooltips at the cursor) the second point is relative even without @; typing @ works either way. Type #x,y for an absolute point after the first one. ID shows the coordinates of a point you click.
