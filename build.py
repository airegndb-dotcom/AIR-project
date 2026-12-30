"""Builds the single-file sheet: npm run build, or python3 build.py  ->  dist/Lease_Calculation_Sheet.html"""

import base64
from pathlib import Path

ROOT = Path(__file__).parent
MARK = "{{BUILDING_INSPECTION_BASE64}}"

sheet = (ROOT / "src/sheet.html").read_text(encoding="utf-8")
inspection = (ROOT / "src/building-inspection.html").read_bytes()
if sheet.count(MARK) != 1:
    raise SystemExit(f"src/sheet.html must contain {MARK} exactly once")

out = ROOT / "dist/Lease_Calculation_Sheet.html"
out.parent.mkdir(exist_ok=True)
out.write_text(
    sheet.replace(MARK, base64.b64encode(inspection).decode()), encoding="utf-8"
)
print(f"Built {out.relative_to(ROOT)}")
