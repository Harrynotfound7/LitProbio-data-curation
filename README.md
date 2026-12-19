# LitProbio Data Curation Pipeline

This repository contains the main scripts used for literature retrieval and
LLM-assisted structured information extraction during the construction of the
**LitProbio: a literature-curated database of probiotic characteristics and disease associations**.

The code is provided to document the principal literature-processing methods.
It is not intended to reproduce the complete LitProbio database or every
curation step used by the project.

## Overview

```text
PubMed retrieval
        ↓
Literature metadata collection
        ↓
Initial screening
        ↓
Qwen-assisted information extraction
        ↓
Structured records
        ↓
Manual review and database curation
```

## Repository structure

```text
LitProbio-data-curation/
├── README.md
├── LICENSE
├── requirements.txt
├── .gitignore
├── config.example.py
├── pubmed/
│   ├── pubmed_search.py
│   └── pubmed_fetch.py
├── llm_extraction/
│   ├── qwen_extraction.py
│   ├── prompts.py
│   └── schema.py
└── examples/
    └── run_pipeline.py
```

## Literature retrieval

The scripts in `pubmed/` use the NCBI Entrez E-utilities API to search PubMed
and retrieve article metadata in batches. The metadata parser collects fields
such as PMID, DOI, title, abstract, journal, publication year, authors,
publication types, MeSH terms, and keywords.

Requests use local caching, timeouts, rate limiting, and retry logic. Retrieved
XML and generated metadata files are written to ignored output directories and
are not part of this repository. A small deterministic screening step can flag
reviews, meta-analyses, editorials, guidelines, protocols, and records without
usable titles or abstracts.

## LLM-assisted information extraction

The scripts in `llm_extraction/` use Qwen through the DashScope
OpenAI-compatible API. Titles, abstracts, and publication metadata can be
screened and transformed into structured records describing:

- probiotic species and strain;
- disease or disease model;
- experimental model and host;
- engineering status;
- treatment evidence and effect direction;
- evidence level; and
- publication information.

The LLM was used as an information extraction assistant. Model responses were
constrained by Pydantic schemas and were subsequently subjected to manual
review and/or rule-based validation. Model output was not directly treated as
validated biological evidence. The prompts instruct the model not to invent
strain identifiers, split microbial mixtures into single strains, or infer
unsupported treatment effects.

## Strain information curation

Additional strain-level and species-level phenotypic information was curated
from established microbial databases and publicly accessible reference
resources, including BacDive and related microbial resources. These sources
were used to supplement taxonomic and phenotypic attributes such as taxonomy,
isolation source, Gram staining, oxygen requirement, morphology, growth
conditions, and culture medium.

The automated procedures used for those supplementary resources are outside
the scope of this repository.

## Installation

Python 3.10 or later is recommended.

```bash
python -m pip install -r requirements.txt
```

Copy the example configuration and edit only non-secret settings if needed:

```bash
cp config.example.py config.py
```

## Configuration

Set credentials as environment variables. Never place credentials in source
files or commit them to version control.

```text
NCBI_EMAIL=your_contact_email
NCBI_API_KEY=your_ncbi_api_key
QWEN_API_KEY=your_dashscope_api_key
```

`QWEN_MODEL` may optionally be set to select an available Qwen model. The
example configuration also contains the PubMed query, date range, batch size,
and output directory used by the demonstration script.

## Usage

After creating `config.py`, run the compact example from the repository root:

```bash
python -m examples.run_pipeline
```

The PubMed and Qwen modules also provide command-line help:

```bash
python -m pubmed.pubmed_search --help
python -m pubmed.pubmed_fetch --help
python -m llm_extraction.qwen_extraction --help
```

Start with a small `MAX_RECORDS` value. API use may be subject to NCBI and
DashScope terms, rate limits, and charges.

## Data availability

No research dataset is included in this repository.

The LitProbio dataset is distributed separately through the project website
and/or a public research data repository. Generated PubMed records, model
responses, intermediate files, PDFs, spreadsheets, and final database tables
must not be committed to this code repository.

## Limitations

This repository documents only the principal PubMed retrieval and
LLM-assisted extraction steps. It does not include the complete database,
manual curation records, knowledge-graph construction, website code, or the
full automation used for supplementary microbial-resource curation.

## Citation

If you use this code, please cite the LitProbio database article.

Full citation details will be added after publication.

## License

This code is released under the MIT License. See `LICENSE`.
