import copy
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
CORPUS = ROOT / "corpus"

# Optional: make the sibling Faultline checkout importable for the round-trip
# test. Override with FAULTLINE_SRC. The test skips when it is not found.
_fl = Path(os.environ.get("FAULTLINE_SRC", ROOT.parent / "faultline" / "src"))
if (_fl / "faultline" / "__init__.py").exists() and str(_fl) not in sys.path:
    sys.path.append(str(_fl))


def example_dict(name: str) -> dict:
    return yaml.safe_load((EXAMPLES / f"{name}.yaml").read_text())


@pytest.fixture
def board1250() -> dict:
    return copy.deepcopy(example_dict("board_1250"))


@pytest.fixture
def board400() -> dict:
    return copy.deepcopy(example_dict("board_400_single"))


@pytest.fixture
def abb_board() -> dict:
    return copy.deepcopy(example_dict("abb_eih_annex_b"))
