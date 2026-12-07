---
title: Sketch constraints and degrees of freedom
platform: freecad
---
Constraints fix the shape and position of sketch geometry. Geometric constraints (coincident, horizontal, vertical, parallel, perpendicular, tangent, equal, symmetric, point on object) fix relationships. Dimensional constraints (horizontal distance, vertical distance, distance, radius, diameter, angle) fix sizes and positions with values.

Each point and line can move in some directions: these are degrees of freedom (DoF). The Solver messages section of the Tasks panel says "Under constrained: N DoF" while something can still move and "Fully constrained" when nothing can; the geometry then turns green (FreeCAD's default colour). A sketch with free DoF can change in unexpected ways when you edit a dimension.

## Redundant and conflicting constraints
If a new constraint repeats what others already enforce, FreeCAD reports a redundant constraint; if it contradicts them, a conflicting constraint. Both are listed in red in the Solver messages with links that select them. Delete or undo the offending constraint (Ctrl+Z). Over-constraining never fixes design intent; choose the one constraint that expresses what you mean.
