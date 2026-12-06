"""DatasheetQA: run systems A, B and C, write their raw answers to results/, and score them."""

from __future__ import annotations

import json
import random
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pint
from pydantic import BaseModel
from pydantic_ai import Agent, BinaryContent, UsageLimits
from pydantic_ai.exceptions import ModelQuotaExceededError, ModelRateLimitError
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage

from pinout.gate import Page, numbers_on, readable
from pinout.ingest import page_image, page_texts
from pinout.schema import Answer, Claim

if TYPE_CHECKING:
    from pinout.search import Library
    from pinout.textrag import TextIndex

SPLITS = ("dev", "test")  # dev for tuning; test is held out, its hash in eval/test.sha256
TOLERANCE = 0.02  # relative; datasheet values are exact, this only absorbs float noise
RECALL_AT = 5
B_PAGES = 3  # page images in system B's single answer pass
PINOUT = "B, C: Pinout hybrid"  # the retriever systems B and C use

ANSWER_INSTRUCTIONS = """\
Answer the question from the datasheet pages given, in one or two sentences. Cite every
datasheet value you rely on as a claim, with the number exactly as printed and the doc and
page it is printed on.
"""

_ureg = pint.UnitRegistry()


class Gold(BaseModel):
    value: float
    unit: str
    doc: str
    pages: list[int]


class Question(BaseModel):
    id: str
    type: str
    question: str
    answers: list[Gold]  # empty for an unanswerable question
    source: str = ""  # the forum thread the question comes from
    # Why no datasheet answers it: "not_printed", "typical_only" or "not_in_corpus".
    unanswerable: str = ""
    # For a typical_only question, the typical value printed, which is no guaranteed limit.
    evidence: list[Gold] = []


class Row(BaseModel):
    """One system's raw result on one question."""

    id: str
    answer: Answer | None
    error: str | None = None
    requests: int
    pages: list[Page]
    # Planner and reader together, as the provider reported them; a cached call counts as made.
    input_tokens: int = 0
    output_tokens: int = 0


