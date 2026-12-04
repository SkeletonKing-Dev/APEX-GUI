# FYP-1 Final demo script (about 8 minutes)

Before the session, on the presentation laptop:

    uv sync && uv run pytest -m "not freecad"       # sanity check, about 30 s
    uv run apex run --dashboard --open --record demo-$(date +%F).jsonl

Link the plugin into FreeCAD's Mod folder (see README), start FreeCAD, and keep the dashboard on
a second screen. If FreeCAD misbehaves, every step below also works in the dashboard's simulated
CAD host.

1. **The problem (dashboard, Demo fixtures tab).** Click *Run all fixtures*. Point at the pair: the
   same sketch, two intents, two correct answers. "The picture cannot tell them apart."
2. **Genuine defect (FreeCAD).** Draw an 80 × 50 rectangle at the origin, dimension Width, add a
   hole dimensioned 40 mm from the left edge. In the APEX dock choose *Stay centred* and click *Set
   intent*. A red ring appears on the hole and the dock explains the 10 mm offset. On the dashboard,
   press *Play*: the plate grows to 100 mm, the midpoint moves to 50, the hole stays at 40.
3. **Fix it.** Bind the hole dimension to `Width / 2` (Expression editor). The hint clears. Undo:
   it returns. Redo, then *Dismiss*.
4. **Valid alternative.** Switch the intent to *Fixed from left edge, 40 mm*. Nothing is shown, and
   *Check now* confirms the relationship is preserved.
5. **Unintended freedom.** Delete the hole's horizontal dimension and set the intent back to
   centred. The warning says the hole **can move** and shows a feasible off-centre witness.
6. **No intent.** Clear the intent and click *Check now*. The brain asks a question rather than
   guessing.
7. **Neuro part (Intent model tab).** Show the belief bars on the live sketch: it abstains on the
   ambiguous pair. Show the static vs temporal comparison and the synthetic-data banner. When nothing
   is declared, the dock and dashboard show the inferred intent; a confident inference may warn
   (experimental; switch off with *may warn*).
8. **Evidence.** `apex verify` (8/8 agree with FreeCAD), the GUI smoke test timings, and
   `apex replay demo-*.jsonl`, which shows the live session reproduces.
