"""Example non-secret configuration for the demonstration pipeline."""

PUBMED_QUERY = """
("Probiotics"[MeSH Terms] OR probiotic*[Title/Abstract]
 OR "live biotherapeutic"[Title/Abstract])
AND (treatment[Title/Abstract] OR therapeutic[Title/Abstract]
 OR intervention[Title/Abstract])
NOT (Review[Publication Type] OR Meta-Analysis[Publication Type]
 OR Systematic Review[Publication Type] OR Editorial[Publication Type]
 OR Guideline[Publication Type] OR protocol[Title])
"""

DATE_FROM = None
DATE_TO = None
MAX_RECORDS = 20
BATCH_SIZE = 100
OUTPUT_DIR = "output"
RUN_QWEN_EXTRACTION = False
