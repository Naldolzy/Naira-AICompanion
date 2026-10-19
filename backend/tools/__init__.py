"""
Tool Registry — daftar tools yang bisa dijalankan NAIRA.
Setiap tool punya: name, description, parameter schema.
Spec §12: permission boundary — hanya tools yang didaftarkan di sini yang bisa dijalankan.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Dict, List, Optional


@dataclass
class ToolDefinition:
    name:        str
    description: str
    parameters:  Dict[str, str]   # {param_name: description}
    required:    List[str] = field(default_factory=list)

    def to_prompt_string(self) -> str:
        params = ", ".join(
            f"{k}{'*' if k in self.required else ''}: {v}"
            for k, v in self.parameters.items()
        )
        return f"- {self.name}({params}): {self.description}"


# ── Registry singleton ────────────────────────────────────────────────────────
_TOOLS: Dict[str, ToolDefinition] = {}
_HANDLERS: Dict[str, Callable] = {}


def register_tool(
    name: str,
    description: str,
    parameters: Dict[str, str],
    required: List[str] = None,
):
    """Decorator untuk mendaftarkan tool handler."""
    def decorator(fn: Callable):
        _TOOLS[name] = ToolDefinition(
            name=name,
            description=description,
            parameters=parameters,
            required=required or [],
        )
        _HANDLERS[name] = fn
        return fn
    return decorator


def get_all_tools() -> List[ToolDefinition]:
    return list(_TOOLS.values())


def get_tool_prompt_block() -> str:
    """Buat blok teks daftar tools untuk diinjeksi ke system prompt."""
    if not _TOOLS:
        return ""
    lines = ["## Tools yang bisa NAIRA gunakan (jika user minta):"]
    for t in _TOOLS.values():
        lines.append(t.to_prompt_string())
    lines.append(
        "\nJika perlu menjalankan tool, tambahkan field ke dalam JSON response:\n"
        '{"reply": "...", "emotion": "...", "tool": "nama_tool", "tool_args": {...}}\n'
        "\n⚠️ WAJIB: Output HARUS tetap format JSON di atas. DILARANG pakai format lain "
        "(XML, <tool_call>, <function>, atau format apapun selain JSON).\n"
        "Jika tidak perlu tool, jangan tambahkan field tool sama sekali.\n"
        "Jalankan tool HANYA jika user JELAS memintanya (bukan saat user chat biasa).\n"
        "JANGAN panggil tool seperti list_tables, query_database, atau tool yang tidak ada di daftar."
    )
    return "\n".join(lines)



async def execute_tool(name: str, args: dict) -> dict:
    """
    Jalankan tool berdasarkan nama.
    Return: {success: bool, result: str, error: str}
    Sync handlers dijalankan di thread pool agar tidak block event loop.
    """
    if name not in _HANDLERS:
        return {"success": False, "error": f"Tool '{name}' tidak ditemukan", "result": ""}
    try:
        import asyncio, inspect
        handler = _HANDLERS[name]
        if inspect.iscoroutinefunction(handler):
            result = await handler(**args)
        else:
            # Jalankan di thread pool agar tidak block async event loop
            loop = asyncio.get_event_loop()
            result = await loop.run_in_executor(None, lambda: handler(**args))
        return {"success": True, "result": str(result) if result else "OK", "error": ""}
    except Exception as e:
        return {"success": False, "error": str(e), "result": ""}
