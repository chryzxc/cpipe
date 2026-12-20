import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/run/bin"))
import cpipe as c


def test_required_proof_is_not_template(tmp_path, monkeypatch):
    template = "✅ Done\n## Proof\nAuthor: A <a@example.org>\n<Tests, QA, Review and Steps lines>\nRisk: <risk>\n## Cost\nDetails: here"
    monkeypatch.setattr(c, "report", lambda *a, **kw: template)
    monkeypatch.setattr(c, "_route", lambda *a: "lean")
    monkeypatch.setattr(c, "_report_usage", lambda *a: None)
    out = tmp_path / "report.md"
    text = template.replace("<Tests, QA, Review and Steps lines>", "Tests: passed")
    out.write_text(text)
    assert "unwritten cell <risk>" in c.check_report(tmp_path)
    out.write_text(text.replace("<risk>", "low"))
    assert c.check_report(tmp_path).startswith("PASS:")
    out.write_text(out.read_text().replace("<a@example.org>", ""))
    assert "Proof line changed" in c.check_report(tmp_path)
