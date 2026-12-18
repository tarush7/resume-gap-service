"""Deterministic section detection with original character offsets."""
import re
from typing import Literal

from markdown_it import MarkdownIt

from .contracts import DocumentChunk, SourceDocument

DocumentType = Literal["job_description", "resume"]

# Whole-line aliases only. These labels guide extraction; they never discard text.
JD_HEADINGS = {
    "overview": ("job description", "job summary", "job overview", "role overview", "role summary", "about the role", "the role", "overview", "job purpose", "title and summary", "summary"),
    "responsibilities": ("responsibilities", "key responsibilities", "main responsibilities", "roles and responsibilities", "duties and responsibilities", "what you'll do", "what you will do", "accountabilities", "key accountabilities", "key duties", "in this role, you'll make an impact in the following ways", "in this role, you will make an impact in the following ways"),
    "qualifications": ("qualifications", "requirements", "qualifications & requirements", "qualifications and requirements", "required qualifications", "minimum qualifications", "basic qualifications", "required skills", "must have", "must-have", "what you bring", "what we're looking for", "what we are looking for", "who you are", "all about you", "ideal candidate profile", "skills and experience", "knowledge / skills / other characteristics", "to be successful in this role, we're seeking the following", "to be successful in this role, we are seeking the following"),
    "preferred_qualifications": ("preferred qualifications", "preferred skills", "nice to have", "nice-to-have", "good to have", "desirable qualifications"),
    "education": ("education", "educational qualifications", "education requirements", "education and certifications"),
    "certifications": ("certifications", "certificates"),
    "experience": ("experience", "experience requirements", "required experience"),
    "success_metrics": ("key success metrics", "success metrics", "key performance indicators"),
    "company": ("company description", "about the company", "about us", "who we are", "our purpose", "about the team"),
    "benefits": ("benefits", "compensation & benefits", "compensation and benefits", "what we offer", "we offer", "our benefits and rewards"),
    "working_conditions": ("location & working model", "location and working model", "working model", "work location", "location", "working conditions"),
    "other": ("additional information", "hiring process", "equal opportunity employer", "corporate security responsibility"),
}
RESUME_HEADINGS = {
    "overview": ("summary", "professional summary", "profile", "objective", "career objective", "about me"),
    "employment": ("experience", "work experience", "professional experience", "employment", "employment history", "work history"),
    "projects": ("projects", "personal projects", "academic projects", "key projects", "project experience"),
    "skills": ("skills", "technical skills", "core competencies", "skills and technologies", "technologies"),
    "education": ("education", "academic qualifications", "educational qualifications"),
    "certifications": ("certifications", "certificates", "licenses and certifications"),
    "achievements": ("achievements", "awards", "honors and awards", "accomplishments"),
    "other": ("interests", "languages", "publications", "volunteering"),
}


def _normalize_heading(value: str) -> str:
    value = value.strip().rstrip(":").strip()
    # Only strip a complete bold wrapper, never arbitrary punctuation/content.
    for marker in ("**", "__"):
        if value.startswith(marker) and value.endswith(marker):
            value = value[len(marker):-len(marker)].strip()
            break
    return " ".join(value.rstrip(":").replace("’", "'").casefold().split())


def process_document(document_id: str, document_type: DocumentType, text: str) -> SourceDocument:
    """Return contiguous, lossless section chunks; no size-based splitting yet."""
    if not text.strip():
        raise ValueError("Document text cannot be blank")
    if document_type not in ("job_description", "resume"):
        raise ValueError("Unsupported document type")
    groups = JD_HEADINGS if document_type == "job_description" else RESUME_HEADINGS
    aliases = {_normalize_heading(alias): label for label, names in groups.items() for alias in names}

    # CommonMark maps line numbers after CR/CRLF normalization. Preserve the
    # original delimiters when translating those line numbers into offsets.
    offsets = [0] + [match.end() for match in re.finditer(r"\r\n|\r|\n", text)]
    if offsets[-1] != len(text):
        offsets.append(len(text))
    tokens = MarkdownIt("commonmark").parse(text)
    boundaries: dict[int, str] = {}
    for i, token in enumerate(tokens):
        if token.level != 0 or token.map is None:
            continue
        first, end = token.map
        if token.type == "heading_open":
            heading = tokens[i + 1].content
            boundaries[offsets[first]] = aliases.get(_normalize_heading(heading), "unclassified")
        elif token.type == "paragraph_open":
            # Plain or bold headings may share a paragraph with adjacent text.
            # Restrict matches to top-level paragraphs, not lists or code fences.
            for line in range(first, end):
                heading = _normalize_heading(text[offsets[line]:offsets[line + 1]])
                label = aliases.get(heading)
                if label is None and document_type == "resume":
                    prefix, *suffix = re.split(r"\s+[—–]\s+", heading, maxsplit=1)
                    if suffix and suffix[0] and aliases.get(prefix) in ("employment", "projects"):
                        label = aliases[prefix]
                if label is not None:
                    boundaries[offsets[line]] = label

    starts = [(0, "unclassified")]
    for offset, label in sorted(boundaries.items()):
        if offset == 0:
            starts[0] = (0, label)
        elif len(starts) == 1 and not text[:offset].strip():
            starts[0] = (0, label)  # keep leading whitespace with first heading
        else:
            starts.append((offset, label))

    chunks = []
    for i, (start, section) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        chunks.append(DocumentChunk(document_id=document_id, chunk_id=f"{document_id}:section:{i + 1:04d}", section=section, text=text[start:end], start_pos=start, end_pos=end))
    return SourceDocument(document_id=document_id, document_type=document_type, text=text, chunks=chunks)
