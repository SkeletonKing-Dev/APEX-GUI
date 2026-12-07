---
title: Design intent: what should happen when a dimension changes
platform: apex
---
Design intent is the relationship you want the model to keep when it is edited later, for example "the hole stays centred when the plate gets wider". Two sketches can look identical and still behave differently: a hole dimensioned 40 mm from the left edge of an 80 mm plate sits in the middle today, but stays at 40 mm when the width becomes 100 mm. Choose the constraint that states what you mean, not one that only matches the picture.

APEX asks, for each hole in a rectangular plate, which of these the learner wants: stay centred between the left and right edges, stay a fixed distance from the left edge, stay a fixed distance from the right edge, or be free to move. Choose it in the Design intent section of the APEX dock, or leave it on Auto and APEX infers it from how the sketch was built.
