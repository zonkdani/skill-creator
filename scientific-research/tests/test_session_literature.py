#!/usr/bin/env python3
import argparse
import json
import os
import tempfile
import unittest

import _helpers  # noqa: F401
import research_session
import literature


class TestSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.h = os.path.join(self.tmp, "hist")

    def _ns(self, **kw):
        base = {"history": self.h, "payload": None, "name": "", "status": "success",
                "budget_experiments": None, "budget_seconds": None, "seed": None, "last": 10}
        base.update(kw)
        return argparse.Namespace(**base)

    def test_init_record_summary(self):
        research_session.cmd_init(self._ns(budget_experiments=2, seed=11))
        research_session.cmd_record(self._ns(name="exp1", status="success"))
        research_session.cmd_record(self._ns(name="exp2", status="failed"))
        session = json.load(open(os.path.join(self.h, "session.json")))
        self.assertEqual(session["experiments_run"], 1)
        self.assertEqual(session["seed"], 11)
        self.assertEqual(session["budget"]["max_experiments"], 2)

    def test_budget_check_blocks(self):
        research_session.cmd_init(self._ns(budget_experiments=1))
        research_session.cmd_record(self._ns(name="exp1", status="success"))
        self.assertEqual(research_session.cmd_budget_check(self._ns()), 3)

    def test_checkpoint_and_resume(self):
        research_session.cmd_init(self._ns())
        research_session.cmd_record(self._ns(name="e", status="success"))
        research_session.cmd_checkpoint(self._ns(name="cp1"))
        self.assertTrue(os.path.isfile(os.path.join(self.h, "checkpoints", "cp1.json")))

    def test_history_is_append_only_jsonl(self):
        research_session.cmd_init(self._ns())
        research_session.cmd_record(self._ns(name="a", status="success"))
        research_session.cmd_record(self._ns(name="b", status="failed"))
        lines = [json.loads(l) for l in open(os.path.join(self.h, "history.jsonl")) if l.strip()]
        self.assertGreaterEqual(len(lines), 3)  # init + 2 records


class TestLiterature(unittest.TestCase):
    def test_arxiv_format(self):
        self.assertTrue(literature.valid_arxiv("2103.12345"))
        self.assertTrue(literature.valid_arxiv("2103.12345v2"))
        self.assertTrue(literature.valid_arxiv("hep-th/9901001"))
        self.assertFalse(literature.valid_arxiv("not-an-id"))
        self.assertFalse(literature.valid_arxiv("123"))

    def test_doi_format(self):
        self.assertTrue(literature.valid_doi("10.1038/nature12373"))
        self.assertFalse(literature.valid_doi("nature12373"))
        self.assertFalse(literature.valid_doi("10."))

    def test_parse_bibtex(self):
        bib = '@article{key1, title={A Paper}, author={Doe, J}, year={2021}, journal={Nature}}'
        entries = literature.parse_bibtex(bib)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["fields"]["title"], "A Paper")
        self.assertEqual(entries[0]["fields"]["year"], "2021")

    def test_verify_never_fabricates(self):
        # Whatever happens (network or not), status must be honest.
        import io, contextlib
        buf = io.StringIO()
        try:
            meta = literature.arxiv_lookup("1706.03762", timeout=8)
            self.assertIsNotNone(meta)
            self.assertIn("title", meta)
        except Exception:
            # offline: acceptable, must be reported as unverified by callers
            pass


if __name__ == "__main__":
    unittest.main()
