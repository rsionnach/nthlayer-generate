"""The UID of a service's generated Grafana dashboard: one rule (opensrm-u9z8).

The dashboard builder sets it, and every link to the dashboard (the alert
annotation, the Backstage entity's grafanaDashboard link, the CLI's report)
reads it from here, so a link cannot point at a UID the dashboard does not use.
"""

from __future__ import annotations


def dashboard_uid(service_name: str) -> str:
    """The UID the builder gives *service_name*'s dashboard."""
    return f"{service_name}-overview"


def dashboard_url(grafana_url: str, service_name: str) -> str:
    """The Grafana URL of *service_name*'s dashboard, at *grafana_url*."""
    return f"{grafana_url.rstrip('/')}/d/{dashboard_uid(service_name)}"
