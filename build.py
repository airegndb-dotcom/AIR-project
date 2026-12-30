"""Builds the single-file sheet: npm run build, or python3 build.py  ->  dist/Lease_Calculation_Sheet.html"""

import base64
from pathlib import Path

ROOT = Path(__file__).parent
MARK = "{{BUILDING_INSPECTION_BASE64}}"
NUMBER_BOX = "{{NUMBER_BOX}}"



def page(name):
    """A page with the shared script for number boxes in it."""
    text = (ROOT / "src" / name).read_text(encoding="utf-8")
    if text.count(NUMBER_BOX) != 1:
        raise SystemExit(f"src/{name} must contain {NUMBER_BOX} exactly once")
    return text.replace(
        NUMBER_BOX, (ROOT / "src/number-box.js").read_text(encoding="utf-8")
    )


sheet = page("sheet.html")
inspection = page("building-inspection.html").encode()
if sheet.count(MARK) != 1:
    raise SystemExit(f"src/sheet.html must contain {MARK} exactly once")

out = ROOT / "dist/Lease_Calculation_Sheet.html"
out.parent.mkdir(exist_ok=True)
out.write_text(
    sheet.replace(MARK, base64.b64encode(inspection).decode()), encoding="utf-8"
)
print(f"Built {out.relative_to(ROOT)}")
