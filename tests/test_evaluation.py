from pathlib import Path
import tempfile
import unittest

from evaluation.compare import _validate_output
from evaluation.answer_compare import score_case


class EvaluationOutputTests(unittest.TestCase):
    def test_answer_metrics_separate_completeness_from_gold_citations(self):
        case = {"gold":["[EMAIL: EM-1]", "[SQL: payouts:PAY-1]"]}
        result = {"status":"excerpts", "missing":["one requested component"],
                  "claims":[{"citations":["[EMAIL: EM-1]", "[SQL: payouts:PAY-1]"]}]}
        score = score_case(case, result)
        self.assertFalse(score["answer_complete"])
        self.assertTrue(score["gold_citations_complete"])
        self.assertFalse(score["complete_with_gold"])

    def test_report_output_cannot_replace_source_or_index_data(self):
        store = Path("data/indexes/evidence.sqlite3")
        for path in ("data/raw/report.json", "data/indexes/semantic.sqlite3", "data/graph/entities.sqlite3"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                _validate_output(Path(path), store)

    def test_report_output_cannot_replace_custom_store_or_journal(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / "evidence.sqlite3"
            for path in (store, Path(str(store) + "-wal"), Path(str(store) + "-journal")):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    _validate_output(path, store)


if __name__ == "__main__":
    unittest.main()
