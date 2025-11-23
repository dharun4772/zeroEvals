from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class MetricResult:
    name: str
    value: float
    details: Optional[Dict[str, Any]] = None


