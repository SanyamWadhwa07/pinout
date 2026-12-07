DatasheetQA test2: 40 answerable questions; counts in brackets.

Page recall@5, with a 95% bootstrap interval over questions for All:

| Retriever | Text (12) | Table (26) | Diagram (2) | Two-doc (6) | No text layer (3) | All (40) | All, 95% CI |
|---|---|---|---|---|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | 0.67 | 0.54 | 0.00 | 0.50 | 1.00 | 0.55 | [0.40, 0.70] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | 0.67 | 0.50 | 1.00 | 0.50 | 0.67 | 0.57 | [0.42, 0.72] |
| A: bge-small text chunks | 0.54 | 0.40 | 0.50 | 0.33 | 0.00 | 0.45 | [0.30, 0.60] |
| BM25 alone | 0.75 | 0.56 | 0.50 | 0.42 | 0.33 | 0.61 | [0.46, 0.75] |
| colSmol alone | 0.50 | 0.48 | 0.50 | 0.25 | 0.67 | 0.49 | [0.34, 0.64] |
| B, C: Pinout hybrid | 0.71 | 0.71 | 0.50 | 0.50 | 0.67 | 0.70 | [0.56, 0.82] |

B, C: Pinout hybrid minus each other retriever, paired over the same questions:

| Retriever | Difference in recall@5 | 95% CI |
|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | +0.15 | [+0.00, +0.30] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | +0.12 | [-0.04, +0.29] |
| A: bge-small text chunks | +0.25 | [+0.11, +0.40] |
| BM25 alone | +0.09 | [-0.06, +0.24] |
| colSmol alone | +0.21 | [+0.03, +0.39] |
