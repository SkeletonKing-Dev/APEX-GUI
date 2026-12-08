---
title: Adding dimensions in QCAD
platform: qcad
commands: DimHorizontal, DimVertical, DimAligned, DimRadial, DimDiametric, DimAngular
---
Dimension tools are in the Dimension menu and the CAD toolbar Dimension group. Horizontal (type dh) and Vertical (dv) measure the X or Y distance between two points: click the first point, the second point (use the End or Center snap), then click where the dimension line should sit. Aligned (da) measures the true distance along a slanted line. Radial (dr) and Diametric (dd) label a circle or arc: click the circle, then the position of the text. Angular (dn) measures the angle between two lines.

## Dimensions are labels, not constraints
In QCAD a dimension shows a measurement but does not drive the geometry. To change a size, edit the entity (for example in the Property Editor or with Scale, Move / Copy or Lengthen / Shorten); the dimension updates when it is attached to that entity.
