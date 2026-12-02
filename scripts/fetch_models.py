"""Fetch only pinned, verified CPU model assets. No corpus data is transmitted."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from shutil import copyfileobj
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.nexustrace.retrieval.models import DEFAULT_MODELS, ENCODER, RERANKER, digest


def fetch(item):
    folder, model, filename, algo, expected = item
    path = folder / model.name / filename
    if path.is_file() and digest(path, algo) == expected:
        return str(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    location = f"https://huggingface.co/{model.repo}/resolve/{model.revision}/{filename}"
    stage = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as output:
            stage = Path(output.name)
            with urlopen(location, timeout=120) as response:
                copyfileobj(response, output, 1024 * 1024)
        if digest(stage, algo) != expected:
            raise ValueError(f"Checksum mismatch downloading {filename}")
        stage.replace(path)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)
    return str(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODELS)
    args = parser.parse_args()
    root = args.model_dir.resolve()
    if root.is_relative_to(Path("data/raw").resolve()):
        parser.error("Choose a model directory outside the raw dataset")
    tasks = [(root, model, *asset) for model in (ENCODER, RERANKER) for asset in model.files]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for path in pool.map(fetch, tasks):
            print(path)


if __name__ == "__main__":
    main()
