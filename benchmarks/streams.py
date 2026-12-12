"""Deterministic corpus construction and edit/query traces, independent of all engines."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .profile import paragraphs

CPYTHON = "4f8bb3947cfbc20f970ff9d9531e1132a9e95396"


@dataclass(frozen=True)
class Size:
    initial: int
    rounds: int
    churn: int
    per_round: int
    hot_period: int
    maintain_period: int


# A churn of C means C removals, C fresh keys and C replacements per round.
SIZES = {
    "smoke": Size(128, 3, 4, 6, 1, 2),
    "mixed": Size(1600, 12, 24, 16, 3, 3),
    "neural": Size(512, 8, 12, 8, 2, 4),
    "scale": Size(100000, 5, 500, 20, 1, 3),
    "questions": Size(512, 8, 12, 8, 2, 4),
    "pacing": Size(256, 8, 6, 8, 2, 4),
}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def cpython():
    root = Path(".work/cpython")
    if not root.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--depth=1",
                "--branch",
                "v3.13.2",
                "https://github.com/python/cpython.git",
                str(root),
            ],
            check=True,
        )
    revision = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != CPYTHON:
        raise ValueError("Unexpected CPython revision")
    return root


def checkout():
    root = cpython()
    # Materialize only committed .py source files. Ignore untracked files.
    names = subprocess.check_output(
        ["git", "-C", str(root), "ls-tree", "-r", "--name-only", CPYTHON, "Lib"], text=True
    ).splitlines()
    if subprocess.run(
        ["git", "-C", str(root), "diff", "--quiet", CPYTHON, "--", "Lib"], check=False
    ).returncode:
        raise ValueError("Modified CPython inputs")
    for name in names:
        if name.endswith(".py") and not (root / name).is_symlink():
            yield name, (root / name).read_text(encoding="utf-8", errors="replace")


def symbols(smoke):
    seen = set()
    for name, body in checkout():
        if "/test" in name:
            continue
        for match in re.finditer(r"(?m)^[ \t]*(?:async )?(?:def|class) ([a-zA-Z_]\w{7,})\b", body):
            symbol = match.group(1)
            if symbol in seen or (int(sha(symbol)[:6], 16) % 5 == 0) != smoke:
                continue
            seen.add(symbol)
            line = body.count("\n", 0, match.start()) + 1
            text = body[match.start() : match.start() + 760].rsplit("\n", 1)[0]
            if len(text) >= 80:
                yield ("identifier", text, symbol, name, line)


def blocks():
    # Non-overlapping windows from the actual source, including CPython's tests.
    for name, body in checkout():
        offset = 0
        for i in range(0, len(body), 235):
            text = body[i : i + 235]
            words = re.findall(r"[A-Za-z_]\w{4,}", text)
            if len(words) >= 2:
                yield ("excerpt", text, " ".join(words[:3]), name, offset + 1)
            offset += text.count("\n")


def passages(suite):
    split = "dev" if suite in {"mixed", "neural"} else "train"
    for i, p in enumerate(paragraphs(split)):
        if split == "train" and not ((2000 <= i < 4000) if suite == "smoke" else i >= 5000):
            continue
        text = p["context"]
        if 100 <= len(text) <= 1000 and p["qas"]:
            qa = p["qas"][0]
            yield ("question", text, qa["question"], f"SQuAD/{split}/{i}/{qa['id']}", 1)


def unique(records):
    seen = set()
    for row in records:
        fingerprint = sha(row[1])
        if fingerprint not in seen:
            seen.add(fingerprint)
            yield row


def questions(start=4000, stop=5000):
    """One human prompt per paragraph from a separate, unused training slice."""
    train = paragraphs("train")
    rest = [*train[:start], *train[stop:], *paragraphs("dev")]
    seen = {sha(p["context"]) for p in rest}
    prompts = {sha(q["question"]) for p in rest for q in p["qas"]}
    for i, paragraph in enumerate(train[start:stop], start):
        text = paragraph["context"]
        if 100 <= len(text) <= 1000 and paragraph["qas"]:
            question = paragraph["qas"][0]
            prompt = question["question"]
            if sha(text) not in seen and sha(prompt) not in prompts:
                seen.add(sha(text))
                prompts.add(sha(prompt))
                yield ("question", text, prompt, f"SQuAD/train/{i}/{question['id']}", 1)


def corpus(suite, seed):
    size = SIZES[suite]
    count = size.initial + 2 * size.churn * size.rounds
    rng = random.Random(seed)
    if suite in {"questions", "pacing"}:
        natural, code = list(questions(1600, 2000) if suite == "pacing" else questions()), []
        n = count
    else:
        natural = list(unique(passages(suite)))
        code = list(unique(blocks() if suite == "scale" else symbols(suite == "smoke")))
        n = 10000 if suite == "scale" else count * 3 // 4
    rng.shuffle(natural)
    rng.shuffle(code)
    if len(natural) < n or len(code) < count - n:
        raise ValueError(
            f"Insufficient distinct records. Found {len(natural)} passages and {len(code)} code records"
        )
    items = natural[:n] + code[: count - n]
    rng.shuffle(items)
    return [
        {
            "kind": kind,
            "text": text,
            "query": query,
            "source": source,
            "line": line,
            "digest": sha(text),
        }
        for kind, text, query, source, line in items
    ]


def make(suite, seed):
    size = SIZES[suite]
    return schedule(suite, seed, size, corpus(suite, seed))


def schedule(suite, seed, size, docs):
    rng = random.Random(seed + 7001)
    active = {i: i for i in range(size.initial)}
    next_key = size.initial
    cursor = size.initial
    rounds = []
    hot = []
    for epoch in range(size.rounds):
        if epoch % size.hot_period == 0:
            hot = rng.sample(sorted(active), 6)
        before = active.copy()
        # Force one hot deletion per round, then replenish the moving hot set.
        first = hot.pop(0)
        choices = rng.sample(sorted(active.keys() - set(hot) - {first}), size.churn * 2 - 1)
        delete = [first, *choices[: size.churn - 1]]
        replaced = choices[size.churn - 1 :]
        for key in delete:
            del active[key]
        new = list(range(next_key, next_key + size.churn))
        next_key += size.churn
        updates = []
        for key in replaced + new:
            active[key] = cursor
            updates.append([key, cursor])
            cursor += 1
        hot.append(new[0])

        def ask(state, key, role):
            return {"target": state[key], "key": key, "role": role}

        queries = [
            ask(before, first, "pre"),
            ask(active, hot[0], "contended"),
            ask(active, replaced[0], "replaced"),
            ask(active, new[0], "added"),
        ]
        maintenance = (epoch + 1) % size.maintain_period == 0
        if maintenance:
            queries.extend([ask(active, hot[1], "maintenance"), ask(active, hot[2], "contended")])
        while len(queries) < size.per_round:
            if rng.random() < 0.7:
                queries.append(ask(active, rng.choice(hot), "hot"))
            else:
                queries.append(ask(active, rng.choice(list(active)), "cold"))
        rounds.append(
            {
                "delete": delete,
                "put": updates,
                "queries": queries,
                "maintenance": maintenance,
                "hot": hot.copy(),
            }
        )
    assert cursor == len(docs)
    trace = {
        "suite": suite,
        "seed": seed,
        "size": asdict(size),
        "documents": docs,
        "rounds": rounds,
    }
    trace["sha256"] = sha(encoded(trace))
    return trace


def manifest(trace):
    """Publish IDs, hashes and origins. The reconstruction command retrieves the text."""
    return {
        **trace,
        "documents": [
            {k: v for k, v in doc.items() if k not in {"text", "query"}}
            | {"query_sha256": sha(doc["query"])}
            for doc in trace["documents"]
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("suite", choices=SIZES)
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    trace = make(args.suite, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(encoded(trace))
    print(trace["sha256"])
