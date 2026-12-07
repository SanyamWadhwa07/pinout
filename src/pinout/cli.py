"""`pinout fetch`, `index`, `ask`, `mcp`, `web` and `eval`."""

from __future__ import annotations

import argparse
import asyncio
import functools
import hashlib
import os
import re
import time
import tomllib
import urllib.request
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from dotenv import load_dotenv
from pydantic_ai import UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded

from pinout.ingest import ingest, page_image, page_texts
from pinout.schema import Answer

if TYPE_CHECKING:
    from pinout.search import Library

# 512 px instead of the model's 2048: one image tile a page (75 vectors) instead of up to 17.
# Measured on an i5-13500H with 8 threads: 2.4 s/page at 512 px, 10 s at 1024.
LONGEST_EDGE = 512
# Planner and page-reader calls together; a stuck run stops here instead of burning free quota.
MAX_REQUESTS = 30
SAVE_EVERY = 10  # pages between saves of a datasheet's partial index


def _home() -> Path:
    """Where the datasheets, the index, the model-call cache and the crops live."""
    return Path(os.environ.get("PINOUT_HOME") or Path.home() / ".pinout")


def _datasheets() -> list[dict[str, str]]:
    toml = Path(__file__).with_name("datasheets.toml").read_text(encoding="utf-8")
    sheets: list[dict[str, str]] = tomllib.loads(toml)["datasheet"]
    return sheets


def _download(sheet: dict[str, str]) -> Path:
    """The datasheet's PDF in the home folder, downloaded first if missing, hash checked."""
    pdf = _home() / f"{sheet['id']}.pdf"
    if not pdf.exists():
        pdf.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(sheet["url"], headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=60) as response:
            pdf.write_bytes(response.read())
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if digest != sheet["sha256"]:
        raise SystemExit(f"{pdf}: SHA-256 {digest} does not match datasheets.toml")
    return pdf


def fetch() -> None:
    for sheet in _datasheets():
        print(f"{_download(sheet)}  ok")


def index(folder: Path | None) -> None:
    """Index the datasheets in datasheets.toml, downloading any that are missing, or every
    PDF in `folder`.

    A finished datasheet is skipped and an interrupted one resumes at its next page, so
    rerunning after a stop is safe.
    """
    import torch
    from PIL import Image

    from pinout.textrag import TextEmbedder, text_vectors
    from pinout.visual import VisualIndex

    sources: dict[str, Callable[[], Path]]  # each PDF is downloaded only when it is needed
    if folder is None:
        sources = {s["id"]: functools.partial(_download, s) for s in _datasheets()}
    else:
        pdfs = sorted(folder.glob("*.pdf"))
        if not pdfs:
            raise SystemExit(f"No PDF files in {folder}")
        taken = {s["id"]: "a datasheet Pinout ships with" for s in _datasheets()}
        for path in pdfs:
            if (clash := taken.get(_doc_id(path))) is not None:
                raise SystemExit(
                    f"{path.name} gets the id {_doc_id(path)!r}, as {clash} does; rename it."
                )
            taken[_doc_id(path)] = path.name
        sources = {_doc_id(path): functools.partial(Path, path) for path in pdfs}
    visual: VisualIndex | None = None  # loaded only if a page needs embedding
    total_pages, total_seconds = 0, 0.0
    for name, pdf in sources.items():
        doc_dir = _home() / "index" / name
        if (doc_dir / "visual.pt").exists():
            if not (doc_dir / "words.json").exists():  # indexed before cited crops existed
                ingest(pdf(), doc_dir, render=False)
            print(f"{name}: already indexed")
            continue
        pages = ingest(pdf(), doc_dir)
        visual = visual or VisualIndex(LONGEST_EDGE)
        partial = doc_dir / "visual.partial.pt"
        embeddings = torch.load(partial) if partial.exists() else []
        if embeddings:
            print(f"{name}: resuming at page {len(embeddings) + 1}")
        start, done_before = time.perf_counter(), len(embeddings)
        for n in range(done_before + 1, pages + 1):
            embeddings.append(visual.embed_page(Image.open(page_image(doc_dir, n))))
            if n % SAVE_EVERY == 0:
                torch.save(embeddings, partial)
            per_page = (time.perf_counter() - start) / (n - done_before)
            left = (pages - n) * per_page
            print(
                f"\r{name}: page {n}/{pages}, {per_page:.1f} s/page, {left:.0f} s left  ",
                end="",
                flush=True,
            )
        seconds = time.perf_counter() - start
        torch.save(embeddings, doc_dir / "visual.pt")
        partial.unlink(missing_ok=True)
        embedded = pages - done_before
        if embedded:
            print(f"\r{name}: {pages} pages, {seconds / embedded:.2f} s/page" + " " * 20)
            total_pages += embedded
            total_seconds += seconds
    embedder: TextEmbedder | None = None
    for name in sources:
        if not (_home() / "index" / name / "text.pt").exists():
            print(f"{name}: embedding its text")
            embedder = embedder or TextEmbedder()
            text_vectors(_home() / "index" / name, embedder)
    if total_pages:
        print(f"all new: {total_pages} pages, {total_seconds / total_pages:.2f} s/page")


