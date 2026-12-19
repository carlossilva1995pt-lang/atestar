"""Station names are tidied for reading only; run through Node, which the site's scripts need anyway."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

UTIL = Path(__file__).resolve().parents[2] / "frontend" / "js" / "util.js"
CASES = [
    (("SOSEPOR, LDA.", "GALP"), "Sosepor"),
    (("A. MORGADO, LDA - PA Cepsa Cucujães", "CEPSA"), "PA Cepsa Cucujães"),
    (("F OLIVEIRA MARTINS E COMPANHIA LDA (GALP)", "GALP"), "F Oliveira Martins e Companhia"),
    (("SILVA E CARVALHAS LDA(2)", "GALP"), "Silva e Carvalhas(2)"),
    (("BP João XXIII (Este)", "BP"), "BP João XXIII (Este)"),
    (("AUCHAN Gondomar II - Campanhã", "AUCHAN"), "AUCHAN Gondomar II - Campanhã"),
    (("GALP A12 A.S. Alcochete", "GALP"), "GALP A12 A.S. Alcochete"),
]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_names_lose_legal_forms_and_capitals():
    script = f"""import {{ tidyName }} from {json.dumps(UTIL.as_uri())};
const cases = {json.dumps([c[0] for c in CASES])};
console.log(JSON.stringify(cases.map(([n, b]) => tidyName(n, b))));"""
    out = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == [c[1] for c in CASES]
