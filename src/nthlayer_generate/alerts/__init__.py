"""
NthLayer Alerts Module

Automatic alert generation from awesome-prometheus-alerts templates.

Features:
- Alerting rules for common technologies
- Automatic dependency detection
- Tier-based filtering
- Multi-platform support (Prometheus, Datadog, CloudWatch)
"""

from .loader import AlertTemplateLoader
from .models import AlertRule
from .validator import ValidationResult, validate_and_fix_alert

__all__ = ["AlertRule", "AlertTemplateLoader", "ValidationResult", "validate_and_fix_alert"]
