"""Structured Generative UI tool: ``show_visual_trace``.

Emits a strictly validated JSON trace specification that the browser studio renders
deterministically as a step-scrubbable Array, 2D Grid/DP, Graph/Tree, or Linked List
visualization inside the collapsible Right Workbench Drawer.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .registry import ToolResult, tool


class GraphNode(BaseModel):
    id: str = Field(..., min_length=1, max_length=40)
    label: str = Field(..., min_length=1, max_length=40)
    status: Literal["default", "active", "visited", "queued", "target"] = "default"


class GraphEdge(BaseModel):
    source: str = Field(..., alias="from", min_length=1, max_length=40)
    target: str = Field(..., alias="to", min_length=1, max_length=40)
    weight: str | int | float | None = None
    directed: bool = True
    highlighted: bool = False

    model_config = {"populate_by_name": True}


class LinkedListNode(BaseModel):
    id: str = Field(..., min_length=1, max_length=40)
    value: str | int | float
    status: Literal["default", "active", "visited"] = "default"
    next_id: str | None = None


class TraceStep(BaseModel):
    """Single scrubbable step in a visual algorithm trace."""

    label: str = Field(..., min_length=1, max_length=160)
    explanation: str = Field(..., min_length=1, max_length=600)
    prediction_prompt: str | None = Field(
        default=None,
        max_length=240,
        description="Optional Socratic prompt shown before revealing this step in Predict mode.",
    )
    state: dict[str, Any] = Field(
        default_factory=dict,
        description="Key-value variable state strip (e.g. {'left': 0, 'right': 3, 'best': 4}).",
    )

    # Array / Sliding Window / Two Pointers / Binary Search fields
    values: list[str | int | float] | None = None
    pointers: dict[str, int] = Field(default_factory=dict)
    window: list[int] | None = Field(
        default=None,
        description="Optional inclusive [left, right] active window indices.",
    )
    highlights: list[int] = Field(default_factory=list)

    # 2D Grid / DP Table fields
    rows: list[list[str | int | float]] | None = None
    active_cells: list[list[int]] = Field(default_factory=list)
    dependency_cells: list[list[int]] = Field(default_factory=list)

    # Graph / Tree fields
    nodes: list[GraphNode | LinkedListNode] | None = None
    edges: list[GraphEdge] = Field(default_factory=list)
    frontier: list[str] = Field(default_factory=list)
    frontier_label: str = "Queue"


class VisualTraceInput(BaseModel):
    """Validated input schema for ``show_visual_trace``."""

    kind: Literal["array", "grid", "graph", "linked_list"] = Field(
        ..., description="Visualizer type: array, grid, graph, or linked_list."
    )
    title: str = Field(..., min_length=1, max_length=140)
    subtitle: str | None = Field(default=None, max_length=200)
    steps: list[TraceStep] = Field(..., min_length=1, max_length=20)

    @model_validator(mode="after")
    def _validate_kind_payloads(self) -> VisualTraceInput:
        if self.kind == "array" and not any(s.values is not None for s in self.steps):
            raise ValueError("kind='array' requires at least one step with `values`.")
        if self.kind == "grid" and not any(s.rows is not None for s in self.steps):
            raise ValueError("kind='grid' requires at least one step with `rows`.")
        if self.kind in ("graph", "linked_list") and not any(
            s.nodes is not None for s in self.steps
        ):
            raise ValueError(
                f"kind='{self.kind}' requires at least one step with `nodes`."
            )
        return self


@tool(
    name="show_visual_trace",
    description=(
        "Render an interactive step-by-step algorithm visualization in the learner's "
        "Workbench Trace drawer. Use for sliding windows, two pointers, binary search, "
        "DP tables/grids, BFS/DFS/topo-sort graphs, or linked-list pointer manipulation."
    ),
    category="consolidated",
    args_schema=VisualTraceInput,
)
async def show_visual_trace(
    kind: Literal["array", "grid", "graph", "linked_list"],
    title: str,
    steps: list[dict[str, Any]],
    subtitle: str | None = None,
) -> ToolResult:
    """Validate and emit a structured visual trace payload."""
    payload = VisualTraceInput.model_validate(
        {"kind": kind, "title": title, "subtitle": subtitle, "steps": steps}
    )
    return ToolResult(
        success=True,
        data=payload.model_dump(by_alias=True),
        message=f"Visual trace '{title}' ({kind}, {len(steps)} steps) ready in Trace drawer.",
    )
