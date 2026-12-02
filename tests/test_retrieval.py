from pathlib import Path
import tempfile
import unittest

from backend.nexustrace import pipeline
from backend.nexustrace.retrieval import DEFAULT_MODELS, Filters, build_index, retrieve
from backend.nexustrace.retrieval.index import OVERLAP, TOKENS, spans
from backend.nexustrace.retrieval.search import fuse


class RetrievalTests(unittest.TestCase):
    def test_fusion_and_time_filters(self):
        fused = fuse({"dense":[("b", {}), ("a", {})], "lexical":[("a", {})]}, 20)
        self.assertEqual(fused[0][0], "a")
        self.assertAlmostEqual(fused[0][1]["rrf"], 1/21 + 1/22)
        for filters in (Filters(start_utc="2026-01-01"), Filters(start_utc="2026-02-01T00:00Z", end_utc="2026-01-01T00:00Z")):
            with self.assertRaises(ValueError):
                filters.where()

    @unittest.skipUnless((DEFAULT_MODELS / "encoder/onnx/model_quantized.onnx").exists() and
                         (DEFAULT_MODELS / "reranker/onnx/model_quantized.onnx").exists(),
                         "Install pinned local models with python -m scripts.fetch_models for neural integration test")
    def test_persistent_neural_search_filters_boundaries_and_staleness(self):
        from tokenizers import Tokenizer
        tok = Tokenizer.from_file(str(DEFAULT_MODELS / "encoder/tokenizer.json"))
        tok.no_truncation()
        tok.no_padding()
        text = "word " * (TOKENS * 2)
        offsets = list(spans(text, tok))
        self.assertEqual((offsets[0][0], offsets[-1][1]), (0, len(text)))
        self.assertGreaterEqual(offsets[0][1] - offsets[1][0], OVERLAP)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "raw"
            (root / "documents").mkdir(parents=True)
            source = root / "documents/guide.md"
            source.write_text("# Reimbursements\nEMP-781 handles travel expense refunds.\n# Broadcast\nCamera frame rates.", encoding="utf-8")
            evidence = Path(tmp) / "evidence.sqlite3"
            index = Path(tmp) / "vectors.sqlite3"
            pipeline.ingest(root, evidence)
            info = build_index(evidence, index_path=index)
            self.assertEqual(info["records"], 2)
            results = retrieve(evidence, "Who pays back travel expenses?", index_path=index, limit=2,
                               filters=Filters(source_type="document", identifier="EMP-781"))
            self.assertEqual(len(results), 1)
            self.assertIn("cross_encoder", results[0]["scores"])
            self.assertIn("refunds", results[0]["excerpt"])
            self.assertEqual(results[0]["locator"], {"line_start":1, "line_end":2})
            self.assertEqual(retrieve(evidence, "expenses", mode="dense", filters=Filters(source_type="log"),
                                      index_path=index), [])
            source.write_text("# Changed\nA new revision.", encoding="utf-8")
            pipeline.ingest(root, evidence)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                retrieve(evidence, "expenses", index_path=index)
