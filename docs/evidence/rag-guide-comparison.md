# Guide plans with and without RAG

Model `qwen3.5:4b` on Ollama (local), retrieval `hybrid` over 66 documents. Same prompts, same validation.

| Prompt | RAG | Time (s) | Steps | Steps with a valid tool |
|---|---|---|---|---|
| 1 | off | 128.1 | 12 | 10 of 12 |
| 1 | on | 122.5 | 12 | 12 of 12 |
| 2 | off | 92.9 | 12 | 12 of 12 |
| 2 | on | 98.5 | 11 | 11 of 11 |
| 3 | off | 73.3 | 11 | 6 of 11 |
| 3 | on | 50.6 | 4 | 1 of 4 |

## Prompt 1, RAG off: Create a centered hole plate

> Make an 80 by 50 mm plate with a 10 mm hole that stays centred when I change the width.

1. Click the Std_New button to create a new document. `Std_New`
2. Click the Sketcher_NewSketch button to start drawing a 2D shape. `Sketcher_NewSketch`
3. Click the Sketcher_CreateRectangle button and drag to draw a rectangle. `Sketcher_CreateRectangle`
4. Type 80 in the width field and press Enter to set the rectangle width to 80 mm.
5. Type 50 in the height field and press Enter to set the rectangle height to 50 mm.
6. Click the Sketcher_CreateCircle button and drag to draw a circle. `Sketcher_CreateCircle`
7. Click the Sketcher_ConstrainCoincidentUnified button to make the circle center match the rectangle center. `Sketcher_ConstrainCoincidentUnified`
8. Click the Sketcher_ConstrainEqual button to make the circle radius equal to the rectangle width. `Sketcher_ConstrainEqual`
9. Click the Sketcher_ConstrainDistanceX button and type 40 to set the circle radius to 40 mm. `Sketcher_ConstrainDistanceX`
10. Click the Sketcher_LeaveSketch button to finish the sketch. `Sketcher_LeaveSketch`
11. Click the PartDesign_Body button to create a 3D solid from the sketch. `PartDesign_Body`
12. Click the PartDesign_Pad button and type 5 to extrude the shape by 5 mm. `PartDesign_Pad`

## Prompt 1, RAG on: Create a centred hole plate

> Make an 80 by 50 mm plate with a 10 mm hole that stays centred when I change the width.

1. Click the Std_New button to create a new document. `Std_New`
2. Click the Sketcher_NewSketch button to start drawing your plate shape. `Sketcher_NewSketch`
3. Click the Sketcher_CreateRectangle button and drag to draw a rectangle. `Sketcher_CreateRectangle`
4. Click the Sketcher_Dimension button and type 80 for the width. `Sketcher_Dimension`
5. Click the Sketcher_Dimension button and type 50 for the height. `Sketcher_Dimension`
6. Click the Sketcher_CreateCircle button and drag to draw a small circle inside the plate. `Sketcher_CreateCircle`
7. Click the Sketcher_ConstrainCoincidentUnified button to align the hole with the plate. `Sketcher_ConstrainCoincidentUnified`
8. Click the Sketcher_Dimension button and type 10 for the hole diameter. `Sketcher_Dimension`
9. Click the Sketcher_ConstrainCoincidentUnified button to align the hole with the plate edges. `Sketcher_ConstrainCoincidentUnified`
10. Click the Sketcher_ConstrainCoincidentUnified button to align the hole with the plate edges. `Sketcher_ConstrainCoincidentUnified`
11. Click the Sketcher_LeaveSketch button to finish the sketch. `Sketcher_LeaveSketch`
12. Click the PartDesign_Body button to create a solid body. `PartDesign_Body`

Sources: How to keep a hole centred when the width changes; Design intent: what should happen when a dimension changes; How to keep a hole a fixed distance from an edge; Reading APEX hints in FreeCAD

## Prompt 2, RAG off: Create a hole 40mm from the left edge

> How do I put a hole exactly 40 mm from the left edge of my rectangle?

