"""Pydantic schemas for screening and structured evidence extraction."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


TriState = Literal["true", "false", "unclear"]
EvidenceLevel = Literal[1, 2, 3, 4, "unclear"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScreeningResult(StrictModel):
    is_original_experimental: TriState
    has_specific_microbe_experiment: TriState
    has_disease_target: TriState
    is_single_strain_candidate: TriState
    is_observational_only: TriState
    screening_decision: Literal["include", "exclude", "need_fulltext", "uncertain"]
    likely_evidence_level: EvidenceLevel
    strain_mentions: list[str] = Field(default_factory=list)
    disease_mentions: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    supporting_sentences: list[str] = Field(default_factory=list)
    review_note: str


class PublicationInformation(StrictModel):
    pmid: str
    title: str | None = None
    journal: str | None = None
    publication_year: int | None = None


class StructuredEvidence(StrictModel):
    publication: PublicationInformation
    probiotic_species: str | None = None
    strain_designation: str | None = None
    full_strain_name: str | None = None
    strain_identity_status: Literal["confirmed", "probable", "species_only", "unclear"]
    disease: str | None = None
    experimental_model: str | None = None
    host_species: str | None = None
    engineering_status: Literal["modified", "unmodified", "unclear"]
    engineering_description: str | None = None
    treatment_evidence: str | None = None
    evidence_level: EvidenceLevel
    relation_type: Literal[
        "treatment",
        "prevention",
        "symptom_relief",
        "adjunctive_only",
        "mechanistic_support",
        "unclear",
    ]
    effect_direction: Literal[
        "beneficial",
        "no_significant_effect",
        "harmful",
        "mixed",
        "unclear",
    ]
    supporting_text: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    fields_requiring_manual_review: list[str] = Field(default_factory=list)
    review_status: Literal["pending_review"] = "pending_review"


class ExtractionResponse(StrictModel):
    records: list[StructuredEvidence] = Field(default_factory=list)
