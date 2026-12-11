import json
from pathlib import Path

from backend.lab_engine.manifest import LabManifest


LAB_ROOT = Path(__file__).resolve().parent
LAB_DIRECTORY_NAMES = (
    "sql-injection",
    "reflected-stored-xss",
    "idor-access-control",
    "auth-session",
    "file-upload",
)


def load_phase5_catalog() -> tuple[LabManifest, ...]:
    manifests: list[LabManifest] = []
    for directory_name in LAB_DIRECTORY_NAMES:
        manifest_path = LAB_ROOT / directory_name / "manifest.json"
        manifest = LabManifest.model_validate_json(
            manifest_path.read_text(encoding="utf-8")
        )
        manifests.append(manifest)
    slugs = [manifest.lab.slug for manifest in manifests]
    if len(slugs) != len(set(slugs)):
        raise ValueError("Duplicate Phase 5 lab slugs are not allowed.")
    return tuple(manifests)
