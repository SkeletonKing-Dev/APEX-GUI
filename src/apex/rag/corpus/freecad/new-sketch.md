---
title: Create a sketch
platform: freecad
commands: Sketcher_NewSketch
---
A sketch is a flat 2D drawing whose lines and circles are controlled by constraints. In Part Design click Create sketch (Sketcher_NewSketch). If no Body exists FreeCAD creates one. A dialog asks for the support plane: choose XY_Plane for a drawing seen from above, then OK. You can also first select a flat face of a solid and then click Create sketch to draw on that face.

FreeCAD switches into sketch edit mode: the view turns to face the plane, the Sketcher toolbars appear and the Tasks panel shows Solver messages, Constraints and Elements. The origin (0, 0) is where the red horizontal axis and green vertical axis meet.

## Opening an existing sketch
Double-click the sketch in the tree (for example Sketch) to edit it again. Leave edit mode with the Close button at the top of the Tasks panel or Sketcher_LeaveSketch. Diagnostics from APEX are drawn for the sketch that is in edit mode.
