"""Search PubMed with NCBI E-utilities and cache PMID results locally."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential


@dataclass(frozen=True)
class SearchResult:
    query: str
    pmids: list[str]
    total_count: int
    date_from: str | None = None
    date_to: str | None = None


class PubMedClient:
    """Small NCBI E-utilities client with throttling, retry, and caching."""

    base_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"

    def __init__(
        self,
        *,
        email: str,
        api_key: str,
        tool: str = "ProbiEase-data-pipeline",
        cache_dir: str | Path = "output/cache",
        timeout: float = 30.0,
    ) -> None:
        if not email:
            raise ValueError("NCBI_EMAIL is required for PubMed access")
        if not api_key:
            raise ValueError("NCBI_API_KEY is required for PubMed access")
        self.email = email
        self._api_key = api_key
        self.tool = tool
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._client = httpx.Client(
            timeout=timeout,
            headers={"User-Agent": f"{tool}/1.0 ({email})"},
        )
        self._last_request = 0.0

    @classmethod
    def from_environment(cls, **kwargs: Any) -> "PubMedClient":
        return cls(
            email=os.getenv("NCBI_EMAIL", ""),
            api_key=os.getenv("NCBI_API_KEY", ""),
            **kwargs,
        )

    def __enter__(self) -> "PubMedClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _throttle(self) -> None:
        # NCBI permits up to 10 requests/second when an API key is supplied.
        remaining = 0.11 - (time.monotonic() - self._last_request)
        if remaining > 0:
            time.sleep(remaining)

    @retry(
        retry=retry_if_exception_type((httpx.HTTPError, ValueError)),
        wait=wait_exponential(min=1, max=8),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def post(self, endpoint: str, data: dict[str, str]) -> httpx.Response:
        self._throttle()
        response = self._client.post(
            f"{self.base_url}/{endpoint}",
            data={
                **data,
                "email": self.email,
                "api_key": self._api_key,
                "tool": self.tool,
            },
        )
        self._last_request = time.monotonic()
        response.raise_for_status()
        return response

    @staticmethod
    def _cache_name(prefix: str, payload: dict[str, object]) -> str:
        serialized = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()
        return f"{prefix}_{hashlib.sha256(serialized).hexdigest()[:20]}.json"

    def search(
        self,
        query: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        max_records: int = 100,
        resume: bool = True,
    ) -> SearchResult:
        payload: dict[str, object] = {
            "query": query,
            "date_from": date_from,
            "date_to": date_to,
            "max_records": max_records,
        }
        cache_path = self.cache_dir / self._cache_name("search", payload)
        if resume and cache_path.exists():
            return SearchResult(**json.loads(cache_path.read_text(encoding="utf-8")))

        request_data = {
            "db": "pubmed",
            "term": query,
            "retmode": "json",
            "retmax": str(max_records),
            "usehistory": "y",
        }
        if date_from:
            request_data.update({"mindate": date_from, "datetype": "pdat"})
        if date_to:
            request_data.update({"maxdate": date_to, "datetype": "pdat"})

        result = self.post("esearch.fcgi", request_data).json()["esearchresult"]
        search_result = SearchResult(
            query=query,
            pmids=[str(value) for value in result.get("idlist", [])],
            total_count=int(result.get("count", 0)),
            date_from=date_from,
            date_to=date_to,
        )
        cache_path.write_text(
            json.dumps(asdict(search_result), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return search_result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True, help="PubMed query string")
    parser.add_argument("--date-from", help="Publication date lower bound")
    parser.add_argument("--date-to", help="Publication date upper bound")
    parser.add_argument("--max-records", type=int, default=100)
    parser.add_argument("--cache-dir", type=Path, default=Path("output/cache"))
    parser.add_argument("--output", type=Path, default=Path("output/pmids.json"))
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()

    with PubMedClient.from_environment(cache_dir=args.cache_dir) as client:
        result = client.search(
            args.query,
            date_from=args.date_from,
            date_to=args.date_to,
            max_records=args.max_records,
            resume=not args.no_resume,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(asdict(result), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Retrieved {len(result.pmids)} PMIDs (PubMed count: {result.total_count}).")


if __name__ == "__main__":
    main()
