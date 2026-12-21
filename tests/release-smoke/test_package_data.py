"""Smoke test: the installed wheel can read the data it ships (opensrm-ekx5).

Every published wheel up to 5.0.16 shipped no YAML, so on a pip install
``list-templates`` printed nothing, ``init --template`` failed and every
technology alert failed to load. These read through the package's own
loaders, from the installed package, not the source tree.
"""

from __future__ import annotations

from importlib.resources import files

from nthlayer_generate.alerts.loader import AlertTemplateLoader
from nthlayer_generate.specs.template_loader import TemplateLoader

# The ``name:`` of each file in specs/builtin_templates/.
BUILTIN_TEMPLATES = {"background-job", "critical-api", "low-api", "pipeline", "standard-api"}


def test_the_builtin_service_templates_load() -> None:
    assert set(TemplateLoader.load_builtin().templates) == BUILTIN_TEMPLATES


def test_a_technology_alert_template_loads() -> None:
    assert AlertTemplateLoader().load_technology("postgres")


def test_the_alert_templates_ship_their_attribution() -> None:
    assert files("nthlayer_generate").joinpath("alerts/templates/LICENSE").is_file()


def test_the_backstage_schema_ships() -> None:
    schema = files("nthlayer_generate").joinpath("schemas/backstage-entity.schema.json")
    assert schema.is_file()
