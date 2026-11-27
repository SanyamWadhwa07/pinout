# Every figure in results/<split>/summary.md, rebuilt from the raw answers there.
eval:
	uv run pinout eval score --split dev
	uv run pinout eval score --split test

.PHONY: eval
