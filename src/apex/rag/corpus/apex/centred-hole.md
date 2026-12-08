---
title: How to keep a hole centred when the width changes
platform: apex
commands: Sketcher_ConstrainSymmetric, Sketcher_ConstrainDistanceX
---
Option 1, expression: name the width dimension Width. If the hole already has a horizontal distance from the left edge (or the origin), double-click that existing constraint; otherwise add one. Type = and enter .Constraints.Width / 2 (or Sketch.Constraints.Width / 2). The hole then moves to 50 mm when the width becomes 100 mm. Do the same for the height with the vertical distance.

Option 2, symmetry: first delete the hole's existing horizontal and vertical distances, if it has them, or the sketch becomes over-constrained. Then select two opposite corners of the rectangle, then the hole centre, and apply Constrain symmetric. The hole stays at the centre for any width and height.

Avoid a plain number such as 40 mm: it only looks centred at the current width. Avoid leaving the hole's horizontal position free: it can drift when the plate is resized.
