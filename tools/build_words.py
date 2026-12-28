"""Makes vaani/static/js/words.js from tools/words.txt. One line is: English|Tamil|Telugu."""
import json
from pathlib import Path

here = Path(__file__).parent
rows = [line.split("|") for line in (here / "words.txt").read_text(encoding="utf-8").splitlines() if line.strip()]
bad = [r for r in rows if len(r) != 3]
if bad:
    raise SystemExit(f"These lines are not complete: {bad}")
out = {en: [ta, te] for en, ta, te in rows}
(here.parent / "vaani/static/js/words.js").write_text("// Made by tools/build_words.py. Change tools/words.txt, not this file.\nexport const WORDS = "
                                                      + json.dumps(out, ensure_ascii=False, indent=0) + ";\n", encoding="utf-8")
print(len(out), "words")
