---
title: External geometry
platform: freecad
commands: Sketcher_External
---
External geometry (Sketcher_External) brings edges of other features or sketches into the current sketch as reference lines (magenta), so new geometry can be constrained to them. Use it carefully: if the referenced feature changes topology, the reference can break. APEX's first diagnostic rule does not analyse sketches that depend on external geometry and reports them as inconclusive.
