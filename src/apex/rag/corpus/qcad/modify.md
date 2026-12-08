---
title: Modifying entities in QCAD
platform: qcad
commands: Translate, Rotate, Mirror, Scale, Offset, Round, Bevel, Trim, TrimBoth, Delete, Explode
---
Most Modify tools (Modify menu, CAD toolbar Modify group) work on a selection: select the entities first, or start the tool, click the entities and press Enter. Move / Copy (type mv) then asks for a reference point and a target point; the dialog that follows chooses Move or Copy and the number of copies. Rotate (ro) asks for a centre and an angle, Mirror (mi) for two points on the mirror line, Scale (sz) for a centre and a factor. Delete removes the selection (Del key).

## Tools that act on one entity
Offset (with Distance) (type of) makes a parallel copy of an outline, inside or outside it: set the distance in the Tool Options bar, click the line, arc or circle, then click the side where the copy goes. Round (rn) adds a fillet: set the radius, then click the two entities. Chamfer / Bevel (ch) cuts a corner with two lengths. Trim (rm) cuts off the part of a line that sticks out past another entity, or extends it to meet one: click the limiting entity first, then click the entity to trim on the part that should stay. Trim Both (tm) trims two crossing entities to each other. Explode (xp) splits a polyline or rectangle into separate lines and arcs.
