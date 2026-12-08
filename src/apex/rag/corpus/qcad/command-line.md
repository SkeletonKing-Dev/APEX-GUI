---
title: Typing commands and coordinates in QCAD
platform: qcad
commands: Line2P, SetRelativeZero
---
Any tool can be started by typing its command in the command line and pressing Enter, for example line or l for Line from 2 Points, rs for Rectangle with Size, cr for Circle: Center, Radius, mv for Move / Copy, of for Offset and tm for Trim Both. When a tool asks for a point you can click in the drawing or type a coordinate and press Enter.

## Coordinate formats
Absolute: x,y, for example 0,0 or 80,50, measured from the origin. Relative: @dx,dy, for example @80,0, measured from the last point (the relative zero, shown as a small red cross). Polar: distance<angle, for example 50<30. Relative polar: @distance<angle, for example @50<90 goes 50 units straight up from the last point. Angles are in degrees, counter-clockwise from the positive X axis. Set Relative Zero (Snap menu, type rz) moves the relative zero to a point you click.
