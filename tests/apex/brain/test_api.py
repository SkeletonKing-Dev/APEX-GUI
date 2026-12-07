from apex.brain.api import BrainAPI
from apex.brain.contracts import Scope
from apex.brain.service import DiagnosticService
from apex.brain.sketches import rect_with_hole


def test_context_text_tells_the_guide_what_the_brain_sees():
    svc = DiagnosticService(lambda steps: None, synchronous=True)
    api = BrainAPI(svc)
    assert api.context_text() == ""
    scope = Scope("e", "Plate", "Sketch")
    svc.handle_message({"op": "snapshot", "snapshot": rect_with_hole(scope=scope).to_dict()})
    svc.handle_message({"op": "diagnostic", "action": "intent", "relation": "centered_between_sides",
                        "scope": scope.to_dict()})
    text = api.context_text()
    assert "sketch Sketch in document Plate" in text
    assert "Declared: holes stay centred" in text
    assert "current APEX hint: The hole will not keep its intended position" in text