def load_questions(split: str = "dev") -> list[Question]:
    lines = (Path("eval") / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
    return [Question.model_validate_json(line) for line in lines]


def results_dir(split: str) -> Path:
    return Path("results") / split


def relabel_sheet(questions: list[Question], split: str, n: int = 30, seed: int = 0) -> str:
    """A Markdown sheet of `n` questions (all of them, if fewer) picked with a fixed seed, with
    their sources and no answers, for a second person to label blind."""
    n = min(n, len(questions))
    picked = sorted(random.Random(seed).sample(range(len(questions)), n))
    lines = [
        "# Blind relabelling sheet",
        "",
        f"{n} questions picked from the {split} split with random seed {seed}.",
        f"Answer each from the datasheets alone, without looking at eval/{split}.jsonl or any",
        "system's output. Write the value and unit, the datasheet and every page that prints",
        "it, or `unanswerable` and why.",
    ]
    for i in picked:
        q = questions[i]
        lines += [
            "",
            f"## {q.id}",
            "",
            q.question,
            "",
            f"Source: {q.source}" if q.source else "Source: none",
            "",
            "- Answer (value and unit):",
            "- Datasheet and pages:",
        ]
    return "\n".join(lines) + "\n"


def stratified_subset(questions: list[Question], n: int, seed: int = 0) -> list[Question]:
    """`n` questions drawn at random with a fixed seed, split across question types in
    proportion to the full set (largest remainder), returned in file order."""
    by_type: dict[str, list[Question]] = {}
    for q in questions:
        by_type.setdefault(q.type, []).append(q)
    shares = {t: n * len(qs) / len(questions) for t, qs in by_type.items()}
    counts = {t: int(share) for t, share in shares.items()}
    by_remainder = sorted(shares, key=lambda t: (counts[t] - shares[t], t))
    for t in by_remainder[: n - sum(counts.values())]:
        counts[t] += 1
    rng = random.Random(seed)
    chosen = {q.id for t in sorted(by_type) for q in rng.sample(by_type[t], counts[t])}
    return [q for q in questions if q.id in chosen]


def answer_agent(model: Model) -> Agent[None, Answer]:
    return Agent(model, output_type=Answer, instructions=ANSWER_INSTRUCTIONS)


async def run_system(
    name: str,
    questions: list[Question],
    answer: Callable[[Question, RunUsage], Awaitable[tuple[Answer, list[Page]]]],
    split: str = "dev",
) -> None:
    """Append one Row per question to results/<split>/<name>.jsonl, skipping questions done.

    A rate limit the provider's retries could not wait out (a daily cap) ends the run with
    nothing written, so rerunning resumes at that question. Any other failure (retries
    exhausted, request cap) is written with its error and counts as wrong.
    """
    results_dir(split).mkdir(parents=True, exist_ok=True)
    path = results_dir(split) / f"{name}.jsonl"
    done = {Row.model_validate_json(line).id for line in _lines(path)}
    for q in questions:
        if q.id in done:
            continue
        usage = RunUsage()
        try:
            output, pages = await answer(q, usage)
            row = Row(
                id=q.id,
                answer=output,
                requests=usage.requests,
                pages=pages,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )
        except Exception as exc:  # one failed question must not end the run
            if _rate_limited(exc):
                print(f"{name} {q.id}: rate limited, stopping; rerun to resume", flush=True)
                return
            row = Row(
                id=q.id,
                answer=None,
                error=repr(exc)[:500],
                requests=usage.requests,
                pages=[],
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
            )
        with path.open("a", encoding="utf-8") as f:
            f.write(row.model_dump_json() + "\n")
        print(
            f"{name} {q.id}: {'error' if row.error else 'ok'}, {row.requests} requests, "
            f"{row.input_tokens + row.output_tokens} tokens",
            flush=True,
        )


def _rate_limited(exc: BaseException) -> bool:
    if isinstance(exc, BaseExceptionGroup):  # FallbackModel wraps each model's error
        return any(_rate_limited(e) for e in exc.exceptions)
    return isinstance(exc, ModelRateLimitError | ModelQuotaExceededError)


def system_a(index: TextIndex, model: Model) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    agent = answer_agent(model)

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        chunks = index.search(q.question, k=RECALL_AT)
        excerpts = "\n\n".join(f"[{c.doc} page {c.page}]\n{c.text}" for c in chunks)
        result = await agent.run(f"{q.question}\n\n{excerpts}", usage=usage)
        return result.output, [(c.doc, c.page) for c in chunks]

    return answer


def system_b(
    library: Library, index_dir: Path, model: Model
) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    agent = answer_agent(model)

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        hits = library.search(q.question, k=B_PAGES)
        content: list[str | BinaryContent] = [q.question]
        for hit in hits:
            image = page_image(index_dir / hit.doc, hit.page).read_bytes()
            content += [
                f"[{hit.doc} page {hit.page}]",
                BinaryContent(image, media_type="image/png"),
            ]
        result = await agent.run(content, usage=usage)
        return result.output, [(h.doc, h.page) for h in hits]

    return answer


def system_c(
    library: Library, index_dir: Path, planner: Model, reader: Model, max_requests: int
) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    from pinout.agent import Deps, build_agent, build_reader, first_message

    agent, reader_agent = build_agent(planner), build_reader(reader)

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        deps = Deps(library=library, index_dir=index_dir, reader=reader_agent)
        result = await agent.run(
            first_message(q.question, deps),
            deps=deps,
            usage=usage,
            usage_limits=UsageLimits(request_limit=max_requests),
        )
        return result.output, list(deps.read)

    return answer


def retrieval(
    questions: list[Question], library: Library, index: TextIndex, split: str = "dev"
) -> None:
    """Write each retriever's top pages per answerable question to
    results/<split>/retrieval.jsonl. No API calls."""
    rows = []
    for q in questions:
        if q.unanswerable:
            continue
        text_pages: list[Page] = []
        for chunk in index.search(q.question, k=20):
            if (chunk.doc, chunk.page) not in text_pages:
                text_pages.append((chunk.doc, chunk.page))
        rankings = {
            "A: bge-small text chunks": text_pages,
            "BM25 alone": [library.pages[i] for i in library.rank_text(q.question)],
            "colSmol alone": [library.pages[i] for i in library.rank_visual(q.question)],
            PINOUT: [(h.doc, h.page) for h in library.search(q.question)],
        }
        rows.append({"id": q.id, "rankings": {k: v[:RECALL_AT] for k, v in rankings.items()}})
    results_dir(split).mkdir(parents=True, exist_ok=True)
    (results_dir(split) / "retrieval.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8"
    )


def matches(gold: Gold, claim: Claim) -> bool:
    """Same magnitude within TOLERANCE. A unitless gold value (a pin number) compares values only.

    Signs are dropped as the gate drops them: gold values are magnitudes ("how far below ground
    may IN+ go": 0.3 V), while the page prints -0.3 V.
    """
    if not gold.unit:
        return abs(abs(claim.value) - gold.value) <= TOLERANCE * abs(gold.value)
    try:
        value = abs(_ureg.Quantity(claim.value, claim.unit).to(gold.unit).magnitude)
    except (pint.PintError, AttributeError, TypeError, ValueError):
        return False
    return bool(abs(value - gold.value) <= TOLERANCE * abs(gold.value))


def correct(q: Question, answer: Answer | None) -> bool:
    """Every gold value is among the answer's claims. An unanswerable question has no gold
    values, so it is never answered correctly this way."""
    return (
        answer is not None
        and bool(q.answers)
        and all(any(matches(gold, claim) for claim in answer.claims) for gold in q.answers)
    )


def recall(q: Question, pages: list[Page]) -> float:
    """Share of the gold answers with at least one of their pages among `pages`."""
    found = [any((g.doc, p) in pages for p in g.pages) for g in q.answers]
    return sum(found) / len(found)


def score(index_dir: Path, split: str = "dev") -> str:
    """Rebuild every figure from results/<split>/ as a Markdown report; no model is loaded or
    called. Unanswerable questions are left out of these tables."""
    questions = [q for q in load_questions(split) if not q.unanswerable]
    texts: dict[Page, str] = {}
    for doc_dir in index_dir.iterdir():
        for page, text in enumerate(page_texts(doc_dir), start=1):
            texts[(doc_dir.name, page)] = text

    groups: list[tuple[str, Callable[[Question], bool]]] = [
        ("Text", lambda q: q.type == "text"),
        ("Table", lambda q: q.type == "table"),
        ("Diagram", lambda q: q.type == "diagram"),
        ("Two-doc", lambda q: len(q.answers) > 1),
        (
            "No text layer",
            lambda q: any(not readable(texts[(a.doc, p)]) for a in q.answers for p in a.pages),
        ),
        ("All", lambda q: True),
    ]

    def header(qs: list[Question]) -> list[str]:
        return [f"{name} ({sum(map(member, qs))})" for name, member in groups]

    def answer_table(heading: str, qs: list[Question]) -> list[str]:
        names = header(qs)
        out = [
            "",
            heading,
            "",
            f"| System | {' | '.join(names)} | Unsupported claims | Calls per question "
            "| Tokens per question |",
            "|---" * (len(names) + 4) + "|",
        ]
        for system, rows in results.items():
            run = [q for q in qs if q.id in rows]
            cells = [system]
            for _, member in groups:
                group = [q for q in run if member(q)]
                hits = sum(correct(q, rows[q.id].answer) for q in group)
                cells.append(f"{hits}/{len(group)}" if group else "-")
            checkable = unsupported = 0
            for q in run:
                answer = rows[q.id].answer
                for claim in answer.claims if answer else []:
                    cited = (claim.doc, claim.page)
                    if cited not in texts:
                        checkable += 1
                        unsupported += 1
                    elif readable(texts[cited]):
                        checkable += 1
                        unsupported += abs(claim.value) not in numbers_on(texts[cited])
            cells.append(f"{unsupported}/{checkable}" if checkable else "-")
            calls = sum(rows[q.id].requests for q in run) / len(run) if run else None
            cells.append(f"{calls:.1f}" if calls is not None else "-")
            tokens = [rows[q.id].input_tokens + rows[q.id].output_tokens for q in run]
            cells.append(f"{sum(tokens) / len(tokens):,.0f}" if any(tokens) else "-")
            out.append("| " + " | ".join(cells) + " |")
        return out

    results = {
        path.stem: {r.id: r for r in map(Row.model_validate_json, _lines(path))}
        for path in sorted(results_dir(split).glob("*.jsonl"))
        if not path.stem.startswith("retrieval")
    }
    lines = [f"DatasheetQA {split}: {len(questions)} answerable questions; counts in brackets."]
    if results:
        heading = "Answers correct, out of the questions each system has run:"
        lines += answer_table(heading, questions)
        common = set.intersection(*(set(rows) for rows in results.values()))
        if any(set(rows) != common for rows in results.values()):
            shared = [q for q in questions if q.id in common]
            lines += answer_table(f"On the {len(shared)} questions every system has run:", shared)

    rankings = _rankings(results_dir(split))
    if rankings:
        by_id = {q.id: q for q in questions}
        scored = {
            name: {qid: recall(by_id[qid], pages) for qid, pages in ranked.items()}
            for name, ranked in rankings.items()
        }
        lines += [
            "",
            f"Page recall@{RECALL_AT}, with a 95% bootstrap interval over questions for All:",
            "",
            f"| Retriever | {' | '.join(header(questions))} | All, 95% CI |",
            "|---" * (len(groups) + 2) + "|",
        ]
        for name, values in scored.items():
            cells = [name]
            for _, member in groups:
                group = [v for qid, v in values.items() if member(by_id[qid])]
                cells.append(f"{sum(group) / len(group):.2f}" if group else "-")
            _, low, high = bootstrap(list(values.values()))
            cells.append(f"[{low:.2f}, {high:.2f}]")
            lines.append("| " + " | ".join(cells) + " |")
        ours = scored.get(PINOUT)
        if ours:
            lines += [
                "",
                f"{PINOUT} minus each other retriever, paired over the same questions:",
                "",
                "| Retriever | Difference in recall@5 | 95% CI |",
                "|---|---|---|",
            ]
            for name, values in scored.items():
                if name != PINOUT:
                    ids = sorted(values.keys() & ours.keys())
                    diff, low, high = bootstrap([ours[i] for i in ids], [values[i] for i in ids])
                    lines.append(f"| {name} | {diff:+.2f} | [{low:+.2f}, {high:+.2f}] |")
    return "\n".join(lines) + "\n"


def bootstrap(
    values: list[float], baseline: list[float] | None = None, resamples: int = 10_000
) -> tuple[float, float, float]:
    """The mean of `values`, or of `values - baseline` paired question by question, and its
    95% percentile bootstrap interval, resampling questions with a fixed seed."""
    if baseline is not None:
        values = [a - b for a, b in zip(values, baseline, strict=True)]
    rng = random.Random(0)
    means = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(resamples))
    return (
        sum(values) / len(values),
        means[int(0.025 * resamples)],
        means[int(0.975 * resamples) - 1],
    )


def _rankings(folder: Path) -> dict[str, dict[str, list[Page]]]:
    """Each retriever's top pages per question, from retrieval*.jsonl in `folder`."""
    rankings: dict[str, dict[str, list[Page]]] = {}
    for path in sorted(folder.glob("retrieval*.jsonl")):
        for row in map(json.loads, _lines(path)):
            for name, pages in row["rankings"].items():
                rankings.setdefault(name, {})[row["id"]] = [(p[0], p[1]) for p in pages]
    return rankings


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
