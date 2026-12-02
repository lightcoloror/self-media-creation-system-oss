"""Check declared demand evidence without collecting or certifying it."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator


_TOPIC_SCHEMA = Path(__file__).resolve().parents[1] / "schemas" / "topic-angle-decision.v2.schema.json"
_PROOF = Draft202012Validator(json.loads(_TOPIC_SCHEMA.read_bytes())["$defs"]["demand_proof"])


class DemandProofError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def validate_declared_demand(proof: object, *, proceeding: bool, search_evidence_required: bool = False) -> None:
    if not _PROOF.is_valid(proof):
        raise DemandProofError("demand_proof_invalid", "Use the defined demand_proof fields and types.")

    mode, kind = proof["evidence_mode"], proof["topic_kind"]
    posts = proof["organic_post_count"]
    if mode == "verified_search" and posts == 0:
        raise DemandProofError("demand_proof_contradictory", "Verified search cannot report zero organic posts.")
    if not proceeding:
        return

    memoir = kind == "opinion_or_memo" and proof.get("non_search_override_confirmed") is True
    if mode == "verified_search" or kind == "search_seo" or (search_evidence_required and not memoir):
        if mode != "verified_search":
            raise DemandProofError("search_demand_unverified", "Verify organic search demand before advancing this topic.")
        if proof["dropdown_matched"] is not True:
            raise DemandProofError("search_demand_dropdown_unmatched", "Verify native search suggestions match the question.")
        if posts < 3:
            raise DemandProofError("search_demand_insufficient_organic_posts", "Verify at least three matching organic user posts.")
    elif mode == "platform_ai_only" and not memoir:
        raise DemandProofError("platform_ai_not_demand_proof", "An AI answer alone does not establish audience demand.")
    elif mode == "hypothesis" and not memoir:
        raise DemandProofError("demand_hypothesis_unconfirmed", "Verify the hypothesis or record an explicit non-search memo decision.")
