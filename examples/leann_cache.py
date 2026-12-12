"""Use a released LEANN HNSW graph with bounded on-demand passage vectors."""

import tempfile
from pathlib import Path

from liveindex import Portable
from liveindex.encoders import normalized
from liveindex.leann import BoundedEmbeddings, Graph


def demo():
    model = Portable()
    cache = BoundedEmbeddings(model, budget_bytes=128 * model.dimensions * 4)
    keys = [f"station-{i}" for i in range(256)]
    passages = [f"Sensor {i} stored the clock observation for gauge {i}" for i in range(256)]
    query = normalized(model, ["gauge 12"])[0]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        for revision in (1, 2):
            if revision == 2:
                keys.pop(12)
                passages.pop(12)
                passages[0] = "Replacement sensor reset at noon"
            callback = cache.bind(revision, passages)
            data = normalized(model, passages)
            with Graph(Path(directory) / str(revision), data, keys, "compact", callback) as graph:
                del data
                first = graph.search(query, 5)
                second = graph.search(query, 5)
                assert [key for key, _ in first] == [key for key, _ in second]
                if revision == 2:
                    assert "station-12" not in {key for key, _ in first}
                print(revision, [key for key, _ in first], cache.cache.stats())
    assert cache.cache.hits > 0


if __name__ == "__main__":
    demo()
