# Demo transcript

A live run on 26 Nov 2026 on free Groq models. qwen3.8-27b did both the planning and the page reading: gpt-oss-120b is first in the planner chain, but its requests failed and the fallback chain moved on (the cause was not logged; its daily token cap is the likely one). 16 model requests over 7 min 52 s, most of it spent waiting on the 8000-tokens-a-minute limit. A rerun replays from the cache in 26 s with no API call.

```
$ pinout ask "Can I drive a 1.2 A motor straight from an ESP32 GPIO pin?"
  > search_pages({"query":"ESP32 GPIO pin maximum output current spec"})
  > search_pages({"query":"ESP32 GPIO output current 40 mA absolute maximum"})
  > search_pages({"query":"GPIO pin source sink current per pin"})
  > read_page({"doc":"esp32","page":51,"question":"What is the per-pin GPIO output current limit? What is the cumulative IO output current limit? List the absolute maximum rating values for output current."})
  > search_pages({"query":"maximum current per GPIO pin source sink operating characteristics"})
  > read_page({"doc":"esp32","page":52,"question":"What are the high-level source current (IOH) and low-level sink current (IOL) values per GPIO pin? List them exactly as printed."})
  > read_page({"doc":"esp32","page":51,"question":"State the absolute maximum rating row: \"Cumulative IO output current\" max value and unit, and any per-pin current limit listed."})
  > read_page({"doc":"a4988","page":1,"question":"What is the A4988 part number, its maximum continuous output current per output, and whether it can accept a microcontroller logic-level enable/enable pin?"})
  > read_page({"doc":"a4988","page":1,"question":"What type of device is this and what is its maximum output current per output?"})
  > search_pages({"query":"A4988 motor driver maximum output current continuous"})
  > compute({"expr":"1.2 A > 40 mA"})
  > read_page({"doc":"a4988","page":2,"question":"What is the absolute maximum output current rating (IOUT) listed? State the value and unit exactly."})

No. An ESP32 GPIO can safely source/sink only about 40 mA per pin (with ~1200 mA total across all IOs), but your motor needs 1.2 A — roughly 30x too much — which would damage the pin. Use a motor driver (e.g., the A4988, rated up to ±2 A output) and drive its control inputs from the GPIO instead of the motor.
  40 mA  (esp32 p.52)  "High-level source current (VDD1 = 3.3 V, VOH >= 2.64 V, output drive strength set to the maximum) VDD3P3_CPU power domain 1,2 — 40 — mA"
  1200 mA  (esp32 p.51)  "Ioutput1 Cumulative IO output current — 1200 mA"
  2 A  (a4988 p.2)  "ABSOLUTE MAXIMUM RATINGS: Output Current IOUT ±2 A"

16 model requests, pages read: [('a4988', 1), ('a4988', 2), ('esp32', 51), ('esp32', 52)]
```
