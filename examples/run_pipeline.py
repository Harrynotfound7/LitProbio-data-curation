"""Run a small PubMed retrieval and optional Qwen extraction example."""

from __future__ import annotations

from pathlib import Path

try:
    import config
except ModuleNotFoundError as exc:
    raise SystemExit("Copy config.example.py to config.py before running this example.") from exc

from llm_extraction.qwen_extraction import QwenExtractor, process_articles, save_records
from pubmed.pubmed_fetch import fetch_pubmed_metadata, save_metadata
from pubmed.pubmed_search import PubMedClient


def main() -> None:
    output_dir = Path(config.OUTPUT_DIR)
    with PubMedClient.from_environment(cache_dir=output_dir / "cache") as client:
        search_result = client.search(
            config.PUBMED_QUERY,
            date_from=config.DATE_FROM,
            date_to=config.DATE_TO,
            max_records=config.MAX_RECORDS,
        )
        articles = fetch_pubmed_metadata(
            client,
            search_result.pmids,
            output_dir=output_dir / "pubmed",
            batch_size=config.BATCH_SIZE,
            retrieval_query="example_query",
        )

    metadata_csv = output_dir / "pubmed" / "pubmed_metadata.csv"
    save_metadata(
        articles,
        csv_path=metadata_csv,
        json_path=output_dir / "pubmed" / "pubmed_metadata.json",
    )
    print(f"Saved metadata for {len(articles)} unique PubMed records.")

    if config.RUN_QWEN_EXTRACTION:
        extractor = QwenExtractor()
        records = process_articles(
            [article.model_dump(mode="json") for article in articles],
            extractor,
        )
        save_records(
            records,
            jsonl_path=output_dir / "qwen" / "structured_records.jsonl",
            csv_path=output_dir / "qwen" / "structured_records.csv",
        )
        print(f"Saved {len(records)} provisional records for manual review.")


if __name__ == "__main__":
    main()
