---
title: Drawing lines in QCAD
platform: qcad
commands: Line2P, LineAngle, LineRelativeAngle, DrawPolyline
---
Line from 2 Points (Draw > Line, CAD toolbar Line group, type l): click or type the start point, then the end point. The tool keeps going from the last end point, so you can draw connected segments one after another, for example 0,0 then @80,0 then @0,50 then @-80,0 then @0,-50 for an 80 by 50 outline. Close in the Tool Options bar joins back to the first point, Undo removes the last segment, and Escape stops the chain.

## Other line tools
Line from Angle (type la) draws a line at a set angle and length given in the Tool Options bar. Relative Angle (type lr) draws a line at an angle to an existing entity. Draw Polyline (Draw > Polyline, type pl) works like the line tool but makes one connected polyline entity instead of separate lines.
