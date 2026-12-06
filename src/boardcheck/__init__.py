"""boardcheck: brand-neutral LV switchboard DV records and Australian rule checks.

Personal project. Not a signed design verification. Rules are paraphrased and
must be checked against the purchased standards.
"""

__version__ = "0.1.0"

from .board import Board, BoardError, board_from_dict, load_board
from .dv import DVRecord, build_record

__all__ = [
    "Board",
    "BoardError",
    "DVRecord",
    "__version__",
    "board_from_dict",
    "build_record",
    "load_board",
]
