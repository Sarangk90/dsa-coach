"""Tool registry for DSA Coach agent.

Provides a decorator-based registry system for agent tools
and utilities for converting to LLM-compatible tool schemas.
"""

import inspect
import types
import typing
from collections.abc import Callable
from functools import wraps
from typing import Any, get_type_hints

from pydantic import BaseModel, Field, ValidationError

# Global registry of all tools
_TOOL_REGISTRY: dict[str, "RegisteredTool"] = {}


def _inline_json_schema_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Inline Pydantic ``$defs`` so Anthropic & OpenAI tool schemas stay self-contained."""
    defs = schema.get("$defs")
    if not isinstance(defs, dict):
        return schema

    def _resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node and isinstance(node["$ref"], str):
                ref = node["$ref"]
                if ref.startswith("#/$defs/"):
                    key = ref[len("#/$defs/") :]
                    if key in defs:
                        merged = dict(_resolve(defs[key]))
                        for k, v in node.items():
                            if k != "$ref":
                                merged[k] = _resolve(v)
                        return merged
            return {k: _resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [_resolve(item) for item in node]
        return node

    resolved = _resolve(schema)
    return resolved if isinstance(resolved, dict) else schema


def _unwrap_optional(param_type: Any) -> Any:
    """Reduce ``X | None`` / ``Optional[X]`` to ``X`` for schema purposes.

    A bare identity check (``param_type is int``) never matches a union, so
    without this an optional int param falls through to the "string"
    default - the model then sends a quoted number, and any int comparison
    in the tool body blows up (e.g. ``'<' not supported between instances of
    'str' and 'int'``). "Optional" here means "may be omitted from the tool
    call", not "may be null", so unwrapping to the inner type is correct.
    """
    origin = typing.get_origin(param_type)
    if origin is types.UnionType or origin is typing.Union:
        args = [a for a in typing.get_args(param_type) if a is not type(None)]
        if len(args) == 1:
            return args[0]
    return param_type


class ToolResult(BaseModel):
    """Standard result from a tool execution."""

    success: bool = True
    data: Any = None
    message: str | None = None
    error: str | None = None


class RegisteredTool(BaseModel):
    """Metadata about a registered tool."""

    model_config = {"arbitrary_types_allowed": True}

    name: str
    description: str
    category: str
    func: Callable = Field(exclude=True)
    parameters_schema: dict = Field(default_factory=dict)
    args_schema: type[BaseModel] | None = Field(default=None, exclude=True)


def _extract_param_descriptions(doc: str | None) -> dict[str, str]:
    """Extract `:param name: description` entries from a Sphinx-style docstring."""
    if not doc:
        return {}
    descriptions: dict[str, str] = {}
    current_param: str | None = None
    for raw_line in doc.splitlines():
        line = raw_line.strip()
        if line.startswith(":param "):
            rest = line[len(":param ") :]
            if ":" in rest:
                name, desc = rest.split(":", 1)
                current_param = name.strip()
                descriptions[current_param] = desc.strip()
                continue
        elif line.startswith(":"):
            current_param = None
        elif current_param and line:
            descriptions[current_param] = (
                f"{descriptions[current_param]} {line}".strip()
            )
        elif not line:
            current_param = None
    return descriptions


def tool(
    name: str | None = None,
    description: str | None = None,
    category: str = "general",
    args_schema: type[BaseModel] | None = None,
) -> Callable:
    """
    Decorator to register a function as an agent tool.

    Supports both flat primitive type hints and nested Pydantic ``args_schema``
    models (with automatic JSON Schema generation and runtime validation).
    """

    def decorator(func: Callable) -> Callable:
        tool_name = name or func.__name__
        tool_description = description or func.__doc__ or f"Tool: {tool_name}"

        if args_schema is not None:
            parameters_schema = _inline_json_schema_refs(
                args_schema.model_json_schema()
            )
        else:
            # Build parameter schema from type hints
            hints = get_type_hints(func) if hasattr(func, "__annotations__") else {}
            sig = inspect.signature(func)
            param_docs = _extract_param_descriptions(func.__doc__)

            properties = {}
            required = []

            for param_name, param in sig.parameters.items():
                # Skip runtime-injected context parameters (not LLM-supplied arguments).
                if param_name in (
                    "self",
                    "db",
                    "ctx",
                    "user_id",
                    "session_id",
                    "allow_browser",
                    "solutions_dir",
                    "blind_mode",
                    "turn_id",
                    "turn_started_at",
                ):
                    continue

                param_type = _unwrap_optional(hints.get(param_name, str))

                # Map Python types to JSON schema types
                prop: dict[str, Any] = {}
                if typing.get_origin(param_type) is typing.Literal:
                    literal_vals = list(typing.get_args(param_type))
                    prop["type"] = "string"
                    if literal_vals:
                        first = literal_vals[0]
                        if isinstance(first, bool):
                            prop["type"] = "boolean"
                        elif isinstance(first, int):
                            prop["type"] = "integer"
                        elif isinstance(first, float):
                            prop["type"] = "number"
                        prop["enum"] = literal_vals
                elif isinstance(param_type, type) and issubclass(param_type, BaseModel):
                    prop = _inline_json_schema_refs(param_type.model_json_schema())
                else:
                    json_type = "string"
                    if param_type is int:
                        json_type = "integer"
                    elif param_type is float:
                        json_type = "number"
                    elif param_type is bool:
                        json_type = "boolean"
                    elif param_type is list or typing.get_origin(param_type) is list:
                        json_type = "array"
                    elif param_type is dict or typing.get_origin(param_type) is dict:
                        json_type = "object"
                    prop["type"] = json_type

                if param_name in param_docs and param_docs[param_name]:
                    prop["description"] = param_docs[param_name]

                properties[param_name] = prop

                # Check if parameter is required (no default value)
                if param.default == inspect.Parameter.empty:
                    required.append(param_name)

            parameters_schema = {
                "type": "object",
                "properties": properties,
                "required": required,
            }

        # Register the tool
        registered = RegisteredTool(
            name=tool_name,
            description=tool_description.strip(),
            category=category,
            func=func,
            parameters_schema=parameters_schema,
            args_schema=args_schema,
        )
        _TOOL_REGISTRY[tool_name] = registered

        @wraps(func)
        async def wrapper(*args, **kwargs):
            return await func(*args, **kwargs)

        wrapper._tool_info = registered  # type: ignore[attr-defined]
        return wrapper

    return decorator


class ToolRegistry:
    """Registry for managing and executing agent tools."""

    def __init__(self):
        self._tools = _TOOL_REGISTRY

    def get_tool(self, name: str) -> RegisteredTool | None:
        """Get a tool by name."""
        return self._tools.get(name)

    def list_tools(
        self,
        category: str | None = None,
    ) -> list[RegisteredTool]:
        """List all registered tools, optionally filtered by category.

        Args:
            category: Filter by category if provided
        """
        tools = list(self._tools.values())
        if category:
            tools = [t for t in tools if t.category == category]
        return tools

    def list_consolidated_tools(self) -> list[RegisteredTool]:
        """List only the 13 consolidated workflow-level tools."""
        return self.list_tools(category="consolidated")

    def list_categories(self) -> list[str]:
        """Get all unique tool categories."""
        return list({t.category for t in self._tools.values()})

    async def execute(self, name: str, **kwargs) -> ToolResult:
        """Execute a tool by name with given arguments."""
        tool = self.get_tool(name)
        if not tool:
            return ToolResult(
                success=False,
                error=f"Tool '{name}' not found",
            )

        try:
            # Validate LLM arguments against args_schema when declared.
            if tool.args_schema is not None:
                context_keys = {
                    "db",
                    "ctx",
                    "user_id",
                    "session_id",
                    "allow_browser",
                    "solutions_dir",
                    "blind_mode",
                    "turn_id",
                    "turn_started_at",
                }
                llm_args = {k: v for k, v in kwargs.items() if k not in context_keys}
                try:
                    validated = tool.args_schema.model_validate(llm_args)
                except ValidationError as ve:
                    return ToolResult(
                        success=False,
                        error=f"Invalid arguments for '{name}': {ve}",
                    )
                kwargs = {
                    **{k: v for k, v in kwargs.items() if k in context_keys},
                    **validated.model_dump(by_alias=True),
                }

            # Filter kwargs to only include parameters the function accepts
            sig = inspect.signature(tool.func)
            valid_params = set(sig.parameters.keys())
            filtered_kwargs = {k: v for k, v in kwargs.items() if k in valid_params}

            result = await tool.func(**filtered_kwargs)
            if isinstance(result, ToolResult):
                return result
            return ToolResult(success=True, data=result)
        except Exception as e:
            return ToolResult(
                success=False,
                error=f"Tool execution failed: {str(e)}",
            )

    def to_anthropic_tools(
        self,
        consolidated_only: bool = False,
    ) -> list[dict]:
        """Convert registered tools to Anthropic tool format.

        Args:
            consolidated_only: If True, only include consolidated tools
        """
        tools = []
        for registered in self._tools.values():
            if consolidated_only and registered.category != "consolidated":
                continue
            tools.append(
                {
                    "name": registered.name,
                    "description": registered.description,
                    "input_schema": registered.parameters_schema,
                }
            )
        return tools

    def to_openai_tools(
        self,
        consolidated_only: bool = False,
    ) -> list[dict]:
        """Convert registered tools to OpenAI function calling format.

        Args:
            consolidated_only: If True, only include consolidated tools
        """
        tools = []
        for registered in self._tools.values():
            if consolidated_only and registered.category != "consolidated":
                continue
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": registered.name,
                        "description": registered.description,
                        "parameters": registered.parameters_schema,
                    },
                }
            )
        return tools
