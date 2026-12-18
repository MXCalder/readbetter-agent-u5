"""sbom.cdx.json (CycloneDX) debe abrir y listar exactamente lo que fija requirements.txt."""
import json
import re

from .conftest import ROOT


def test_sbom_coincide_con_requirements():
    bom = json.loads((ROOT / "sbom.cdx.json").read_text(encoding="utf-8"))
    assert bom["bomFormat"] == "CycloneDX" and bom["metadata"]["component"]["name"] == "readbetter-agent"
    in_bom = {(c["name"].lower(), c["version"]) for c in bom["components"]}
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    pins = {(m[1].lower(), m[2]) for m in re.finditer(r"^([A-Za-z0-9_.-]+)==(\S+)", req, re.M)}
    assert in_bom == pins, "regenera el SBOM (ver README, «SBOM»)"
