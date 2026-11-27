# Demo video script (60 seconds)

Record at 1920x1080 with the browser at 125% zoom. Run each question once before recording, so
the answers replay from the cache and nothing waits on a free-tier rate limit.

**Before recording**

```
uv run pinout web                 # tab 1: http://127.0.0.1:8000, Groq key filled in
uv run pinout eval run A          # so results/dev/A.jsonl has the text-RAG answer to m01
```

| Time | Screen | Voice-over |
|---|---|---|
| 0:00-0:06 | Title card: "Pinout". Below it: "Ask a datasheet question. Get the number and the page." | "Datasheets hide their numbers in tables and diagrams." |
| 0:06-0:12 | The datasheet folder: ESP32, DRV8833 and nine more PDFs. | "Pinout searches the page images of eleven datasheets, not just their text." |
| 0:12-0:20 | The web app. Type: "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?" Click Ask. | "Can I drive a 1.2 amp motor straight from an ESP32 pin?" |
| 0:20-0:35 | The steps appear one by one: search_pages, read_page on esp32 pages 51 and 52, compute, then the red line where the gate sends the answer back for an unread page. | "It searches, reads the pages as images, and does the unit math in code. Here it cited a page it had not read, so the answer was sent back." |
| 0:35-0:45 | Zoom on the claim: 40 mA, esp32 page 52, beside its crop with 40 boxed in the high-level source current row. Click it: the whole page. | "Every number comes with the rows it is printed in, cut from the page. If the page doesn't print it, the answer is rejected." |
| 0:45-0:53 | Split screen: on the right, text RAG's answer to the same question from results/dev/A.jsonl. | "Plain text RAG, on the same question." (Say what it got wrong, or that it got it right too. Do not script this before the run.) |
| 0:53-0:60 | The page recall table from the README, then the repo URL. | "Free models, a laptop CPU, and every result reproducible with make eval." |

**Notes**

- Show only numbers from `results/dev/summary.md`. If text RAG answers the demo question
  correctly, cut the split screen and show the recall table for longer instead.
- Type the API key before the recording starts; on screen the field shows only dots.
