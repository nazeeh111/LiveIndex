import numpy as np
import pytest

from liveindex import Index, Portable, Source
from liveindex.encoders import normalized
from liveindex.leann import BoundedEmbeddings
from liveindex.minilm import MiniLM


def test_native_node_ids_are_not_cache_keys():
    encoder = Portable()
    cache = BoundedEmbeddings(encoder, 2 * 384 * 4)
    previous = cache.bind(1, ["alpha", "beta"])
    np.testing.assert_allclose(previous([0, 1, 0]), normalized(encoder, ["alpha", "beta", "alpha"]))
    current = cache.bind(2, ["beta", "gamma"])
    np.testing.assert_allclose(current([0, 1]), normalized(encoder, ["beta", "gamma"]))
    assert cache.cache.hits == 1
    assert cache.cache.invalidations == 1
    np.testing.assert_allclose(previous([0]), normalized(encoder, ["alpha"]))
    assert cache.cache.stats()["payload_bytes"] == 3072
    assert cache.cache.evictions == 0
    with pytest.raises(ValueError):
        current([-1])
    with pytest.raises(ValueError):
        cache.bind(2, ["gamma"])


def test_boundary_avoids_full_candidate_reencoding(tmp_path):
    index = Index(tmp_path / "cutoff")
    index.apply(
        [
            Source.text(f"{i}", f"word_{i} repeated lexical symbols and lookup text")
            for i in range(128)
        ]
    )
    result = index.search("word_100", k=1, mode="semantic")
    assert result.hits[0].key == "100"
    assert index.status()["encoded"]["rerank"] < 49
    with pytest.raises(ValueError, match="mismatched"):
        MiniLM(tmp_path)


def test_encoder_microbatches_preserve_identity(tmp_path):
    class Observed(Portable):
        preferred_batch_size = 1

        def __init__(self):
            self.sizes = []

        def encode(self, texts):
            self.sizes.append(len(texts))
            return super().encode(texts)

    model = Observed()
    db = Index(tmp_path / "paced", encoder=model)
    db.apply([Source.text(str(i), f"supply {i} tea") for i in range(39)])
    prior = db.search("supply 34", mode="semantic").hits
    db.rebuild()
    assert db.check(deep=True) == 1
    assert set(model.sizes) == {1}
    other = Index(db.path, encoder=model, encoder_batch_size=32)
    assert other.search("supply 34", mode="semantic").hits == prior
    assert other.check(deep=True) == 1 and 32 in model.sizes
    for bad in (True, 0, 33):
        with pytest.raises(ValueError, match="batch size"):
            Index(db.path, encoder_batch_size=bad)
