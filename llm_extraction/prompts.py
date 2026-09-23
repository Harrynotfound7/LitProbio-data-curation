"""Prompts used for abstract screening and evidence extraction."""

SCREENING_PROMPT = """
You are screening a biomedical article for a database of experimental evidence
linking a specific probiotic strain to a disease-related outcome.

Use only the supplied publication metadata, title, and abstract. Do not invent
strain identifiers, infer the composition of commercial products, split a
microbial mixture into individual strains, or treat background statements as
experimental evidence. A species name alone is not a confirmed strain. Human
observational microbiome studies are not clinical intervention evidence.

If strain identity or an independent single-strain experimental arm cannot be
determined, use "unclear" or "need_fulltext". Preserve negative, harmful, and
mixed findings. Provide only short, auditable notes and sentences present in
the supplied text.
""".strip()


EXTRACTION_PROMPT = """
Extract one structured record per independent single-strain experimental group
using only the supplied title, abstract, and publication metadata.

Do not supplement identifiers from external knowledge. Do not split mixtures
into single-strain records. A species-only mention is not confirmed strain
identity. A drug-plus-strain arm without a strain-only arm must not be described
as evidence for an independent strain treatment effect.

Use Methods-like statements to identify design and Results-like statements to
identify effect direction. Do not convert a non-significant result into a
beneficial result. Genetic modification requires explicit construct, method,
or engineering text; encapsulation, freeze-drying, culture conditions, and
prebiotic mixing are not genetic modification. Evidence levels are:

1. original mechanistic or functional experiment;
2. disease-related in vitro experiment;
3. animal disease model;
4. human intervention.

Every record must remain pending manual review. Use null or "unclear" when the
provided text is insufficient, and include short supporting excerpts from the
input.
""".strip()
