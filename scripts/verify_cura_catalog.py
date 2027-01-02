"""One resolved browser snapshot covering the complete Cura settings catalog."""
import csv
import json
from pathlib import Path

from server.mosaic_slicer import check_settings


def checked_export(settings):
    payload = check_settings({**settings, "/tmp/input/model.stl": {"extruder_nr": "0"}})
    for group, values in settings.items():
        assert payload[group] == values, group
    return payload


def verify_catalog(page, output):
    """Verify every catalog ID is resolved, exported, and accepted by the server."""
    state = page.evaluate("testSettings.snapshot()")
    catalog = Path(__file__).resolve().parents[1] / "docs/MAPA_AJUSTES_CURA.csv"
    with catalog.open(encoding="utf-8-sig", newline="") as stream:
        identifiers = {row["id"] for row in csv.DictReader(stream)}
    assert identifiers == set(state["enabled"]), "Browser and documented Cura catalogs differ"
    payload = checked_export(state["exported"])
    exported = set().union(*(payload[name].keys() for name in state["exported"]))
    assert identifiers <= exported, "Resolved Cura settings are missing from slice export"
    report = {
        "settings": len(identifiers),
        "browser_resolved": len(state["enabled"]),
        "exported": len(exported),
        "groups": {name: len(values) for name, values in state["exported"].items()},
    }
    (output / "catalog.json").write_text(json.dumps(report, indent=2))
    print("Cura catalog:", report, flush=True)
