---
title: The Dimension tool and distance constraints
platform: freecad
commands: Sketcher_Dimension, Sketcher_ConstrainDistanceX, Sketcher_ConstrainDistanceY, Sketcher_ConstrainDistance
---
FreeCAD 1.x has a contextual Dimension tool (Sketcher_Dimension, keyboard D). Select geometry, click Dimension, and it proposes the matching constraint: a length for a line, a radius or diameter for a circle, a distance between two points. Type the value and press Enter.

## Horizontal and vertical distance
Constrain horizontal distance (Sketcher_ConstrainDistanceX) fixes the X distance between two points or the horizontal length of a line. Constrain vertical distance (Sketcher_ConstrainDistanceY) fixes the Y distance. To set a plate width, select the bottom edge and apply a horizontal distance, then type 80 mm. To place a hole 40 mm from the left edge, select the left edge's lower point (or the origin) and the circle centre, then apply a horizontal distance of 40 mm.

## Naming a dimension
Right-click a constraint in the Constraints list and choose Rename (or double-click its name) to give it a name such as Width or HoleX. Named constraints can be used in expressions, for example HoleX = Width / 2.
