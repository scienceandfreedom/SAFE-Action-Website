"""The consensus step must reach the same answer every night, not alternate."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("sklearn")
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "stance_consensus.py"


def _run(repo):
    subprocess.run([sys.executable, str(SCRIPT), "--write", "--repo", str(repo)], check=True, capture_output=True)
    return json.loads((repo / "data/stance-overrides.json").read_text())["overrides"]


def test_a_demoted_label_stays_demoted(tmp_path):
    (tmp_path / "data").mkdir()
    words = {"anti": "prohibits vaccine mandate exemption", "pro": "funds immunization clinic outreach", "monitor": "highway bridge naming budget"}
    hand = {f"TX-{t[0].upper()}{i}": {"billType": t, "reviewer": "greg"} for t in words for i in range(8)}
    bills = [{"billId": k, "state": "TX", "title": f"{words[v['billType']]} {i}", "billType": v["billType"]} for i, (k, v) in enumerate(hand.items())]
    crawler_says = {"billId": "TX-HB9", "state": "TX", "title": "animal health board membership", "billType": "pro"}

    def crawl(overrides):  # the nightly crawl: keyword label first, then saved overrides
        fresh = [dict(b) for b in bills + [crawler_says]]
        for b in fresh:
            b["billType"] = overrides.get(b["billId"], b)["billType"]
        (tmp_path / "data/bills.json").write_text(json.dumps({"bills": fresh}))
        return next(b["billType"] for b in fresh if b["billId"] == "TX-HB9")

    (tmp_path / "data/stance-judge.json").write_text(json.dumps({"verdicts": {}}))
    (tmp_path / "data/stance-overrides.json").write_text(json.dumps({"overrides": hand}))
    seen, overrides = [], hand
    for _ in range(4):
        seen.append(crawl(overrides))
        overrides = _run(tmp_path)
    assert seen == ["pro", "monitor", "monitor", "monitor"]
