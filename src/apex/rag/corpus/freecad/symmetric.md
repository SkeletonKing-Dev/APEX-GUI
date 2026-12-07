---
title: Symmetric constraint (centring a point)
platform: freecad
commands: Sketcher_ConstrainSymmetric
---
Constrain symmetric (Sketcher_ConstrainSymmetric, keyboard S) makes two points symmetric about a line or about a third point. To keep a hole at the centre of a rectangle, select two opposite corners of the rectangle (for example bottom-left and top-right), then the circle's centre point, and click Symmetric: the centre becomes the midpoint of those corners and stays centred whatever width or height you give the rectangle.

To centre only horizontally, select the bottom-left and bottom-right corners and then a construction point, or use an expression on the horizontal distance (HoleX = Width / 2).
