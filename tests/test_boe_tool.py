from app.tools.boe import normalize_boe_id, search_boedoc


def test_normalize_boe_id():
    assert normalize_boe_id("boe-a-2017-12902") == "BOE-A-2017-12902"

def test_search_has_hashes():
    res = search_boedoc("contrato administrativo")
    assert res
    assert res[0]["boe_id"].startswith("BOE-A-")
    assert len(res[0]["chunks"][0]["chunk_sha256"]) == 64
