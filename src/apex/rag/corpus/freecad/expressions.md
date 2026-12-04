---
title: Expressions in constraints (formulas)
platform: freecad
commands: Sketcher_ConstrainDistanceX
---
A dimensional constraint can be driven by a formula instead of a fixed number. Double-click the constraint (in the 3D view or the Constraints list). In the value box type = (or click the blue f(x) icon) to open the expression editor, and enter a formula such as .Constraints.Width / 2, then OK. The constraint now shows an f(x) mark and follows the width.

Reference another constraint of the same sketch as .Constraints.Name (note the leading dot); from another object use the object name, for example Sketch.Constraints.Width / 2. The referenced constraint must be named first (right-click → Rename). Expressions are the robust way to express relationships such as "stays centred" or "stays one third from the left".
