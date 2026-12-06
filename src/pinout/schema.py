"""Typed values that pass between the tools, the agent and the CLI."""

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import ToolOutput

Column = Literal["min", "typ", "max", ""]
# Why the datasheets cannot answer: the part is not among them, they never state the value, or
# they print only a typical value where the question needs a guaranteed limit.
Abstain = Literal["not_in_corpus", "not_printed", "typical_only"]


class PageHit(BaseModel):
    doc: str
    page: int = Field(description="1-based page number")
    score: float
    rows: str = Field(
        description="The page's text lines that match the query, a number under a Min, Typ or "
        "Max heading tagged as in 40[typ]; empty for a page without a readable text layer"
    )


class Reading(BaseModel):
    """One value read off a page image by the vision model."""

    found: bool = Field(description="False if the page does not state the value asked for")
    value: float | None = Field(default=None, description="The number exactly as printed")
    unit: str | None = None
    conditions: str | None = Field(
        default=None, description="Test conditions printed with the value, e.g. VDD = 3.3 V"
    )
    source: str | None = Field(
        default=None, description="Name or number of the table or figure the value is in"
    )


class Claim(BaseModel):
    value: float = Field(description="The number exactly as printed on the page")
    unit: str
    doc: str = Field(description="Datasheet id, as returned by search_pages")
    page: int = Field(description="1-based page number the value is printed on")
    quote: str = Field(description="The row or sentence the value comes from")
    column: Column = Field(
        default="", description="min, typ or max if the value is printed under that heading"
    )


class Answer(BaseModel):
    answer: str = Field(description="A direct answer to the question, in one or two sentences")
    claims: list[Claim] = Field(
        description="Every datasheet value the answer relies on, each with its page"
    )
    abstain: Abstain | None = Field(
        default=None, description="Set only when the datasheets do not answer the question"
    )


# gpt-oss on Groq sometimes calls the answer tool `result` instead of `final_result`. Groq then
# rejects every later request whose history holds that call, so the run cannot recover; taking
# the answer under either name avoids the bad call.
ANSWER_OUTPUT: list[ToolOutput[Answer]] = [
    ToolOutput(Answer, name="final_result"),
    ToolOutput(Answer, name="result"),
]
