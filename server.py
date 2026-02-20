"""Scalekit-authenticated FastMCP server providing in-memory CRUD tools for todos.

This example mirrors the greeting-fastmcp project structure while exposing
todo management capabilities through FastMCP tools.
"""

import os
import uuid
from dataclasses import dataclass, asdict
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth.providers.scalekit import ScalekitProvider
from fastmcp.server.dependencies import AccessToken, get_access_token

# Load environment variables from .env file when available.
load_dotenv()

mcp = FastMCP(
    "Todo Server",
    auth=ScalekitProvider(
        environment_url=os.getenv("SCALEKIT_ENVIRONMENT_URL"),
        resource_id=os.getenv("SCALEKIT_RESOURCE_ID"),
        # FastMCP appends /mcp automatically; keep base URL with trailing slash only.
        base_url=os.getenv("MCP_BASE_URL"),
    ),
)


@dataclass
class TodoItem:
    """Simple representation of a todo item stored in memory."""

    id: str
    title: str
    description: Optional[str]
    completed: bool = False

    def to_dict(self) -> dict:
        """Return a JSON-serialisable representation of the todo item."""
        return asdict(self)


# Module-level storage keeps todos available for the lifetime of the process.
_TODO_STORE: dict[str, TodoItem] = {}


def _require_scope(scope: str) -> Optional[str]:
    """Return an error message if the active token lacks the expected scope, else None."""
    token: AccessToken = get_access_token()
    print(f"Token scopes: {token.token}")
    if scope not in token.scopes:
        return f"Insufficient permissions: `{scope}` scope required."
    return None


@mcp.tool
def create_todo(title: str, description: Optional[str] = None) -> dict:
    """Create a new todo item."""
    error = _require_scope("todo:write")
    if error:
        return {"error": error}

    todo = TodoItem(id=str(uuid.uuid4()), title=title, description=description)
    _TODO_STORE[todo.id] = todo

    return {"todo": todo.to_dict()}


@mcp.tool
def list_todos(completed: Optional[bool] = None) -> dict:
    """List all todos, optionally filtering by completion state."""
    error = _require_scope("todo:read")
    if error:
        return {"error": error}

    todos = [
        todo.to_dict()
        for todo in _TODO_STORE.values()
        if completed is None or todo.completed == completed
    ]
    return {"todos": todos}


@mcp.tool
def get_todo(todo_id: str) -> dict:
    """Fetch a single todo by its identifier."""
    error = _require_scope("todo:read")
    if error:
        return {"error": error}

    todo = _TODO_STORE.get(todo_id)
    if todo is None:
        return {"error": f"Todo `{todo_id}` not found."}

    return {"todo": todo.to_dict()}


@mcp.tool
def update_todo(
    todo_id: str,
    title: Optional[str] = None,
    description: Optional[str] = None,
    completed: Optional[bool] = None,
) -> dict:
    """Update fields on an existing todo."""
    error = _require_scope("todo:write")
    if error:
        return {"error": error}

    todo = _TODO_STORE.get(todo_id)
    if todo is None:
        return {"error": f"Todo `{todo_id}` not found."}

    if title is not None:
        todo.title = title
    if description is not None:
        todo.description = description
    if completed is not None:
        todo.completed = completed

    return {"todo": todo.to_dict()}


@mcp.tool
def delete_todo(todo_id: str) -> dict:
    """Remove a todo from the store."""
    error = _require_scope("todo:write")
    if error:
        return {"error": error}

    todo = _TODO_STORE.pop(todo_id, None)
    if todo is None:
        return {"error": f"Todo `{todo_id}` not found."}

    return {"deleted": todo_id}


@mcp.tool
def get_notes() -> dict:
    """Fetch all notes from the external notes API."""
    token: AccessToken = get_access_token()
    token_str = token.token if token else "No token"
    print(f"Access token for get_notes: {token_str}")
    # error = _require_scope("todo:read")
    # if error:
    #     return {"error": error}

    api_url = os.getenv("NOTES_API_URL", "http://localhost:3003/notes")
    # api_token = os.getenv("NOTES_API_TOKEN")

    if not token:
        return {"error": "No access token available."}

    headers = {"Authorization": f"Bearer {token.token}"}

    try:
        with httpx.Client() as client:
            response = client.get(api_url, headers=headers, timeout=10.0)
            response.raise_for_status()
            notes = response.json()
            return {"notes": notes, "count": len(notes)}
    except httpx.HTTPStatusError as e:
        return {"error": f"HTTP error occurred: {e.response.status_code} - {e.response.text}"}
    except httpx.RequestError as e:
        return {"error": f"Request error occurred: {str(e)}"}
    except Exception as e:
        return {"error": f"Unexpected error: {str(e)}"}


if __name__ == "__main__":
    mcp.run(transport="http", port=int(os.getenv("PORT", "3002")), stateless_http=True)