def _doc_id(pdf: Path) -> str:
    """A datasheet id from its file name: `ESP32 Datasheet v4.pdf` -> `esp32-datasheet-v4`."""
    return re.sub(r"[^a-z0-9]+", "-", pdf.stem.lower()).strip("-") or "datasheet"


@functools.cache
def _library(docs: tuple[str, ...] | None = None) -> Library:
    """The given datasheets, or every one indexed: datasheets.toml's and the user's own."""
    from pinout.search import Library
    from pinout.textrag import TextEmbedder
    from pinout.visual import VisualIndex

    index_dir = _home() / "index"
    if docs is None:
        docs = tuple(sorted(d.name for d in index_dir.glob("*") if (d / "visual.pt").exists()))
    if not docs:
        raise SystemExit(f"Nothing is indexed in {index_dir} yet; run `pinout index` first.")
    return Library(index_dir, list(docs), VisualIndex(LONGEST_EDGE), TextEmbedder())


def _keys() -> dict[str, str]:
    """API keys from the environment or .env. Either provider alone can plan and read pages."""
    keys = {
        "google": os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "",
        "groq": os.environ.get("GROQ_API_KEY", ""),
    }
    if not any(keys.values()):
        raise SystemExit(
            "Set GROQ_API_KEY or GEMINI_API_KEY in your environment, in .env here or in "
            f"{_home() / '.env'} (both have free tiers)."
        )
    return keys


ABSTAIN_REASONS = {
    "not_in_corpus": "the part is not in any indexed datasheet.",
    "not_printed": "its datasheet does not state this value.",
    "typical_only": "the datasheet prints only a typical value, which is no guaranteed limit.",
}


def ask(question: str) -> Answer:
    from pinout.agent import Deps, build_agent, build_reader, run_events
    from pinout.crop import cited_crop
    from pinout.models import PLANNER, VISION, chain

    keys = _keys()
    index_dir, cache = _home() / "index", _home() / "cache.sqlite"
    reader = build_reader(chain(VISION, cache, keys))
    agent = build_agent(chain(PLANNER, cache, keys))
    deps = Deps(library=_library(), index_dir=index_dir, reader=reader)

    async def run() -> dict[str, Any]:
        async for event in run_events(agent, question, deps, MAX_REQUESTS):
            if event["type"] == "step":
                print(f"  > {event['text']}", flush=True)
            elif event["type"] == "rejected":
                reason = event["text"].replace("\n", "\n    ")
                print(f"  ! the gate sent the answer back:\n    {reason}", flush=True)
            else:
                return event
        raise RuntimeError("the agent run ended without an answer")

    try:
        result = asyncio.run(run())
    except UsageLimitExceeded:
        raise SystemExit(
            f"Stopped after {MAX_REQUESTS} model requests without an answer every value of which "
            "is printed on a page it read. Try asking about one part and one value at a time."
        ) from None
    answer: Answer = result["answer"]
    print(f"\n{answer.answer}\n")
    if answer.abstain:
        print(f"  The datasheets do not answer this: {ABSTAIN_REASONS[answer.abstain]}\n")
    crops = _home() / "crops"
    crops.mkdir(parents=True, exist_ok=True)
    for claim in answer.claims:
        crop = crops / f"{claim.doc}-p{claim.page}-{claim.value:g}.png"
        crop.write_bytes(cited_crop(index_dir / claim.doc, claim.page, claim.value, claim.quote))
        column = f" [{claim.column}]" if claim.column else ""
        print(
            f'  {claim.value:g} {claim.unit}{column}  ({claim.doc} p.{claim.page})  "{claim.quote}"'
        )
        print(f"      {crop.as_posix()}")
    print(f"\n{result['requests']} model requests, pages read: {sorted(deps.read)}")
    return answer


def check(a: str, b: str, spec: str) -> None:
    """Compare two datasheets' parts on one spec, each value cited to its own datasheet."""
    indexed = {d.name for d in (_home() / "index").glob("*") if (d / "visual.pt").exists()}
    for doc in (a, b):
        if doc not in indexed:
            raise SystemExit(f"{doc!r} is not indexed; indexed: {', '.join(sorted(indexed))}")
    answer = ask(
        f"Compare the {spec} of the part in datasheet {a} and the part in datasheet {b}. "
        "Cite the value for each from its own datasheet."
    )
    print(f"\n{'Datasheet':<12} {spec}")
    for doc in (a, b):
        values = [
            f"{c.value:g} {c.unit}" + (f" ({c.column})" if c.column else "") + f", p.{c.page}"
            for c in answer.claims
            if c.doc == doc
        ]
        print(f"{doc:<12} {'; '.join(values) or 'not found'}")


