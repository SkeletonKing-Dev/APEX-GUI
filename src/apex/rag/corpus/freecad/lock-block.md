---
title: Lock and block constraints
platform: freecad
commands: Sketcher_ConstrainLock, Sketcher_ConstrainBlock
---
Constrain lock (Sketcher_ConstrainLock) fixes a point's X and Y position relative to the origin with two distance constraints. Constrain block (Sketcher_ConstrainBlock) freezes an element where it is. Both are quick ways to remove degrees of freedom, but they record a position, not a design relationship: a locked hole will not follow the plate when the width changes.
