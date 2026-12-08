"""APEX GUI: an on-device CAD tutor built on the cangi telemetry module.

    cangi            telemetry from CAD plugins, shared event schema, overlay frames (transport only)
    apex.brain       neuro-symbolic diagnostic core (snapshot state, intent, rules, probes, policy)
    apex.dashboard   local presentation UI; talks to the brain only through apex.brain.api
    apex.guide       temporary LLM walkthrough, off by default
"""
__version__ = "0.1.0"
