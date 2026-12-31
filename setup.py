"""Use the same explicit reader file list for packaging and export."""

from pathlib import Path

from setuptools import setup

reader = Path(__file__).parent / "src/freeinktype/crosspoint/exports.txt"
setup(
    package_data={
        "freeinktype": ["reference.json", "inputs.sha256"],
        "freeinktype.crosspoint": [
            "audit.c",
            "edges.ecn",
            "exports.txt",
            *reader.read_text().splitlines(),
        ],
        "freeinktype.pebble": [
            "check_catalog.c",
            "system_audit.c",
            "runtime/LICENSE",
            "runtime/freeink_catalog.c",
            "runtime/freeink_catalog.h",
            "runtime/freeink_compose.h",
            "runtime/freeink_system.c",
            "runtime/freeink_system.h",
        ],
    },
)
