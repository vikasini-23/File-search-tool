

import os
import re
import hashlib
import datetime
from dataclasses import dataclass, field
from typing import Optional, Callable


@dataclass
class SearchFilters:
    """Container for all the criteria a search can be run with."""
    folder: str
    name_contains: str = ""
    use_regex: bool = False
    case_sensitive: bool = False
    extension: str = ""              # e.g. ".txt" or "txt"
    min_size_kb: Optional[float] = None
    max_size_kb: Optional[float] = None
    modified_after: Optional[datetime.date] = None
    modified_before: Optional[datetime.date] = None


@dataclass
class FileRecord:
    """One matched file, ready to be displayed/exported."""
    name: str
    extension: str
    size_bytes: int
    modified: datetime.datetime
    path: str

    @property
    def size_kb(self) -> float:
        return round(self.size_bytes / 1024, 2)


class SearchCancelled(Exception):
    """Raised internally when a scan is cancelled mid-way."""


class FileSearchEngine:
    """
    Walks a directory tree and yields files matching `SearchFilters`.

    Designed to be run from a worker thread. Call `cancel()` from the
    GUI thread to stop a long scan early (e.g. user closes the window
    or hits a Cancel button).
    """

    def __init__(self):
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def reset(self):
        self._cancelled = False

    def _matches_name(self, filename: str, filters: SearchFilters) -> bool:
        if not filters.name_contains:
            return True

        target = filename if filters.case_sensitive else filename.lower()
        pattern = filters.name_contains if filters.case_sensitive else filters.name_contains.lower()

        if filters.use_regex:
            try:
                flags = 0 if filters.case_sensitive else re.IGNORECASE
                return re.search(filters.name_contains, filename, flags) is not None
            except re.error:
                # Invalid regex - treat as "no match" rather than crashing the scan
                return False

        return pattern in target

    def _matches_extension(self, filename: str, filters: SearchFilters) -> bool:
        if not filters.extension:
            return True
        ext = filters.extension.lower()
        if not ext.startswith("."):
            ext = "." + ext
        return filename.lower().endswith(ext)

    def _matches_size(self, size_bytes: int, filters: SearchFilters) -> bool:
        size_kb = size_bytes / 1024
        if filters.min_size_kb is not None and size_kb < filters.min_size_kb:
            return False
        if filters.max_size_kb is not None and size_kb > filters.max_size_kb:
            return False
        return True

    def _matches_date(self, mtime: datetime.datetime, filters: SearchFilters) -> bool:
        mdate = mtime.date()
        if filters.modified_after and mdate < filters.modified_after:
            return False
        if filters.modified_before and mdate > filters.modified_before:
            return False
        return True

    def run(
        self,
        filters: SearchFilters,
        on_match: Callable[[FileRecord], None],
        on_progress: Callable[[int, int], None],
    ):
        """
        Walk `filters.folder` and invoke callbacks as it goes.

        on_match(record)          -> called for every matching file
        on_progress(total, matched) -> called periodically so the GUI
                                        can update counters/status text

        Raises SearchCancelled if `cancel()` was called mid-scan.
        """
        self.reset()
        total = 0
        matched = 0

        for root_dir, _dirs, files in os.walk(filters.folder):
            for fname in files:
                if self._cancelled:
                    raise SearchCancelled()

                total += 1
                fpath = os.path.join(root_dir, fname)

                try:
                    stat = os.stat(fpath)
                except OSError:
                    continue

                if not self._matches_name(fname, filters):
                    continue
                if not self._matches_extension(fname, filters):
                    continue
                if not self._matches_size(stat.st_size, filters):
                    continue

                mtime = datetime.datetime.fromtimestamp(stat.st_mtime)
                if not self._matches_date(mtime, filters):
                    continue

                matched += 1
                record = FileRecord(
                    name=fname,
                    extension=os.path.splitext(fname)[1].upper() or "NONE",
                    size_bytes=stat.st_size,
                    modified=mtime,
                    path=fpath,
                )
                on_match(record)

                if total % 50 == 0:
                    on_progress(total, matched)

        on_progress(total, matched)
        return total, matched


def find_duplicates(folder: str, on_progress: Optional[Callable[[int], None]] = None):
    """
    Find duplicate files under `folder` by comparing file size first
    (cheap) and then an MD5 hash of contents (only for files that
    share a size with at least one other file).

    Returns: dict[hash] -> list[filepath], containing only groups
    with 2+ files (i.e. actual duplicates).
    """
    size_map: dict[int, list] = {}

    scanned = 0
    for root_dir, _dirs, files in os.walk(folder):
        for fname in files:
            fpath = os.path.join(root_dir, fname)
            try:
                size = os.path.getsize(fpath)
            except OSError:
                continue
            size_map.setdefault(size, []).append(fpath)
            scanned += 1
            if on_progress and scanned % 100 == 0:
                on_progress(scanned)

    hash_map: dict = {}
    for size, paths in size_map.items():
        if len(paths) < 2:
            continue  # unique size -> can't be a duplicate
        for fpath in paths:
            file_hash = _hash_file(fpath)
            if file_hash is None:
                continue
            hash_map.setdefault(file_hash, []).append(fpath)

    return {h: paths for h, paths in hash_map.items() if len(paths) > 1}


def _hash_file(path: str, chunk_size: int = 65536) -> Optional[str]:
    md5 = hashlib.md5()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                md5.update(chunk)
        return md5.hexdigest()
    except OSError:
        return None
