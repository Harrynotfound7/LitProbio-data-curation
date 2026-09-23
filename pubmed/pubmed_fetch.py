"""Download PubMed XML in batches and convert it to compact article metadata."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from lxml import etree
from pydantic import BaseModel, ConfigDict, Field

from .pubmed_search import PubMedClient


class ArticleMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pmid: str
    pmcid: str | None = None
    doi: str | None = None
    title: str | None = None
    abstract: str | None = None
    journal: str | None = None
    publication_year: int | None = None
    authors: list[str] = Field(default_factory=list)
    publication_types: list[str] = Field(default_factory=list)
    mesh_terms: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    language: str | None = None
    retrieval_queries: list[str] = Field(default_factory=list)
    raw_xml_file: str
    initial_screen_pass: bool = True
    initial_exclusion_reason: str | None = None


EXCLUDED_PUBLICATION_TYPES = {
    "review",
    "systematic review",
    "meta-analysis",
    "editorial",
    "guideline",
    "practice guideline",
    "published erratum",
}
EXCLUDED_TITLE_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\bsystematic review\b",
        r"\bmeta-analysis\b",
        r"\bscoping review\b",
        r"\bnarrative review\b",
        r"\bstudy protocol\b",
        r"\bbibliometric analysis\b",
    )
]


def _first_text(node: etree._Element, xpath: str) -> str | None:
    selected = node.xpath(xpath)
    if not selected:
        return None
    value = selected[0]
    text = "".join(value.itertext()) if hasattr(value, "itertext") else str(value)
    return " ".join(text.split()) or None


def _all_text(node: etree._Element, xpath: str) -> list[str]:
    output: list[str] = []
    for value in node.xpath(xpath):
        text = "".join(value.itertext()) if hasattr(value, "itertext") else str(value)
        if clean := " ".join(text.split()):
            output.append(clean)
    return output


def initial_screen(article: ArticleMetadata) -> tuple[bool, str | None]:
    types = {value.casefold() for value in article.publication_types}
    if types.intersection(EXCLUDED_PUBLICATION_TYPES):
        return False, "excluded_publication_type"
    if not article.title:
        return False, "missing_title"
    if any(pattern.search(article.title) for pattern in EXCLUDED_TITLE_PATTERNS):
        return False, "excluded_title_pattern"
    if not article.abstract:
        return False, "missing_abstract"
    return True, None


def parse_pubmed_xml(path: str | Path, retrieval_query: str | None = None) -> list[ArticleMetadata]:
    path = Path(path)
    root = etree.parse(str(path))
    articles: list[ArticleMetadata] = []
    for citation in root.xpath("//PubmedArticle"):
        pmid = _first_text(citation, "./MedlineCitation/PMID")
        if not pmid:
            continue

        abstract = " ".join(_all_text(citation, ".//Abstract/AbstractText")) or None
        year_text = (
            _first_text(citation, ".//JournalIssue/PubDate/Year")
            or _first_text(citation, ".//ArticleDate/Year")
            or _first_text(citation, ".//JournalIssue/PubDate/MedlineDate")
        )
        year_match = re.search(r"\b(?:19|20)\d{2}\b", year_text or "")
        identifiers = {
            node.get("IdType", "").lower(): (node.text or "").strip()
            for node in citation.xpath(".//PubmedData/ArticleIdList/ArticleId")
        }
        authors: list[str] = []
        for author in citation.xpath(".//AuthorList/Author"):
            collective = _first_text(author, "./CollectiveName")
            personal = " ".join(
                filter(None, [_first_text(author, "./ForeName"), _first_text(author, "./LastName")])
            )
            if name := collective or personal:
                authors.append(name)

        article = ArticleMetadata(
            pmid=pmid,
            pmcid=identifiers.get("pmc"),
            doi=identifiers.get("doi"),
            title=_first_text(citation, ".//Article/ArticleTitle"),
            abstract=abstract,
            journal=_first_text(citation, ".//Journal/Title"),
            publication_year=int(year_match.group()) if year_match else None,
            authors=authors,
            publication_types=_all_text(citation, ".//PublicationTypeList/PublicationType"),
            mesh_terms=_all_text(citation, ".//MeshHeading/DescriptorName"),
            keywords=_all_text(citation, ".//KeywordList/Keyword"),
            language=_first_text(citation, ".//Article/Language"),
            retrieval_queries=[retrieval_query] if retrieval_query else [],
            raw_xml_file=path.name,
        )
        passed, reason = initial_screen(article)
        articles.append(
            article.model_copy(
                update={"initial_screen_pass": passed, "initial_exclusion_reason": reason}
            )
        )
    return articles


def deduplicate_articles(articles: list[ArticleMetadata]) -> list[ArticleMetadata]:
    accepted: list[ArticleMetadata] = []
    by_pmid: dict[str, ArticleMetadata] = {}
    by_doi: dict[str, ArticleMetadata] = {}
    for article in articles:
        doi = article.doi.casefold().strip() if article.doi else None
        prior = by_pmid.get(article.pmid) or (by_doi.get(doi) if doi else None)
        if prior:
            prior.retrieval_queries = sorted(
                set(prior.retrieval_queries + article.retrieval_queries)
            )
            continue
        accepted.append(article)
        by_pmid[article.pmid] = article
        if doi:
            by_doi[doi] = article
    return accepted


def fetch_pubmed_metadata(
    client: PubMedClient,
    pmids: list[str],
    *,
    output_dir: str | Path = "output/pubmed",
    batch_size: int = 100,
    retrieval_query: str | None = None,
    resume: bool = True,
) -> list[ArticleMetadata]:
    output_dir = Path(output_dir)
    xml_dir = output_dir / "raw_xml"
    xml_dir.mkdir(parents=True, exist_ok=True)
    articles: list[ArticleMetadata] = []

    for offset in range(0, len(pmids), batch_size):
        batch = pmids[offset : offset + batch_size]
        digest = hashlib.sha256(",".join(batch).encode()).hexdigest()[:16]
        xml_path = xml_dir / f"pubmed_{digest}.xml"
        if not (resume and xml_path.exists() and xml_path.stat().st_size > 0):
            response = client.post(
                "efetch.fcgi",
                {"db": "pubmed", "id": ",".join(batch), "retmode": "xml"},
            )
            xml_path.write_bytes(response.content)
        articles.extend(parse_pubmed_xml(xml_path, retrieval_query=retrieval_query))

    return deduplicate_articles(articles)


def save_metadata(
    articles: list[ArticleMetadata],
    *,
    csv_path: str | Path,
    json_path: str | Path | None = None,
) -> None:
    csv_path = Path(csv_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [article.model_dump(mode="json") for article in articles]
    fieldnames = list(ArticleMetadata.model_fields)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                    for key, value in row.items()
                }
            )
    if json_path:
        json_path = Path(json_path)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_search_file(path: Path) -> tuple[list[str], str | None]:
    data: Any = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return [str(value) for value in data.get("pmids", [])], data.get("query")
    if isinstance(data, list):
        return [str(value) for value in data], None
    raise ValueError("PMID input must be a JSON list or a PubMed search result object")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pmids", type=Path, required=True, help="JSON file created by pubmed_search")
    parser.add_argument("--output-dir", type=Path, default=Path("output/pubmed"))
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()

    pmids, query = _load_search_file(args.pmids)
    with PubMedClient.from_environment(cache_dir=args.output_dir / "cache") as client:
        articles = fetch_pubmed_metadata(
            client,
            pmids,
            output_dir=args.output_dir,
            batch_size=args.batch_size,
            retrieval_query=query,
            resume=not args.no_resume,
        )
    save_metadata(
        articles,
        csv_path=args.output_dir / "pubmed_metadata.csv",
        json_path=args.output_dir / "pubmed_metadata.json",
    )
    included = sum(article.initial_screen_pass for article in articles)
    print(f"Saved {len(articles)} unique PubMed records; {included} passed initial screening.")


if __name__ == "__main__":
    main()
