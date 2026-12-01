from .detector import DetectionBox, DetectionResult, EliminationDetector, TemplateSpec, non_max_suppression
from .simulator import EliminationSimulator
from .state_machine import EliminationStateMachine, StateEvent
from .template_extractor import (
    compute_red_excess,
    extract_red_icon_template,
    extract_white_icon_template,
)

__all__ = [
    "DetectionBox",
    "DetectionResult",
    "EliminationDetector",
    "EliminationSimulator",
    "EliminationStateMachine",
    "StateEvent",
    "TemplateSpec",
    "compute_red_excess",
    "extract_red_icon_template",
    "extract_white_icon_template",
    "non_max_suppression",
]
