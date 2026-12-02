"""Synthetic cross-repository coverage for the demand evidence gates."""
import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import editorial_integrity as editorial
import plain_language_gate as plain
import topic_angle_decision as topic


def read_json(path):
    return json.loads(path.read_bytes())


def input_doc(source_type="search-query"):
    value = read_json(ROOT / "fixtures/topic-angle-decision-v2/synthetic.input.json")
    value["material"].update(source_type=source_type, case_truth_status="not-applicable")
    return value


def proof(**overrides):
    return {"topic_kind": "search_seo", "evidence_mode": "verified_search",
            "dropdown_matched": True, "organic_post_count": 3,
            "query": "Synthetic notebook organization", **overrides}


def confirmed(value):
    value["human_review"] = {"status": "confirmed", "reviewer": "human",
                             "decision_confirmed": True, "notes": "Synthetic human decision fixture."}


@pytest.mark.parametrize("source_type", ["search-query", "existing-draft"])
@pytest.mark.parametrize("outcome", ["continue", "supplement"])
def test_search_and_existing_draft_need_proof(source_type, outcome):
    value = input_doc(source_type)
    value["framework_decision"].update(
        outcome=outcome,
        missing_material=["Synthetic source to verify"] if outcome == "supplement" else [],
    )
    with pytest.raises(topic.TopicAngleError) as error:
        topic.create_receipt_from_value(value)
    assert error.value.code == "demand_proof_missing"


@pytest.mark.parametrize(("changes", "code"), [
    ({"evidence_mode": "platform_ai_only"}, "search_demand_unverified"),
    ({"evidence_mode": "user_real_question", "topic_kind": "direct_question"}, "search_demand_unverified"),
    ({"dropdown_matched": False}, "search_demand_dropdown_unmatched"),
    ({"organic_post_count": 2}, "search_demand_insufficient_organic_posts"),
    ({"organic_post_count": 0}, "demand_proof_contradictory"),
])
def test_search_demand_fails_closed(changes, code):
    value = input_doc()
    value["framework_decision"]["demand_proof"] = proof(**changes)
    with pytest.raises(topic.TopicAngleError) as error:
        topic.create_receipt_from_value(value)
    assert error.value.code == code


def test_fact_card_consumers_use_the_same_explicit_proof(tmp_path):
    topic_definition = read_json(topic.SCHEMA_V2)["$defs"]["demand_proof"]
    studio_definition = read_json(plain.FACT_CARD_SCHEMA)["$defs"]["demand_proof"]
    assert topic_definition == studio_definition

    value = input_doc("existing-draft")
    value["framework_decision"]["demand_proof"] = proof()
    assert topic.continuation(topic.create_receipt_from_value(value))["may_continue"] is False
    confirmed(value)
    next_step = topic.continuation(topic.create_receipt_from_value(value))
    assert next_step["may_continue"] is True
    assert next_step["demand_proof"] == proof()

    card = read_json(ROOT / "fixtures/plain-language-gate-v1/locked-fact-card.json")
    card["demand_proof"] = copy.deepcopy(next_step["demand_proof"])
    path = tmp_path / "fact.json"

    def save():
        path.write_text(json.dumps(card), encoding="utf8")

    save()
    assert plain.validate_fact_card_lock(path)[1]["demand_proof"] == proof()
    assert editorial.check_fact_card(path)["locked"] is True

    card["demand_proof"]["evidence_mode"] = "platform_ai_only"
    save()
    with pytest.raises(plain.PlainLanguageError) as rejected:
        plain.validate_fact_card_lock(path)
    assert rejected.value.code == "search_demand_unverified"
    with pytest.raises(editorial.author.AuthorWritingError) as editorial_rejected:
        editorial.check_fact_card(path)
    assert editorial_rejected.value.code == "editorial_search_demand_unverified"

    card["demand_proof"] = proof()
    card["canonical_status"] = "draft"
    save()
    with pytest.raises(plain.PlainLanguageError) as still_unlocked:
        plain.validate_fact_card_lock(path)
    assert still_unlocked.value.code == "fact_card_not_locked_for_draft"


def test_explicit_non_search_memo_can_continue_after_normal_confirmation():
    value = input_doc("existing-draft")
    value["framework_decision"]["demand_proof"] = proof(
        topic_kind="opinion_or_memo", evidence_mode="platform_ai_only",
        dropdown_matched=False, organic_post_count=0, non_search_override_confirmed=True,
    )
    assert topic.continuation(topic.create_receipt_from_value(value))["may_continue"] is False
    confirmed(value)
    assert topic.continuation(topic.create_receipt_from_value(value))["may_continue"] is True
