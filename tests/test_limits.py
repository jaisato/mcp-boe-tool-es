import pytest
from pydantic import ValidationError

from app.models import ToolInput
from app.tools.boe import search_boedoc


@pytest.mark.parametrize("limit", [0, -1, -100])
def test_invalid_limit_never_becomes_python_negative_slice(limit):
    with pytest.raises(ValidationError):
        ToolInput(query="ley", limit=limit)
    with pytest.raises(ValueError, match="positivo"):
        search_boedoc("ley", limit=limit)
