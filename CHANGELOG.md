# Changelog

All notable changes to Pinout are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.1] - 2026-11-27

### Added

- One-line install: `uv tool install git+https://github.com/SanyamWadhwa07/pinout && pinout
  index`. Pinout keeps its data in `~/.pinout` (or `PINOUT_HOME`), so it runs from any folder,
  and `pinout index` downloads any datasheet it is missing. On Linux, torch comes from
  PyTorch's CPU index instead of the CUDA build.
- DatasheetQA gets a held-out test split: 41 answerable questions from linked forum threads and
  22 the datasheets cannot answer, frozen by its SHA-256 before any tuning. The first 42
  questions become the dev split; `pinout eval` takes `--split`, and `pinout eval relabel`
  writes a sheet of 30 questions for a blind second labelling.
- Page recall comes with 95% bootstrap intervals, and each retriever's paired difference from
  Pinout's.
- `bench/baseline_d.py`: the datasheet-rag pipeline (Docling chunks, BM25 and bge-small, RRF)
  as a baseline.

### Changed

- BM25 sees each datasheet's id in front of every page, and part numbers' letter and digit
  runs, so `74HC595` matches `SN74HC595`. Dev page recall@5 rose from 0.71 to 0.75.
- The web app shows each crop full width under its value.

### Fixed

- The gate counted digits inside names (the 32 in ESP32) and accepted a value printed anywhere
  on the page. It now takes only standalone numbers, reads `.004` and `100,000`, and needs the
  value in a row that shares at least two words with the claim's quote.
- Asking the reader the same thing about the same page again costs no request, and `pinout ask`
  reports the 30-request cap in one line instead of a traceback.
- The web app answers only to localhost and to JSON, loads the index at startup instead of on
  the first request, and closes its cache connections.
- A crop's edge no longer cuts through a line of text.
- `pinout index <folder>` refuses PDFs whose ids would clash instead of skipping one, and
  `pinout eval` outside a checkout says it needs one.

## [0.1.0] - 2026-11-26

### Added

- `pinout ask`: an agent that searches datasheet pages, reads them as images, does unit math
  with pint, and answers with every value cited to the page it is printed on. An output
  validator rejects a claim whose page was not read in the run or does not print its value.
- Hybrid page search: colSmol-256M late interaction over page images and BM25 over the text
  layer, fused by reciprocal rank. BM25 abstains on pages without a readable text layer.
- Free models with fallback and a SQLite cache in front of every call. A Groq key alone is
  enough: gpt-oss-120b plans and qwen3.8-27b reads the pages.
- `pinout mcp`: `search_pages` and `read_page` for coding agents, with no API key needed.
- `pinout web`: a local one-page app where each visitor brings their own key.
- DatasheetQA: 42 questions over 11 datasheets, each answer checked against the PDF, and
  `pinout eval` to run systems A (text RAG), B (one pass over page images) and C (Pinout).
- `pinout fetch` downloads the datasheets from their vendors and checks their SHA-256.
- Cited crops: each claim comes with the rows of its page that print the value, the value
  boxed, found through the word boxes of the text layer with no model call. `pinout ask`
  saves them under `data/crops/`, `pinout web` shows them inline, and `pinout mcp` serves
  them through a `cite` tool.
- `pinout ask` and `pinout web` show each tool call and each time the gate sends the answer
  back as it happens; the web app streams them as newline-delimited JSON.
- `pinout index <folder>` indexes your own PDFs, with time left shown as it goes, and resumes
  at the next page after a stop.
- `pinout eval run C --subset 12`: a fixed 12-question subset, stratified by question type,
  for the system that costs the most tokens. A run stops at a daily rate limit and resumes
  where it stopped.
