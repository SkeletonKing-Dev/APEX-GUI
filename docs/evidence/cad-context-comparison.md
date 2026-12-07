# Guide plans with and without the CAD context

Model `qwen3.5:4b` on Ollama (local), BM25 retrieval in both runs. Off: what the guide knew before (telemetry object names; empty when the model was open before APEX started). On: the full state the FreeCAD plugin sends. *Rebuild steps* use Std_New, PartDesign_Body, Sketcher_NewSketch, Sketcher_CreateRectangle or PartDesign_Pad; for the existing plate they redo work the user already has (a Pad step can still be right when it edits the Pad).

| # | Scenario | Context | Time (s) | Steps | Rebuild steps |
|---|---|---|---|---|---|
| 1 | existing plate | off | 141.3 | 12 | 4 |
| 1 | existing plate | on | 83.2 | 5 | 1 |
| 2 | existing plate | off | 53.9 | 5 | 0 |
| 2 | existing plate | on | 23.4 | 2 | 0 |
| 3 | nothing open | off | 89.4 | 11 | 5 |
| 3 | nothing open | on | 109.5 | 12 | 6 |

## Reading the plans (team review, 2026-12-07)

One run per condition with a 4B model, so this shows behaviour, not a statistic.

1. **Thicker plate with a hole.** Without context the model rebuilt the plate from scratch, and with the
   wrong width (100 mm instead of the user's 80). With context it changed the existing Pad to 15 mm,
   added the circle to the existing Sketch and centred it with a symmetric constraint, a valid approach,
   with the correct 5 mm radius. One mistake remains: it says "click the Compute button" (FreeCAD
   has Recompute, and editing the Pad already recomputes).
2. **Make it 60 mm wide.** Without context the model made up a Width property on "the plate object".
   With context it named the right thing, the 80 mm dimension, but did not say to open Sketch first.
   The plan is correct but too short for a beginner.
3. **Nothing open.** Both plans correctly start with a new document. The context does not stop the
   model from building from scratch when it should. Here the rebuild steps are what the user needs.

The context fixes the main failure (redoing or inventing what the user already has). The small
model's knowledge of FreeCAD's interface is still the limit, as in the RAG comparison.

## 1. existing plate, context off: Create a plate with a centered hole

> Make my plate 15 mm thick and add a 10 mm hole in the middle.

1. Open the PartDesign workbench and click the Body button to create a new solid object. `PartDesign_Body`
2. Click the Sketcher workbench and press the New Sketch button to start drawing. `Sketcher_NewSketch`
3. Click the Rectangle tool and drag a box from (0, 0) to (100, 50) to define the plate size. `Sketcher_CreateRectangle`
4. Click the Dimension tool and type 100 for the width to lock the plate dimensions. `Sketcher_Dimension`
5. Click the Dimension tool again and type 50 for the height to lock the plate height. `Sketcher_Dimension`
6. Click the Circle tool and draw a circle at the center point (50, 25) of the plate. `Sketcher_CreateCircle`
7. Click the Dimension tool and type 10 for the radius to fix the hole size. `Sketcher_Dimension`
8. Click the Coincident constraint and select the left edge corner, the hole center, and the origin to center the hole. `Sketcher_ConstrainCoincidentUnified`
9. Click the Coincident constraint again and select the right edge corner, the hole center, and the origin to ensure symmetry. `Sketcher_ConstrainCoincidentUnified`
10. Click the Exit Sketch button to finish drawing and exit the sketch mode. `Sketcher_LeaveSketch`
11. Click the Pad button and type 15 for the extrusion depth to make the plate 15 mm thick. `PartDesign_Pad`
12. Click the Exit Feature button to finish the pad and return to the model tree. `Sketcher_LeaveSketch`

## 1. existing plate, context on: Add thickness and a centered hole

> Make my plate 15 mm thick and add a 10 mm hole in the middle.

1. In the PartDesign workbench, select the existing Pad object in the model tree and change its Length value to 15 mm. `PartDesign_Pad`
2. Select the existing sketch object in the model tree and add a new circle geometry to it. `Sketcher_CreateCircle`
3. Select the newly created circle and apply the Constrain radius tool to set its size to 5 mm.
4. Select the circle and apply the Constrain symmetric constraint to the two opposite corners of the rectangle to keep it centered.
5. Select the Pad object in the model tree and click the Compute button to update the model with the new thickness.

## 2. existing plate, context off: Resize plate width

> The plate is too wide, make it 60 mm.

1. Open the PartDesign workbench if it is not already active. In the model tree, select the existing plate object to edit its dimensions.
2. Click the plate object in the model tree to select it, then press the F3 key to open the Properties panel on the right side of the screen.
3. In the Properties panel, find the Width field and type 60 into it to change the plate width from its current value.
4. Press the Enter key to confirm the new width value and trigger the model to recalculate.
5. Look at the plate in the 3D view to confirm that its width has changed to 60 mm. `Std_ViewFitAll`

## 2. existing plate, context on: Resize Plate Width

> The plate is too wide, make it 60 mm.

1. Click the horizontal dimension value '80' in the sketch properties panel to select it.
2. Type '60' to change the plate width from 80 mm to 60 mm.

## 3. nothing open, context off: Create a Plate

> Make an 80 by 50 mm plate that is 10 mm thick.

1. Click the Std_New button to create a new document. `Std_New`
2. Click the PartDesign workbench button to start working with parts.
3. Click the PartDesign_Body button to create a new body. `PartDesign_Body`
4. Click the Sketcher_NewSketch button to create a new sketch on the body. `Sketcher_NewSketch`
5. Click the Sketcher_CreateRectangle button and drag to draw a rectangle. `Sketcher_CreateRectangle`
6. Click the Sketcher_ConstrainCoincidentUnified button to align the rectangle corners to the sketch origin. `Sketcher_ConstrainCoincidentUnified`
7. Click the Sketcher_Dimension button, select the bottom edge, and type 80 mm for the width. `Sketcher_Dimension`
8. Click the Sketcher_Dimension button, select the left edge, and type 50 mm for the height. `Sketcher_Dimension`
9. Click the Sketcher_LeaveSketch button to finish the sketch. `Sketcher_LeaveSketch`
10. Click the PartDesign_Pad button and type 10 mm to extrude the plate. `PartDesign_Pad`
11. Click the Std_ViewFitAll button to see the finished plate. `Std_ViewFitAll`

## 3. nothing open, context on: Create a plate

> Make an 80 by 50 mm plate that is 10 mm thick.

1. Click the Std_New button to create a new document. `Std_New`
2. Click the PartDesign workbench button to start designing parts.
3. Click the PartDesign_Body button to create the main solid object. `PartDesign_Body`
4. Click the Sketcher_NewSketch button to open a sketch for drawing. `Sketcher_NewSketch`
5. Click the Sketcher_CreateRectangle button and drag to draw a rectangle. `Sketcher_CreateRectangle`
6. Click the Sketcher_ConstrainCoincidentUnified button to lock the rectangle's bottom-left corner to the origin. `Sketcher_ConstrainCoincidentUnified`
7. Click the Sketcher_Dimension button and type 80 to set the rectangle width. `Sketcher_Dimension`
8. Click the Sketcher_Dimension button and type 50 to set the rectangle height. `Sketcher_Dimension`
9. Click the Sketcher_LeaveSketch button to finish drawing the shape. `Sketcher_LeaveSketch`
10. Click the PartDesign_Pad button to extrude the sketch into a solid. `PartDesign_Pad`
11. Type 10 in the extrusion distance field to make the plate 10 mm thick. `PartDesign_Pad`
12. Click the Std_ViewFitAll button to see the finished plate. `Std_ViewFitAll`

