import re
from urllib.parse import quote


def attachment(filename: str) -> dict:
    """Content-Disposition header that is safe for any filename.

    Gives an ASCII fallback plus the RFC 5987 UTF-8 form, so quotes or
    non-ASCII characters (e.g. in a business name) can't break the header.
    """
    fallback = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("_") or "download"
    return {"Content-Disposition": f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename)}"}
