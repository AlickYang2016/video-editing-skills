"""Exercise the CLI report offline with synthetic findings and no audio services."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "voice_gate.py"
spec = importlib.util.spec_from_file_location("voice_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
# The CLI below never invokes signal processing. Keep the tests standard-library only.
with patch.dict(sys.modules, {"numpy": object()}):
    spec.loader.exec_module(gate)


class VoiceGateReportTest(unittest.TestCase):
    def report(self, *, asr=True, listen=False, acceptance=None, present=True, empty=False):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lines = folder / "lines.tsv"
            lines.write_text("" if empty else "s1\t示例\n", encoding="utf-8")
            if present:
                (folder / "s1.wav").touch()
            if acceptance is not None:
                (folder / "gate_accept.tsv").write_text("s1\tlisten\t" + acceptance + "\n", encoding="utf-8")
            result = folder / "report.json"
            args = [str(SCRIPT), str(folder), str(lines), "--json", str(result)]
            if not asr:
                args.append("--no-asr")
            row = {k: [] for k in gate.NAMES}
            row.update(n=2, dur=1, notes=[], listen=["疑音"] if listen else [])
            with patch.object(gate, "check", return_value=row) as check, patch.object(sys, "argv", args), \
                    contextlib.redirect_stdout(io.StringIO()) as output:
                code = gate.main()
            self.assertEqual(check.call_count, int(present and not empty))
            data = json.loads(result.read_text(encoding="utf-8"))
            self.assertEqual(data["listening_review"], "not_assessed")
            self.assertIn("技术检查", data["verdict"])
            self.assertIn(data["verdict"], output.getvalue())
            self.assertIn("人工", output.getvalue())
            self.assertIn("Astra 独立实听", output.getvalue())
            self.output = output.getvalue()
            return code, data

    def test_zero_counts_clear_technical_checks_only(self):
        code, data = self.report()
        self.assertEqual(code, 0)
        self.assertEqual(sum(data["totals"].values()), 0)
        self.assertEqual(data["verdict"], "技术检查通过")

    def test_weighted_review_is_left_to_the_listener(self):
        _, data = self.report()
        advice = self.output
        self.assertIn("80", advice)
        self.assertIn("实听确认的错读", advice)
        self.assertNotIn("六项听感都要通过", advice)
        self.assertEqual(data["listening_review"], "not_assessed")

    def test_uncertain_syllable_needs_listening(self):
        code, data = self.report(listen=True)
        self.assertEqual(code, 1)
        self.assertEqual(data["totals"]["listen"], 1)
        self.assertIn("实听", data["verdict"])

    def test_accepted_finding_does_not_clear_listening(self):
        code, data = self.report(listen=True, acceptance="本版 0.4 秒处已核实专名")
        self.assertEqual(code, 0)
        self.assertEqual(data["accepted"]["listen"], 1)
        self.assertEqual(data["totals"]["listen"], 0)

    def test_blank_reason_does_not_claim_anyone_listened(self):
        code, data = self.report(listen=True, acceptance="  ")
        self.assertEqual(code, 1)
        self.assertEqual(data["accepted"]["listen"], 0)
        self.assertIsNone(data["findings"][0]["accepted"])

    def test_skipped_asr_is_incomplete(self):
        code, data = self.report(asr=False)
        self.assertEqual(code, 1)
        self.assertIn("没跑识别", data["verdict"])

    def test_missing_clip_does_not_pass(self):
        code, data = self.report(present=False)
        self.assertEqual(code, 1)
        self.assertEqual(data["missing"], ["s1"])

    def test_empty_manifest_does_not_pass(self):
        code, data = self.report(empty=True)
        self.assertEqual(code, 1)
        self.assertIn("空", data["verdict"])


if __name__ == "__main__":
    unittest.main()
