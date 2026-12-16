"""Read-only access to a DOCX package (a zip archive of XML parts)."""

from __future__ import annotations

import posixpath
import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
DOCUMENT_PART = "word/document.xml"

# No external entities, no network: protects against XXE and SSRF from hostile documents.
PARSER = etree.XMLParser(resolve_entities=False, no_network=True)


class DocxExtractionError(Exception):
    """Raised when a file cannot be read as a Word document."""


@dataclass(frozen=True)
class Relationship:
    rel_id: str
    rel_type: str
    target: str  # resolved package path for internal parts, raw URL for external links
    external: bool


class DocxPackage:
    """Opens a .docx read-only. Never writes to the source file."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        try:
            self._zip = zipfile.ZipFile(self.path, "r")
        except zipfile.BadZipFile as exc:
            raise DocxExtractionError("File is not a valid .docx package") from exc

        infos = self._zip.infolist()
        if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
            self._zip.close()
            raise DocxExtractionError("Package is too large once uncompressed")

        self.names = {i.filename for i in infos}
        if DOCUMENT_PART not in self.names:
            self._zip.close()
            raise DocxExtractionError(
                "word/document.xml not found. Only .docx files are supported; convert .doc first."
            )

    def __enter__(self) -> "DocxPackage":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._zip.close()

    def has(self, name: str) -> bool:
        return name in self.names

    def bytes(self, name: str) -> bytes:
        return self._zip.read(name)

    def xml(self, name: str) -> etree._Element | None:
        if name not in self.names:
            return None
        return etree.fromstring(self._zip.read(name), PARSER)

    def rels(self, part: str) -> dict[str, Relationship]:
        """Relationships declared for a part. Pass '' for the package root."""
        directory, base = posixpath.split(part)
        rels_name = posixpath.join(directory, "_rels", f"{base}.rels")
        root = self.xml(rels_name)
        if root is None:
            return {}

        out: dict[str, Relationship] = {}
        for rel in root:
            rid = rel.get("Id")
            if not rid:
                continue
            target = rel.get("Target", "")
            external = rel.get("TargetMode") == "External"
            if external:
                resolved = target
            elif target.startswith("/"):
                resolved = target.lstrip("/")
            else:
                resolved = posixpath.normpath(posixpath.join(directory, target))
            out[rid] = Relationship(rid, rel.get("Type", ""), resolved, external)
        return out
