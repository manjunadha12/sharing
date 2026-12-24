"""Conflict-safe three-way line merge for real-time shared Notepad editing."""

from __future__ import annotations

import difflib


def merge_texts(base: str, local: str, remote: str) -> str:
    """Three-way merge that preserves non-conflicting concurrent edits from both users.

    If both edited the exact same region, preserves both lines clearly so no text is lost.
    """
    if local == remote:
        return local
    if local == base:
        return remote
    if remote == base:
        return local

    base_lines = base.splitlines(keepends=True)
    local_lines = local.splitlines(keepends=True)
    remote_lines = remote.splitlines(keepends=True)

    # Fast line-level diff3 merge using SequenceMatcher opcodes
    sm_local = difflib.SequenceMatcher(None, base_lines, local_lines)
    sm_remote = difflib.SequenceMatcher(None, base_lines, remote_lines)

    def _changes(matcher: difflib.SequenceMatcher, target: list[str]) -> list[tuple[int, int, list[str]]]:
        ops = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag != "equal":
                ops.append((i1, i2, target[j1:j2]))
        return ops

    local_ops = _changes(sm_local, local_lines)
    remote_ops = _changes(sm_remote, remote_lines)

    # Combine non-overlapping ops; keep both on exact overlap
    events = [(s, e, "L", rep) for s, e, rep in local_ops] + [(s, e, "R", rep) for s, e, rep in remote_ops]
    events.sort(key=lambda x: (x[0], x[1], x[2]))

    result: list[str] = []
    cursor = 0
    idx = 0
    while idx < len(events):
        s1, e1, side1, rep1 = events[idx]
        if s1 > cursor:
            result.extend(base_lines[cursor:s1])
        # Check overlap with next event
        if idx + 1 < len(events) and events[idx + 1][0] < e1:
            s2, e2, side2, rep2 = events[idx + 1]
            if side1 != side2:
                if rep1 == rep2:
                    result.extend(rep1)
                else:
                    result.extend(rep1)
                    if rep1 and not rep1[-1].endswith("\n"):
                        result.append("\n")
                    result.extend(rep2)
                cursor = max(e1, e2)
                idx += 2
                continue
        result.extend(rep1)
        cursor = max(cursor, e1)
        idx += 1

    if cursor < len(base_lines):
        result.extend(base_lines[cursor:])
    return "".join(result)
