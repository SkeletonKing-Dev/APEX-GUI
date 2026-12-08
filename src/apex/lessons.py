"""Authored FreeCAD walkthroughs for the desktop skill tree."""
from .guide.plan import GuidePlan, GuideStep
from .learning import BY_ID


STEPS = {
    "workspace": (
        GuideStep("In FreeCAD, create a new document with New Document.", tool="Std_New"),
        GuideStep("Save the new document as Sketch Practice.FCStd. This is your practice file.", tool="Std_Save"),
        GuideStep("Use the workbench menu to switch to Part.", tool="Std_Workbench"),
        GuideStep("Create a temporary Cube so you have a shape to inspect.", tool="Part_Box"),
        GuideStep("Press Fit All to bring the whole shape into the viewport.", tool="Std_ViewFitAll"),
        GuideStep("Switch to Top, then Front, and identify which axes each view shows.", tool="Std_ViewTop"),
        GuideStep("Switch to Isometric. In the model tree, select Cube and press Space twice. It should disappear and reappear.",
                  tool="Std_ViewIsometric"),
        GuideStep("Delete the temporary Cube from this practice document and save. Confirm the project file opens from the folder where you saved it.",
                  tool="Std_Save"),
    ),
    "sketch": (
        GuideStep("Open Sketch Practice, or create a new document. Choose the Part Design workbench.", tool="Std_Workbench"),
        GuideStep("Click New Sketch. Select XY-plane in the plane picker, then confirm.", tool="Sketcher_NewSketch"),
        GuideStep("With the sketch open, click Rectangle. Set the first corner at the origin and the opposite corner above and to the right.",
                  tool="Sketcher_CreateRectangle"),
        GuideStep("Stop the drawing tool with Esc. Inspect all four corners for joins, then click Close and rename the sketch Plate Profile.",
                  panel="Close"),
        GuideStep("Clear the selection. Create a second sketch on XY-plane for circle practice.", tool="Sketcher_NewSketch"),
        GuideStep("Click Circle From Center, snap its centre to the origin, then click again to set the radius.",
                  tool="Sketcher_CreateCircle"),
        GuideStep("Exit the drawing tool. Drag the circle edge to verify it changes size while the centre remains at the origin. Close the sketch.",
                  panel="Close"),
    ),
    "dimensions": (
        GuideStep("Open Plate Profile for editing. If needed, make a rectangle from the origin on the XY plane."),
        GuideStep("Select a horizontal edge and apply Horizontal Dimension. Enter 80 mm.", tool="Sketcher_ConstrainDistanceX"),
        GuideStep("Select a vertical edge and apply Vertical Dimension. Enter 50 mm.", tool="Sketcher_ConstrainDistanceY"),
        GuideStep("Double-click the 80 mm dimension, change it to 100 mm and check the height stays 50 mm. Restore 80 mm and close the sketch.",
                  panel="Close"),
        GuideStep("Open your circle practice sketch. Select the circle and use Diameter Dimension. Enter 10 mm.",
                  tool="Sketcher_ConstrainDiameter"),
        GuideStep("Verify that the circle shows a diameter of 10 mm. Close the sketch and save the document.", panel="Close"),
    ),
    "constraints": (
        GuideStep("Open the 80 × 50 mm Plate Profile sketch and try dragging a corner. Read its remaining degrees of freedom in Solver messages."),
        GuideStep("Check that one corner is attached to the origin and the four edges are horizontal or vertical. Add only the missing constraints.",
                  tool="Sketcher_ConstrainHorizontal"),
        GuideStep("Check that the outer rectangle shows zero degrees of freedom before adding the hole."),
        GuideStep("Double-click the 80 mm constraint and give it the name PlateWidth. Name the 50 mm constraint PlateHeight."),
        GuideStep("Add an approximate circle inside the outline. Then select the circle and set its diameter to 10 mm.",
                  tool="Sketcher_CreateCircle"),
        GuideStep("Select the circle centre and apply Horizontal Dimension. In the expression editor, enter Constraints.PlateWidth / 2.",
                  tool="Sketcher_ConstrainDistanceX"),
        GuideStep("Select the centre again and apply Vertical Dimension using Constraints.PlateHeight / 2.",
                  tool="Sketcher_ConstrainDistanceY"),
        GuideStep("Edit PlateWidth to 100 mm and verify the centre is now 50 mm from the left edge. Restore 80 mm and save."),
    ),
    "solid": (
        GuideStep("In Part Design, prepare a closed 80 × 50 mm rectangle on XY-plane inside an active Body. Use a profile with just the outline.",
                  tool="Sketcher_NewSketch"),
        GuideStep("Close the sketch and select its entry in the model tree.", panel="Close"),
        GuideStep("Click Pad. Set Length to 8 mm and confirm with OK.", tool="PartDesign_Pad", panel="Length"),
        GuideStep("Switch to Isometric and check that the rectangle became a solid plate.", tool="Std_ViewIsometric"),
        GuideStep("Double-click the Pad in the tree, change Length to 12 mm and confirm. The plan view should remain 80 × 50 mm."),
        GuideStep("Restore 8 mm. Rename Pad to Base Plate and expand it in the tree to find its original sketch.", tool="Std_Save"),
    ),
    "pocket": (
        GuideStep("Open the solid 80 × 50 × 8 mm plate. Select the top face and click New Sketch.", tool="Sketcher_NewSketch"),
        GuideStep("Draw a circle inside the top face, roughly in the middle. Esc exits the drawing tool.", tool="Sketcher_CreateCircle"),
        GuideStep("Select the circle and set its diameter to 10 mm.", tool="Sketcher_ConstrainDiameter"),
        GuideStep("Close the sketch, select it in the tree, then click Pocket. Set Type to Through all and confirm.", tool="PartDesign_Pocket",
                  panel="Type"),
        GuideStep("Look from both sides to verify the cut goes through. Confirm it still goes through if you edit the Pad thickness."),
        GuideStep("Select the top circular rim only. Apply a 0.5 mm Chamfer and verify the bottom rim is unchanged.", tool="PartDesign_Chamfer"),
    ),
    "parametric": (
        GuideStep("Use File → Save As to make a copy of the plate with the constrained, centred hole before experimenting."),
        GuideStep("Open Plate Profile. Verify the horizontal circle-centre constraint uses Constraints.PlateWidth / 2."),
        GuideStep("Change PlateWidth from 80 to 100 mm. Recompute and check that the centre shifts by 10 mm without editing its position."),
        GuideStep("Try adding a second width dimension to the same rectangle edge. Observe whether FreeCAD rejects it or reports redundancy.",
                  tool="Sketcher_ConstrainDistanceX"),
        GuideStep("Cancel the extra constraint or delete only the just-added duplicate. Confirm the original named dimension is still present."),
        GuideStep("Restore PlateWidth to 80 mm and recompute. Confirm that the circle diameter stayed fixed and the hole is centred."),
    ),
    "capstone": (
        GuideStep("Create a separate document for the mounting plate. In Part Design, sketch a rectangle anchored at the origin.", tool="Std_New"),
        GuideStep("Add 100 mm and 60 mm dimensions to the sides. Name the 100 mm constraint PlateLength."),
        GuideStep("Close the sketch and pad it to 8 mm. Rename the sketch Base Profile and the pad Base Plate.", tool="PartDesign_Pad",
                  panel="Length"),
        GuideStep("Select the top face and create a sketch. Add two circles, each Ø8 mm, with centres roughly at (20, 30) and (80, 30).",
                  tool="Sketcher_NewSketch"),
        GuideStep("Dimension both centres 30 mm above the lower edge. Dimension the left centre 20 mm from the left edge."),
        GuideStep("Set the right centre's horizontal dimension to the base sketch's PlateLength minus 20 mm. "
                  "For example, use Sketch.Constraints.PlateLength - 20 mm if the base sketch's internal name is Sketch."),
        GuideStep("Close the hole sketch and pocket it Through all.", tool="PartDesign_Pocket", panel="Type"),
        GuideStep("Change PlateLength to 120 mm and recompute. Check both end offsets stay 20 mm and hole spacing increases to 80 mm."),
        GuideStep("Restore PlateLength to 100 mm and save. Check the finished plate and its two Ø8 mm through-holes before clicking Finish.",
                  tool="Std_Save"),
    ),
}


def lesson_plan(skill_id):
    return GuidePlan(BY_ID[skill_id].title + " · Practice", STEPS[skill_id])
