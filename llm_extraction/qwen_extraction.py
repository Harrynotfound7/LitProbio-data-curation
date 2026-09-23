"""Use Qwen to screen PubMed metadata and extract provisional evidence records."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
from typing import Any, Iterable, Mapping, TypeVar

from openai import OpenAI
from pydantic import BaseModel, ValidationError
from tenacity import retry, stop_after_attempt, wait_exponential

from .prompts import EXTRACTION_PROMPT, SCREENING_PROMPT
from .schema import (
    ExtractionResponse,
    PublicationInformation,
    ScreeningResult,
    StructuredEvidence,
)


SchemaT = TypeVar("SchemaT", bound=BaseModel)


class QwenExtractor:
    """DashScope OpenAI-compatible client with local schema validation."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1",
        client: OpenAI | None = None,
    ) -> None:
        api_key = api_key or os.getenv("QWEN_API_KEY")
        if not api_key:
            raise ValueError("QWEN_API_KEY is required for Qwen extraction")
        if not base_url.startswith("https://"):
            raise ValueError("The Qwen API base URL must use HTTPS")
        self.model = model or os.getenv("QWEN_MODEL", "qwen-plus")
        self.client = client or OpenAI(
            api_key=api_key,
            base_url=base_url.rstrip("/"),
            timeout=60,
            max_retries=0,
        )

    @staticmethod
    def _system_prompt(instructions: str, schema: type[BaseModel]) -> str:
        return (
            f"{instructions}\n\nReturn JSON only. The response must conform exactly "
            f"to this JSON Schema:\n{json.dumps(schema.model_json_schema(), ensure_ascii=False)}"
        )

    @staticmethod
    def _normalize_levels(value: Any) -> Any:
        """Accept integer evidence levels when Qwen returns them as quoted JSON values."""
        if isinstance(value, list):
            return [QwenExtractor._normalize_levels(item) for item in value]
        if not isinstance(value, dict):
            return value
        normalized = {
            key: QwenExtractor._normalize_levels(item) for key, item in value.items()
        }
        for field in ("likely_evidence_level", "evidence_level"):
            level = normalized.get(field)
            if isinstance(level, str) and level in {"1", "2", "3", "4"}:
                normalized[field] = int(level)
        return normalized

    @retry(wait=wait_exponential(min=1, max=20), stop=stop_after_attempt(3), reraise=True)
    def _complete(
        self,
        *,
        instructions: str,
        article: Mapping[str, Any],
        schema: type[SchemaT],
    ) -> SchemaT:
        try:
            completion = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._system_prompt(instructions, schema)},
                    {"role": "user", "content": json.dumps(dict(article), ensure_ascii=False)},
                ],
                response_format={"type": "json_object"},
            )
            message = completion.choices[0].message
            if getattr(message, "refusal", None):
                raise RuntimeError("Qwen refused the structured extraction request")
            if not message.content:
                raise RuntimeError("Qwen returned an empty response")
            parsed = json.loads(message.content)
            return schema.model_validate(self._normalize_levels(parsed))
        except (ValidationError, json.JSONDecodeError, IndexError, AttributeError) as exc:
            raise RuntimeError("Qwen returned an invalid structured response") from exc

    def screen(self, article: Mapping[str, Any]) -> ScreeningResult:
        return self._complete(
            instructions=SCREENING_PROMPT,
            article=_article_payload(article),
            schema=ScreeningResult,
        )

    def extract(self, article: Mapping[str, Any]) -> ExtractionResponse:
        result = self._complete(
            instructions=EXTRACTION_PROMPT,
            article=_article_payload(article),
            schema=ExtractionResponse,
        )
        publication = PublicationInformation(
            pmid=str(article.get("pmid", "")),
            title=_optional_text(article.get("title")),
            journal=_optional_text(article.get("journal")),
            publication_year=_optional_int(article.get("publication_year")),
        )
        return ExtractionResponse(
            records=[record.model_copy(update={"publication": publication}) for record in result.records]
        )


def _optional_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _optional_int(value: Any) -> int | None:
    text = _optional_text(value)
    return int(text) if text and text.isdigit() else None


def _parse_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    text = _optional_text(value)
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return [text]
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _article_payload(article: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "pmid": str(article.get("pmid", "")),
        "title": _optional_text(article.get("title")),
        "abstract": _optional_text(article.get("abstract")),
        "journal": _optional_text(article.get("journal")),
        "publication_year": _optional_int(article.get("publication_year")),
        "publication_types": _parse_list(article.get("publication_types")),
        "mesh_terms": _parse_list(article.get("mesh_terms")),
        "keywords": _parse_list(article.get("keywords")),
    }


def load_metadata(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def process_articles(
    articles: Iterable[Mapping[str, Any]],
    extractor: QwenExtractor,
    *,
    run_screening: bool = True,
    limit: int | None = None,
) -> list[StructuredEvidence]:
    records: list[StructuredEvidence] = []
    processed = 0
    for article in articles:
        if limit is not None and processed >= limit:
            break
        if str(article.get("initial_screen_pass", "true")).casefold() in {"false", "0", "no"}:
            continue
        if not _optional_text(article.get("abstract")):
            continue
        processed += 1
        if run_screening:
            screening = extractor.screen(article)
            if screening.screening_decision == "exclude":
                continue
        records.extend(extractor.extract(article).records)
    return records


def save_records(
    records: list[StructuredEvidence],
    *,
    jsonl_path: str | Path,
    csv_path: str | Path,
) -> None:
    jsonl_path = Path(jsonl_path)
    csv_path = Path(csv_path)
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    flat_rows: list[dict[str, Any]] = []
    with jsonl_path.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            data = record.model_dump(mode="json")
            handle.write(json.dumps(data, ensure_ascii=False) + "\n")
            publication = data.pop("publication")
            flat = {**publication, **data}
            flat_rows.append(flat)

    if not flat_rows:
        csv_path.write_text("", encoding="utf-8-sig")
        return
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(flat_rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in flat_rows:
            writer.writerow(
                {
                    key: json.dumps(value, ensure_ascii=False) if isinstance(value, list) else value
                    for key, value in row.items()
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="PubMed metadata CSV")
    parser.add_argument("--output-dir", type=Path, default=Path("output/qwen"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--skip-screening", action="store_true")
    args = parser.parse_args()

    extractor = QwenExtractor()
    records = process_articles(
        load_metadata(args.input),
        extractor,
        run_screening=not args.skip_screening,
        limit=args.limit,
    )
    save_records(
        records,
        jsonl_path=args.output_dir / "structured_records.jsonl",
        csv_path=args.output_dir / "structured_records.csv",
    )
    print(f"Saved {len(records)} provisional records. Manual review is required.")


if __name__ == "__main__":
    main()
