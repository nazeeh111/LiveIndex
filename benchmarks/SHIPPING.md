# Release regression

The final engine includes the 8 MiB split, 40 ms read grace and the new format for identifier boundaries. To make its actual costs visible, repeat the **first listed seed of each original Linux workload** on the shipping code. These are already observed streams. This is a regression and accounting check with no new superiority decision. Preserve the original evidence and every frozen decision unchanged.

Run all 16 original configurations plus `release-semantic` and `release-hybrid` in fresh interpreters on the same runner per workload. The two release configurations use the constructor defaults. All have the original encoder, trace, chronology, exact reference and query count for their suite and seed. Record post-exec memory, sampled files, encoder work and CPU. Check that the raw manifests reproduce the original public inputs, all visibility assertions finish, and every system returns ten valid slots at the observed revision on every request. Report any issue without substituting a different seed. No cross-runner speed comparison is warranted.

The `shipping` option in [the manual workflow](../.github/workflows/measure.yml) specifies the complete engine list and environment. To repeat it locally, run [the original command](../docs/evaluation.md#reproduction) from this release with mixed/731, neural/731 and scale/4831. Append the following options and use a separate output directory.

```sh
--engines live8 live4 live-recompute live-lru live-retain live-rerank live-packed live-hybrid \
  leann-stored leann-compact leann-pruned leann-cache faiss-sq8 hnswlib hybrid delta \
  release-semantic release-hybrid
```

Use `python -m benchmarks.report evidence/shipping --shipping --reconstruct --output report/shipping` to validate the records and rebuild the table.