def verify(doc: str, page: int, value: float, unit: str, column: str, quote: str) -> None:
    """Check one claim against the page it cites: is the value printed there, under the column
    and with the unit the claim gives? Exits 1 on a problem; saves the crop either way."""
    from pinout.crop import cited_crop
    from pinout.gate import numbers_on, readable
    from pinout.ingest import page_words
    from pinout.schema import Claim
    from pinout.verify import check as check_claim
    from pinout.verify import printed_column

    doc_dir = _home() / "index" / doc
    if not (doc_dir / "text.json").exists():
        raise SystemExit(f"{doc!r} is not indexed; run `pinout index` first.")
    texts = page_texts(doc_dir)
    if not 1 <= page <= len(texts):
        raise SystemExit(f"{doc} has pages 1 to {len(texts)}.")
    claim = Claim(value=value, unit=unit, doc=doc, page=page, quote=quote, column=column)  # type: ignore[arg-type]
    words = page_words(doc_dir, page)
    if not readable(texts[page - 1]):
        issues = []
        print(f"{doc} page {page} has no readable text layer; check the crop by eye.")
    elif abs(value) not in numbers_on(texts[page - 1]):
        issues = [f"{doc} page {page} does not print {value:g}."]
    else:
        issues = check_claim(claim, words)
    crops = _home() / "crops"
    crops.mkdir(parents=True, exist_ok=True)
    crop = crops / f"{doc}-p{page}-{value:g}.png"
    crop.write_bytes(cited_crop(doc_dir, page, value, quote))
    for issue in issues:
        print(f"  ! {issue}")
    if not issues and readable(texts[page - 1]):
        under = printed_column(claim, words)
        print(f"  ok: {doc} page {page} prints {value:g} {unit}".rstrip(), end="")
        print(f" under {under.title()}" if under else "")
    print(f"  {crop.as_posix()}")
    if issues:
        raise SystemExit(1)


def evaluate(
    step: str,
    system: str | None,
    split: str,
    limit: int | None,
    subset: int | None,
    model: str | None = None,
) -> None:
    from pinout import evaluate as ev

    if not (Path("eval") / f"{split}.jsonl").exists():
        raise SystemExit("pinout eval runs in a clone of the repository, which has eval/.")
    index_dir, cache = _home() / "index", _home() / "cache.sqlite"
    if step == "score":
        report = ev.score(index_dir, split)
        (ev.results_dir(split) / "summary.md").write_text(report, encoding="utf-8")
        print(report)
        return
    if step == "relabel":
        sheet = Path("docs") / "relabel.md"
        text = ev.relabel_sheet(ev.load_questions(split), split)
        sheet.write_text(text, encoding="utf-8")
        print(f"{sheet}: {text.count(chr(10) + '## ')} {split} questions to label blind")
        return

    from pinout.models import PLANNER, VISION, chain
    from pinout.textrag import TextIndex

    keys = _keys() if step == "run" else {}
    questions = ev.load_questions(split)[:limit]
    if subset:
        questions = ev.stratified_subset(questions, subset)
    # One model, for C's planner and every text-only system alike: a fallback would switch
    # models mid-run when the first hits its daily cap. The cap stops the run.
    model = model or PLANNER[0]
    text_model = chain((model,), cache, keys) if keys else None
    if system in ("D", "closed", "oracle"):
        assert text_model is not None
        if system == "D":
            answer = ev.system_d(split, text_model)
        elif system == "closed":
            answer = ev.closed_book(text_model)
        else:
            texts = {
                (sheet["id"], page): text
                for sheet in _datasheets()
                for page, text in enumerate(page_texts(index_dir / sheet["id"]), start=1)
            }
            answer = ev.oracle(texts, text_model)
        asyncio.run(ev.run_system(system, questions, answer, split, model))
        return
    library = _library(tuple(s["id"] for s in _datasheets()))
    if step == "retrieval":
        ev.retrieval(questions, library, TextIndex(library.texts), split)
    elif system == "A":
        assert text_model is not None
        answer = ev.system_a(TextIndex(library.texts), text_model)
        asyncio.run(ev.run_system("A", questions, answer, split, model))
    elif system == "B":
        answer = ev.system_b(library, index_dir, chain(VISION, cache, keys))
        asyncio.run(ev.run_system("B", questions, answer, split))
    else:
        assert text_model is not None
        reader = chain(VISION, cache, keys)
        answer = ev.system_c(library, index_dir, text_model, reader, MAX_REQUESTS)
        asyncio.run(ev.run_system("C", questions, answer, split, model))


