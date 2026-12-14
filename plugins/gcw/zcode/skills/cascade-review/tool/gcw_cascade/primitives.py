"""Host and hashing primitives — the leaf of the package.

A leaf imports nothing from its siblings: the handlers, the ledger and
the git plumbing sit ABOVE it, never the reverse (design F-6 — until
this module existed, ``gitutil`` imported the digest pair from the
ledger and ``diff`` imported the container probe from the CLI, an
inverted dependency both ways).

``digest_file`` and ``digest_tree`` are the hub's digest catalog formula
(``installer/index.py`` re-implemented); ``home_ambiguous`` is the
container-environment probe the default state directory depends on.
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Mapping  # QW13-4: the abc Mapping, as brief.py and gitutil.py keep


def digest_file(data: bytes) -> str:
    """``file_digest`` of the hub's digest catalog."""
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest_tree(files: Mapping[str, bytes]) -> str:
    """``tree_digest`` of the hub's digest catalog (sha256-tree-v1).

    File level = sha256(bytes); directory level = sha256 over the line list
    ``<file-sha256-hex>  <relpath>\\n`` sorted by the UTF-8 bytes of relpath.
    """
    digest = hashlib.sha256()
    for rel in sorted(files, key=lambda name: name.encode("utf-8")):
        digest.update(hashlib.sha256(files[rel]).hexdigest().encode("ascii"))
        digest.update(b"  ")
        digest.update(rel.encode("utf-8"))
        digest.update(b"\n")
    return "sha256:" + digest.hexdigest()


def home_ambiguous() -> bool:
    """Inside a distrobox or toolbox the home is not the host home."""
    return os.path.exists("/run/.containerenv") or os.path.exists("/run/.toolboxenv")
