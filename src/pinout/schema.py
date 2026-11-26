"""Typed values that pass between the tools, the agent and the CLI."""

from pydantic import BaseModel, Field


class PageHit(BaseModel):
    doc: str
    page: int = Field(description="1-based page number")
    score: float
    snippet: str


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


class Answer(BaseModel):
    answer: str = Field(description="A direct answer to the question, in one or two sentences")
    claims: list[Claim] = Field(
        description="Every datasheet value the answer relies on, each with its page"
    )
