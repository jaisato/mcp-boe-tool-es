import asyncio

from app.mcp_server import mcp
from app.tools.boe import normalize_boe_id, search_boedoc


def test_normalize_boe_id():
    assert normalize_boe_id("boe-a-2017-12902") == "BOE-A-2017-12902"

def test_search_has_hashes():
    res = search_boedoc("contrato administrativo")
    assert res
    assert res[0]["boe_id"].startswith("BOE-A-")
    assert len(res[0]["chunks"][0]["chunk_sha256"]) == 64


def test_fastmcp_server_exposes_search_boedoc():
    tools = asyncio.run(mcp.list_tools())
    names = [t.name for t in tools]
    assert "search_boedoc" in names
    content, _ = asyncio.run(
        mcp.call_tool("search_boedoc", {"query": "contrato administrativo", "lang": "es", "limit": 2})
    )
    assert content
    assert "BOE-A-" in content[0].text


def test_fastmcp_internal_error_does_not_leak_details(monkeypatch):
    import pytest
    from mcp.server.fastmcp.exceptions import ToolError

    def boom(*_args, **_kwargs):
        raise OSError("/app/app/data/boe_samples.json")

    monkeypatch.setattr("app.mcp_server.search_boedoc", boom)
    with pytest.raises(ToolError) as info:
        asyncio.run(mcp.call_tool("search_boedoc", {"query": "contrato"}))
    assert "boe_samples" not in str(info.value)


def test_fastmcp_internal_value_error_is_generic(corrupt_corpus):
    """El JSONDecodeError de un corpus corrupto llegaba al cliente MCP como si
    fuera un error de su entrada, con el texto del decodificador."""
    import pytest
    from mcp.server.fastmcp.exceptions import ToolError

    with pytest.raises(ToolError) as info:
        asyncio.run(mcp.call_tool("search_boedoc", {"query": "contrato"}))
    assert str(info.value).endswith("internal error")
    assert "Expecting" not in str(info.value)


def test_fastmcp_invalid_lang_is_reported_to_the_client():
    import pytest
    from mcp.server.fastmcp.exceptions import ToolError

    with pytest.raises(ToolError) as info:
        asyncio.run(mcp.call_tool("search_boedoc", {"query": "contrato", "lang": "en"}))
    assert "lang='es'" in str(info.value)
