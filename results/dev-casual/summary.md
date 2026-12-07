DatasheetQA dev-casual: 42 answerable questions; counts in brackets.

Page recall@5, with a 95% bootstrap interval over questions for All:

| Retriever | Text (13) | Table (21) | Diagram (8) | Two-doc (8) | No text layer (5) | All (42) | All, 95% CI |
|---|---|---|---|---|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | 0.58 | 0.48 | 0.38 | 0.31 | 0.70 | 0.49 | [0.35, 0.63] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | 0.54 | 0.38 | 0.38 | 0.50 | 0.30 | 0.43 | [0.29, 0.57] |
| A: bge-small text chunks | 0.73 | 0.29 | 0.38 | 0.31 | 0.10 | 0.44 | [0.30, 0.58] |
| BM25 alone | 0.69 | 0.60 | 0.50 | 0.56 | 0.80 | 0.61 | [0.46, 0.74] |
| colSmol alone | 0.69 | 0.38 | 0.00 | 0.50 | 0.30 | 0.40 | [0.27, 0.55] |
| B, C: Pinout hybrid | 0.65 | 0.52 | 0.50 | 0.44 | 0.60 | 0.56 | [0.42, 0.69] |

B, C: Pinout hybrid minus each other retriever, paired over the same questions:

| Retriever | Difference in recall@5 | 95% CI |
|---|---|---|
| D: datasheet-rag (Docling chunks, BM25 + bge, RRF) | +0.07 | [-0.02, +0.18] |
| Pinout 0.1.1 hybrid (colSmol + BM25) | +0.13 | [+0.00, +0.27] |
| A: bge-small text chunks | +0.12 | [-0.01, +0.25] |
| BM25 alone | -0.05 | [-0.17, +0.07] |
| colSmol alone | +0.15 | [-0.01, +0.33] |
