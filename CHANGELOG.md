# Changelog

All notable changes to Pinout are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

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
- One-line install: `uv tool install git+https://github.com/SanyamWadhwa07/pinout && pinout
  index`. Pinout keeps its data in `~/.pinout` (or `PINOUT_HOME`), so it runs from any folder,
  and `pinout index` downloads any datasheet it is missing. On Linux, torch comes from
  PyTorch's CPU index instead of the CUDA build.
- `pinout eval run C --subset 12`: a fixed 12-question subset, stratified by question type,
  for the system that costs the most tokens. A run stops at a daily rate limit and resumes
  where it stopped.
