"""DatasheetQA: run systems A, B and C, write their raw answers to results/, and score them."""

from __future__ import annotations

import json
import random
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pint
from pydantic import BaseModel
from pydantic_ai import Agent, BinaryContent, NativeOutput, UsageLimits
from pydantic_ai.exceptions import ModelQuotaExceededError, ModelRateLimitError
from pydantic_ai.models import Model
from pydantic_ai.usage import RunUsage

from pinout.gate import Page, numbers_on, readable
from pinout.ingest import Word, page_image, page_texts, page_words
from pinout.schema import ANSWER_OUTPUT, Answer, Claim
from pinout.verify import printed_column

if TYPE_CHECKING:
    from pinout.search import Library
    from pinout.textrag import TextIndex

# dev and dev-casual, the same questions reworded, are for tuning. test and test2 are held out,
# their hashes in eval/*.sha256.
SPLITS = ("dev", "dev-casual", "test", "test2")
TOLERANCE = 0.02  # relative; datasheet values are exact, this only absorbs float noise
RECALL_AT = 5
B_PAGES = 3  # page images in system B's single answer pass
# A question C has not answered within this many tokens counts as wrong: on the free tier one
# wandering run would otherwise spend an hour of the daily quota.
C_TOKENS = 24_000
PINOUT = "B, C: Pinout hybrid"  # the retriever systems B and C use

ABSTAIN_RULES = """\
A question about a limit (maximum, minimum, guaranteed, rated) needs a min or max value. If
the datasheet prints only a typical value, set abstain to typical_only and cite that value. If
the part is not one of these datasheets, set abstain to not_in_corpus; if its datasheet does not
state the value, not_printed. Do not guess.
"""
ANSWER_INSTRUCTIONS = (
    """\
Answer the question from the datasheet pages given, in one or two sentences. Cite every
datasheet value you rely on as a claim: the number exactly as printed, its unit, the doc and
page it is printed on, the line it is in, and its column (min, typ or max) if it sits in one.
"""
    + ABSTAIN_RULES
)
DOCS = "esp32, drv8833, a4988, bme280, ina219, irlz44n, lm358, ne555, p2n2222a, sn74hc595, uln2003a"
CLOSED_INSTRUCTIONS = (
    f"""\
Answer the question from what you know of the part's datasheet, in one or two sentences. The
datasheets are {DOCS}. Cite every datasheet value you rely on as a claim: the number as the
datasheet prints it, its unit, the doc id, your best guess at its page, and its column (min, typ
or max) if it sits in one.
"""
    + ABSTAIN_RULES
)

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
    model: str = ""  # the text model: C's planner, or the one model of A, D and the rest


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


def answer_agent(model: Model, instructions: str = ANSWER_INSTRUCTIONS) -> Agent[None, Answer]:
    """One answer pass with no tools. It asks for strict JSON: gpt-oss-20b often calls a tool it
    was not given, or none, and Groq rejects the reply."""
    return Agent(model, output_type=NativeOutput(Answer, strict=True), instructions=instructions)