1. Open FreeCAD and select the PartDesign workbench from the toolbar. `PartDesign_Body`
2. Click the Body button to create a new solid object. `PartDesign_Body`
3. Click the Sketcher workbench to switch to sketching mode. `Sketcher_NewSketch`
4. Click the Rectangle button to draw a rectangle. `Sketcher_CreateRectangle`
5. Click the Dimension button to add a length dimension to the rectangle. `Sketcher_Dimension`
6. Type 100 and press Enter to set the rectangle width to 100 mm. `Sketcher_Dimension`
7. Click the Circle button to draw a circle for the hole. `Sketcher_CreateCircle`
8. Click the Dimension button to add a radius dimension to the circle. `Sketcher_Dimension`
9. Type 10 and press Enter to set the hole radius to 10 mm. `Sketcher_Dimension`
10. Click the Sketcher workbench to exit the sketch mode. `Sketcher_LeaveSketch`
11. Click the Pad button to extrude the sketch into a solid. `PartDesign_Pad`
12. Type 50 and press Enter to extrude the shape 50 mm deep. `PartDesign_Pad`

## Prompt 2, RAG on: Create a plate with a fixed hole

> How do I put a hole exactly 40 mm from the left edge of my rectangle?

1. Open the Sketcher workbench and create a new sketch named Plate. `Sketcher_NewSketch`
2. Draw a rectangle in the sketch by clicking the origin and then a point 80 mm to the right. `Sketcher_CreateRectangle`
3. Draw a circle for the hole by clicking the origin and then a point 20 mm up. `Sketcher_CreateCircle`
4. Apply a horizontal distance constraint of 40 mm between the origin and the hole center. `Sketcher_ConstrainDistanceX`
5. Add a horizontal dimension of 80 mm to the rectangle width. `Sketcher_Dimension`
6. Add a vertical dimension of 40 mm to the rectangle height. `Sketcher_Dimension`
7. Finish the sketch by clicking the close sketch button. `Sketcher_LeaveSketch`
8. Open the PartDesign workbench and create a new body named PlateBody. `PartDesign_Body`
9. Extrude the sketch to create the plate by clicking the Pad tool. `PartDesign_Pad`
10. Type 10 mm in the extrusion distance field and click OK. `PartDesign_Pad`
11. Fit the view to show the entire plate. `Std_ViewFitAll`

Sources: How to keep a hole a fixed distance from an edge; How to keep a hole centred when the width changes; The Dimension tool and distance constraints: Horizontal and vertical distance; Draw a rectangle in the Sketcher

## Prompt 3, RAG off: Fixing an under-constrained sketch

> My sketch says under constrained, how do I fix it?

1. Click the Sketcher_ConstrainCoincidentUnified tool to make two points touch each other. `Sketcher_ConstrainCoincidentUnified`
2. Click the first point of your sketch, then click the second point to connect them.
3. Click the Sketcher_ConstrainEqual tool to make two line segments the same length. `Sketcher_ConstrainEqual`
4. Click the first line segment, then click the second line segment to match their lengths.
5. Click the Sketcher_ConstrainDistanceX tool to set a specific horizontal distance between two points. `Sketcher_ConstrainDistanceX`
6. Click the first point, type 50 in the distance box, then click the second point to set the width.
7. Click the Sketcher_ConstrainDistanceY tool to set a specific vertical distance between two points. `Sketcher_ConstrainDistanceY`
8. Click the first point, type 30 in the distance box, then click the second point to set the height.
9. Click the Sketcher_ConstrainLock tool to fix the position of a point so it cannot move. `Sketcher_ConstrainLock`
10. Click a point in your sketch to lock it in place.
11. Click the Sketcher_LeaveSketch tool to finish the sketch and see the message that it is fully constrained. `Sketcher_LeaveSketch`

## Prompt 3, RAG on: Fixing an under-constrained sketch

> My sketch says under constrained, how do I fix it?

1. Open the Tasks panel and look for the message saying your sketch is under constrained. This means the sketch has too many degrees of freedom and can move or change shape unexpectedly.
2. Select the rectangle you just drew in the sketch. You need to fix its position and size so it cannot move.
3. Go to the Sketcher workbench menu and choose Constrain > Lock. This locks the selected rectangle to the origin (0,0) in both X and Y directions. `Sketcher_ConstrainLock`
4. Check the Tasks panel again. The sketch should now say Fully constrained and the geometry will turn green.

Sources: Sketch constraints and degrees of freedom; Reading APEX hints in FreeCAD; Lock and block constraints; Horizontal and vertical constraints

