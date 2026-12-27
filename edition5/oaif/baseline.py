import hashlib, os, stat
from typing import Any
from pathlib import Path
from .contract import fail, InvalidContract

def file_identity(path: str | Path, limit: int | None = None, where: str = "baseline") -> dict[str, Any]:
    """Measure a bounded regular file and reject changes during the read."""
    target = path if isinstance(path, Path) else Path(path)
    try:
        info = os.lstat(target)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            fail(where, "only regular non-symlink files are readable")
        if limit is not None and info.st_size > limit:
            fail(where, "file exceeds the declared size limit")
        with open(target, "rb") as stream:
            raw = stream.read() if limit is None else stream.read(limit + 1)
            after = os.fstat(stream.fileno())
    except OSError as exc:
        raise InvalidContract(f"{where}: not readable: {exc.strerror}") from exc
    if limit is not None and len(raw) > limit:
        fail(where, "file exceeds the declared size limit")
    if (len(raw) != info.st_size or after.st_size != info.st_size
            or after.st_mtime_ns != info.st_mtime_ns):
        fail(where, "file changed during reading")
    return {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}


