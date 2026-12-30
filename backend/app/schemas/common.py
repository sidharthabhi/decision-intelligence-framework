from typing import Annotated

from pydantic import AfterValidator, StringConstraints


def _no_control_chars(v: str) -> str:
    # PostgreSQL and Excel both refuse these, which would surface as a 500
    if any(ord(c) < 32 and c not in "\n\r\t" for c in v):
        raise ValueError("Text contains characters that are not allowed")
    return v


def text(max_length: int):
    """Trimmed, non-empty string that fits its database column."""
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length),
        AfterValidator(_no_control_chars),
    ]


Name       = text(200)
EmployeeId = text(50)
Role       = text(100)
BizName    = text(300)
NoteText   = text(5000)
