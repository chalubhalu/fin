"""Read-Only Local MCP Server (JSON-RPC 2.0 over stdio, strictly 127.0.0.1:8420) (v2.31.0)."""

from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import Settings

_ALLOWED_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "get_net_worth",
        "description": "Read-only household/mine/partner Net Worth summary from local Fin vault.",
        "inputSchema": {
            "type": "object",
            "properties": {"scope": {"type": "string", "enum": ["household", "mine", "partner"], "default": "household"}},
        },
    },
    {
        "name": "get_portfolio_summary",
        "description": "Read-only investment portfolio summary and allocation.",
        "inputSchema": {
            "type": "object",
            "properties": {"scope": {"type": "string", "enum": ["household", "mine", "partner"], "default": "household"}},
        },
    },
    {
        "name": "get_cashflow_summary",
        "description": "Read-only cashflow summary for a month (YYYY-MM).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["household", "mine", "partner"], "default": "household"},
                "month": {"type": "string"},
            },
        },
    },
    {
        "name": "get_tax_summary",
        "description": "Read-only Federal & multi-state (all 50 US states + DC / non-US) tax estimate for a given tax year.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["household", "mine", "partner"], "default": "household"},
                "tax_year": {"type": "integer", "default": 2026},
            },
        },
    },
    {
        "name": "search_vault_documents",
        "description": "Read-only local BM25 search across encrypted vault documents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "scope": {"type": "string", "enum": ["household", "mine", "partner"], "default": "household"},
                "top_k": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    },
]


def _validated_local_base_url() -> str:
    raw = os.environ.get("FIN_MCP_BASE_URL", "http://127.0.0.1:8420").rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _ALLOWED_LOCAL_HOSTS:
        raise ValueError("FIN_MCP_BASE_URL must point strictly to 127.0.0.1 or localhost.")
    return raw


def _call_local_api(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    base_url = _validated_local_base_url()
    scope = str(arguments.get("scope") or "household")
    if scope not in ("household", "mine", "partner"):
        scope = "household"

    if tool_name == "get_net_worth":
        path, params = "/api/v1/net-worth/summary", {"scope": scope}
    elif tool_name == "get_portfolio_summary":
        path, params = "/api/v1/portfolio/summary", {"scope": scope}
    elif tool_name == "get_cashflow_summary":
        params = {"scope": scope}
        if arguments.get("month"):
            params["month"] = str(arguments["month"])
        path = "/api/v1/cashflow/summary"
    elif tool_name == "get_tax_summary":
        params = {"scope": scope, "tax_year": int(arguments.get("tax_year") or 2026)}
        path = "/api/v1/tax/estimate"
    elif tool_name == "search_vault_documents":
        params = {"q": str(arguments.get("query") or ""), "scope": scope, "top_k": int(arguments.get("top_k") or 5)}
        path = "/api/v1/documents/search"
    else:
        raise KeyError(f"Unknown MCP tool: {tool_name}")

    if client is not None:
        resp = client.get(f"{base_url}{path}", params=params)
    else:
        with httpx.Client(base_url=base_url, timeout=10.0) as c:
            resp = c.get(path, params=params)
    resp.raise_for_status()
    return dict(resp.json())


def handle_mcp_request(
    req: dict[str, Any],
    *,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Process a single JSON-RPC 2.0 MCP request synchronously."""
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "fin-mcp", "version": Settings().app_version},
            },
        }
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        try:
            data = _call_local_api(name, arguments, client=client)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data)}],
                    "isError": False,
                },
            }
        except KeyError as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": str(exc)}}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> None:
    """Run JSON-RPC 2.0 MCP stdio loop."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if req.get("id") is None and req.get("method") == "notifications/initialized":
                continue
            resp = handle_mcp_request(req)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
