# Release defaults on human questions

This prospective supplemental test addresses two limitations. The earlier 100,000-source stream had only eight human questions. The newer 40,960-source cache comparison used excerpts throughout. Neither can establish how well the shipping defaults serve natural-language questions with a learned encoder. The results here stand separately. They cannot change the original mixed and neural verdict.

The commit introducing [questions.json](questions.json) fixes this design before evaluation. The only check on this new pool before the freeze was availability. [streams.py](streams.py) found 910 eligible paragraphs and distinct questions.

## Inputs and execution

Use SQuAD 1.1 train paragraph offsets 4,000 through 4,999, an interval excluded from calibration, smoke, scale and the two original confirmatory inputs. Use the first human question per paragraph between 100 and 1,000 characters. Exclude exact duplicate contexts and prompts from outside this interval, including the dev split. Keep one entry per text and prompt. This creates a retrieval test with a single annotated source. It cannot establish whether a retrieved answer is complete. No claim is made about what was used to pretrain MiniLM.

For each of seeds 479, 1229 and 3299 use 512 active sources and 192 incoming editions from an independently shuffled pool. Run eight rounds with 12 deletes, 12 replacements and 12 insertions. Change the hot set every two rounds. Run eight requests per round with edit probes, one compaction and one rebuild over the stream for the LiveIndex configurations. Each system gets 192 queries across the three seeds. The seeds can share passages. Use the same barriers, exact reference, single CPU inference thread, MiniLM assets and shuffle method as [replay 1](PROTOCOL.md).

## Decisions and limits

The **release-semantic** and **release-hybrid** systems call the release candidate's `Index` constructor with only the index path and the common encoder. Verify the 4 MiB full-vector budget, 4 MiB packed-code budget and 40 ms maximum read grace. The default user-facing search mode is hybrid. Also measure the original eight LiveIndex configurations in the current engine, with their original cache parameters and no grace. The eight external controls, comparison thresholds and LEANN work decision are inherited verbatim from [frozen.json](frozen.json). Use the separate Linux memory meter and report actual occupancy. At this size the release budgets can accommodate the entire collection, so this is a small, expensive-encoder test. A 512-row full-vector payload is 786,432 bytes.

Report the release semantic candidate against each control. The separate hybrid comparison uses release-hybrid versus hybrid. No blanket latency win unless the semantic candidate beats every external control. Require zero invalid or missing slots and all verified visibility checks. Demand pooled exact recall@10 and current target hit@10 at least as high as control, foreground p95 at most 80% of control, no seed p95 regression, and pooled p99 and verified edit p95 each no higher than 110% of control. The separate LEANN cache work threshold remains 20% fewer encoded rows with both quality floors. Use counts before rounding and keep all requests. Report failures and the actual model and cache costs.

In a dedicated benchmark environment, stage the MiniLM assets and run the following from this commit. Use an empty output directory.

```sh
for seed in 479 1229 3299
do
  python -m benchmarks.replay --suite questions --model minilm --seed "$seed" --output evidence/questions
done
python -m benchmarks.report evidence/questions --questions --reconstruct --output report/questions
```