async def run_system(
    name: str,
    questions: list[Question],
    answer: Callable[[Question, RunUsage], Awaitable[tuple[Answer, list[Page]]]],
    split: str = "dev",
    model: str = "",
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
                model=model,
            )
        except Exception as exc:  # one failed question must not end the run
            if _rate_limited(exc):
                # The provider's message says which limit, per minute or per day, and for how long.
                stop = f"{name} {q.id}: rate limited, stopping; rerun to resume"
                print(f"{stop}: {exc!r}", flush=True)
                return
            row = Row(
                id=q.id,
                answer=None,
                error=repr(exc)[:500],
                requests=usage.requests,
                pages=[],
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                model=model,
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
    # The vision models answer by tool call: Groq has strict JSON for gpt-oss only.
    agent: Agent[None, Answer] = Agent(
        model, output_type=ANSWER_OUTPUT, instructions=ANSWER_INSTRUCTIONS
    )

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


def system_d(split: str, model: Model) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    """Baseline D: one answer pass over the 5 chunks datasheet-rag retrieved, which
    bench/baseline_d.py writes to results/<split>/context-d.jsonl."""
    agent = answer_agent(model)
    path = results_dir(split) / "context-d.jsonl"
    contexts = {row["id"]: row["chunks"] for row in map(json.loads, _lines(path))}
    if not contexts:
        raise SystemExit(f"{path} is missing; run bench/baseline_d.py {split} first.")

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        chunks = contexts[q.id]
        excerpts = "\n\n".join(
            f"[{c['doc']} page {', '.join(map(str, c['pages']))}]\n{c['text']}" for c in chunks
        )
        result = await agent.run(f"{q.question}\n\n{excerpts}", usage=usage)
        return result.output, [(c["doc"], p) for c in chunks for p in c["pages"]]

    return answer


def closed_book(model: Model) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    """The planner model with no datasheet in front of it: what it knows from training."""
    agent = answer_agent(model, CLOSED_INSTRUCTIONS)

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        result = await agent.run(q.question, usage=usage)
        return result.output, []

    return answer


def oracle(
    texts: dict[Page, str], model: Model
) -> Callable[..., Awaitable[tuple[Answer, list[Page]]]]:
    """A ceiling for one answer pass: the full text of every gold page (for a typical_only
    question, every page printing the typical value; for other unanswerable ones, none)."""
    agent = answer_agent(model)

    async def answer(q: Question, usage: RunUsage) -> tuple[Answer, list[Page]]:
        pages = list(dict.fromkeys((g.doc, p) for g in q.answers + q.evidence for p in g.pages))
        excerpts = "\n\n".join(f"[{doc} page {page}]\n{texts[(doc, page)]}" for doc, page in pages)
        result = await agent.run(f"{q.question}\n\n{excerpts}", usage=usage)
        return result.output, pages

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
            usage_limits=UsageLimits(request_limit=max_requests, total_tokens_limit=C_TOKENS),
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


def right(q: Question, answer: Answer | None) -> bool:
    """An answerable question needs every gold value and no abstention; an unanswerable one
    needs an abstention, for any of the three reasons."""
    if answer is None:
        return False
    if q.unanswerable:
        return answer.abstain is not None
    return answer.abstain is None and correct(q, answer)


def typical_as_limit(q: Question, answer: Answer | None) -> bool:
    """The trap typical_only questions set: citing the typical value as if it were a limit."""
    return (
        q.unanswerable == "typical_only"
        and answer is not None
        and answer.abstain is None
        and any(matches(e, c) for e in q.evidence for c in answer.claims)
    )


def columns_named(
    q: Question, answer: Answer | None, words: Callable[[Page], list[Word]]
) -> tuple[int, int]:
    """Of the claims that give a gold value on a gold page printing it under a min, typ or max
    heading: how many name that column, and how many there are."""
    named = total = 0
    for gold in q.answers:
        for claim in answer.claims if answer else []:
            if claim.doc == gold.doc and claim.page in gold.pages and matches(gold, claim):
                printed = printed_column(claim, words((claim.doc, claim.page)))
                if printed:
                    total += 1
                    named += claim.column == printed
    return named, total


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
        if not path.stem.startswith(("retrieval", "context"))
    }
    lines = [f"DatasheetQA {split}: {len(questions)} answerable questions; counts in brackets."]
    if results:
        models = sorted({r.model for rows in results.values() for r in rows.values() if r.model})
        if models:
            lines += ["", f"Text model: {', '.join(models)}."]
        lines += answer_report(load_questions(split), results, index_dir)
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


def answer_report(
    questions: list[Question], results: dict[str, dict[str, Row]], index_dir: Path
) -> list[str]:
    """Each system's share of questions answered right, with a 95% bootstrap interval, and its
    difference from baseline D paired over the questions both ran."""
    answerable = [q for q in questions if not q.unanswerable]
    unanswerable = [q for q in questions if q.unanswerable]
    typical = [q for q in unanswerable if q.unanswerable == "typical_only"]

    def words(page: Page) -> list[Word]:
        return page_words(index_dir / page[0], page[1])

    out = [
        "",
        "Answers right: every gold value cited on an answerable question, an abstention on an",
        "unanswerable one. Intervals are 95% bootstrap over questions; the difference from D is",
        "paired over the questions both systems ran.",
        "",
        f"| System | Answerable ({len(answerable)}) | Unanswerable ({len(unanswerable)}) "
        f"| All | 95% CI | Minus D | 95% CI | Typical cited as a limit ({len(typical)}) "
        "| Column named | Tokens per question |",
        "|---" * 10 + "|",
    ]
    base = results.get("D", {})
    for system, rows in results.items():
        run = [q for q in questions if q.id in rows]
        if not run:
            continue
        scores = {q.id: float(right(q, rows[q.id].answer)) for q in run}
        cells = [system]
        for part in (answerable, unanswerable):
            done = [scores[q.id] for q in part if q.id in scores]
            cells.append(f"{sum(done):.0f}/{len(done)}" if done else "-")
        mean, low, high = bootstrap(list(scores.values()))
        cells.append(f"{mean:.2f}")
        cells.append(f"[{low:.2f}, {high:.2f}]")
        both = [q for q in run if q.id in base]
        if system != "D" and both:
            baseline = [float(right(q, base[q.id].answer)) for q in both]
            diff, low, high = bootstrap([scores[q.id] for q in both], baseline)
            cells += [f"{diff:+.2f} (n={len(both)})", f"[{low:+.2f}, {high:+.2f}]"]
        else:
            cells += ["-", "-"]
        trapped = [q for q in typical if q.id in rows]
        fell = sum(typical_as_limit(q, rows[q.id].answer) for q in trapped)
        cells.append(f"{fell}/{len(trapped)}" if trapped else "-")
        named = [columns_named(q, rows[q.id].answer, words) for q in run if not q.unanswerable]
        total = sum(t for _, t in named)
        cells.append(f"{sum(n for n, _ in named)}/{total}" if total else "-")
        tokens = [rows[q.id].input_tokens + rows[q.id].output_tokens for q in run]
        cells.append(f"{sum(tokens) / len(tokens):,.0f}" if any(tokens) else "-")
        out.append("| " + " | ".join(cells) + " |")
    return out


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