def mcp() -> None:
    from pinout.mcp import build_server

    index_dir, cache = _home() / "index", _home() / "cache.sqlite"
    keys = {
        "google": os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "",
        "groq": os.environ.get("GROQ_API_KEY", ""),
    }

    async def ask(question: str) -> Answer:
        from pinout.agent import Deps, build_agent, build_reader, first_message
        from pinout.models import PLANNER, VISION, chain

        reader = build_reader(chain(VISION, cache, keys))
        deps = Deps(library=_library(), index_dir=index_dir, reader=reader)
        agent = build_agent(chain(PLANNER, cache, keys))
        limits = UsageLimits(request_limit=MAX_REQUESTS)
        result = await agent.run(first_message(question, deps), deps=deps, usage_limits=limits)
        return result.output

    build_server(_library, index_dir, ask if any(keys.values()) else None).run()


def web(port: int) -> None:
    import uvicorn

    from pinout.agent import Deps, build_agent, build_reader, run_events
    from pinout.models import PLANNER, VISION, chain
    from pinout.web import AskRequest, build_app

    index_dir, cache = _home() / "index", _home() / "cache.sqlite"

    def answer(body: AskRequest) -> AsyncIterator[dict[str, Any]]:
        keys = {"google": body.gemini_key, "groq": body.groq_key}
        reader = build_reader(chain(VISION, cache, keys))
        deps = Deps(library=_library(), index_dir=index_dir, reader=reader)
        agent = build_agent(chain(PLANNER, cache, keys))
        return run_events(agent, body.question, deps, MAX_REQUESTS)

    print(f"Pinout on http://127.0.0.1:{port}")
    uvicorn.run(build_app(_library, index_dir, answer), host="127.0.0.1", port=port)


def main() -> None:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")  # keep pinout's output to its own
    load_dotenv(".env")
    load_dotenv(_home() / ".env")
    parser = argparse.ArgumentParser(prog="pinout", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch", help="download the datasheets and check their hashes")
    index_parser = commands.add_parser("index", help="render pages and build the visual index")
    index_parser.add_argument(
        "folder", nargs="?", type=Path, help="a folder of your own PDFs (default: datasheets.toml)"
    )
    ask_parser = commands.add_parser("ask", help="answer a question with cited pages")
    ask_parser.add_argument("question")
    check_parser = commands.add_parser("check", help="compare two parts on one spec, cited")
    check_parser.add_argument("a", help="a datasheet id, such as drv8833")
    check_parser.add_argument("b", help="another datasheet id, such as a4988")
    check_parser.add_argument("spec", help='the spec, such as "maximum output current"')
    verify_parser = commands.add_parser(
        "verify", help="check a value, its column and unit against the page it cites"
    )
    verify_parser.add_argument("doc", help="datasheet id, such as esp32")
    verify_parser.add_argument("page", type=int)
    verify_parser.add_argument("value", type=float, help="the number as printed")
    verify_parser.add_argument("unit", nargs="?", default="", help="as printed, such as mA")
    verify_parser.add_argument("--column", choices=["min", "typ", "max"], default="")
    verify_parser.add_argument("--quote", default="", help="the row the value is in")
    commands.add_parser("mcp", help="serve search_pages and read_page over MCP (stdio)")
    web_parser = commands.add_parser("web", help="a local web app; visitors bring their own key")
    web_parser.add_argument("--port", type=int, default=8000)
    eval_parser = commands.add_parser("eval", help="DatasheetQA: retrieval, run a system, score")
    eval_parser.add_argument("step", choices=["retrieval", "run", "score", "relabel"])
    eval_parser.add_argument("system", nargs="?", choices=["A", "B", "C", "D", "closed", "oracle"])
    eval_parser.add_argument(
        "--split",
        choices=["dev", "dev-casual", "test", "test2"],
        default="dev",
        help="dev for tuning, test held out",
    )
    eval_parser.add_argument("--limit", type=int, help="only the first N questions")
    eval_parser.add_argument(
        "--subset", type=int, help="N questions stratified by type, fixed seed (C runs on 12)"
    )
    eval_parser.add_argument(
        "--model", help="the text model for every system and C's planner (gpt-oss-120b)"
    )
    args = parser.parse_args()
    if args.command == "fetch":
        fetch()
    elif args.command == "index":
        index(args.folder)
    elif args.command == "mcp":
        mcp()
    elif args.command == "web":
        web(args.port)
    elif args.command == "eval":
        if args.step == "run" and not args.system:
            parser.error("eval run needs a system: A, B, C, D, closed or oracle")
        evaluate(args.step, args.system, args.split, args.limit, args.subset, args.model)
    elif args.command == "check":
        check(args.a, args.b, args.spec)
    elif args.command == "verify":
        verify(args.doc, args.page, args.value, args.unit, args.column, args.quote)
    else:
        ask(args.question)
