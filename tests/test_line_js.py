"""The counter's own copy of the queue (line.js) must decide exactly like the server (line.py)."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from vaani.line import LATE, ONTIME, Waiting, order

JS = Path(__file__).parent.parent / "vaani/static/js/line.js"


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node, only for this test")
def test_the_browser_and_the_server_agree():
    rnd, cases, right = random.Random(4), [], []
    for _ in range(1500):
        w = [Waiting(i, rnd.randint(1, 60), rnd.randint(1, 9), rnd.choice([LATE, ONTIME, ONTIME]), rnd.random() < .05, rnd.randint(0, 2))
             for i in range(rnd.randint(0, 12))]
        last, rule = rnd.choice([LATE, ONTIME]), rnd.choice(["alternate", "alternate", "next", "end"])
        cases.append([[x.__dict__ for x in w], last, rule])
        right.append([(x.arrived, x.number, x.lane) for x in order(w, last, rule)])
    code = (f"import {{ order }} from {json.dumps(JS.as_uri())}; let t = ''; for await (const c of process.stdin) t += c;"
            "console.log(JSON.stringify(JSON.parse(t).map(([w, l, r]) => order(w, l, r).map((x) => [x.arrived, x.number, x.lane]))));")
    out = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(out.stdout) == [[list(x) for x in r] for r in right]
