"""Pinned public ONNX assets and entirely local CPU inference."""

from dataclasses import dataclass
from functools import lru_cache
import hashlib
import os
from pathlib import Path


DEFAULT_MODELS = Path("data/indexes/models")
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@dataclass(frozen=True)
class Model:
    name: str
    repo: str
    revision: str
    graph_sha256: str

    @property
    def files(self):
        return (("tokenizer.json", "git-sha1", "688882a79f44442ddc1f60d70334a7ff5df0fb47"),
                ("onnx/model_quantized.onnx", "sha256", self.graph_sha256))


ENCODER = Model("encoder", "Xenova/bge-small-en-v1.5", "ea104dacec62c0de699686887e3f920caeb4f3e3",
                "6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4")
RERANKER = Model("reranker", "Xenova/ms-marco-MiniLM-L-6-v2", "a09144355adeed5f58c8ed011d209bf8ee5a1fec",
                 "e9d8ebf845c413e981c175bfe49a3bfa9b3dcce2a3ba54875ee5df5a58639fbe")


def digest(path, algorithm):
    with Path(path).open("rb") as stream:
        if algorithm == "git-sha1":
            h = hashlib.sha1(f"blob {path.stat().st_size}\0".encode(), usedforsecurity=False)
        else:
            h = hashlib.new(algorithm)
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=4)
def load(model, directory):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    folder = Path(directory) / model.name
    for filename, algo, expected in model.files:
        path = folder / filename
        if not path.is_file() or digest(path, algo) != expected:
            raise ValueError(f"Missing or mismatched {model.name} asset {path}. Run scripts/fetch_models.py.")
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = min(os.cpu_count() or 1, 4)
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(folder / "onnx/model_quantized.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


def infer(model, inputs, directory):
    import numpy as np

    tokenizer, session = load(model, str(Path(directory).resolve()))
    encodings = tokenizer.encode_batch(inputs)
    features = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
    feed = {i.name: np.asarray([getattr(row, features[i.name]) for row in encodings], dtype=np.int64)
            for i in session.get_inputs()}
    output = session.run(None, feed)[0]
    if model == RERANKER:
        scores = output.reshape(len(inputs))
        if not np.isfinite(scores).all():
            raise ValueError("Cross-encoder produced a nonfinite relevance score")
        return scores
    # BGE v1.5 uses the final hidden state of CLS followed by L2 normalization.
    vectors = np.ascontiguousarray(output[:, 0, :], dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or np.any(norms == 0) or vectors.shape[1] != 384:
        raise ValueError("Invalid BGE embeddings")
    return vectors / norms
