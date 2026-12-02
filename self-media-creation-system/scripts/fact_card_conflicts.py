"""Project existing contradiction references for human confirmation."""


def unresolved_conflicts(facts):
    groups = {}
    if not isinstance(facts, list):
        return []
    for fact in facts:
        if not isinstance(fact, dict) or fact.get("status") in {"excluded", "superseded"}:
            continue
        evidence = fact.get("evidence_refs")
        if not isinstance(evidence, list):
            continue
        refs = [ref for ref in evidence if isinstance(ref, dict)]
        supporting = [
            ref for ref in refs
            if ref.get("ref_type") in {"source", "evidence", "claim"} and ref.get("usage_status") != "retired"
        ]
        for ref in refs:
            identifier = ref.get("ref_id")
            if (ref.get("ref_type") == "contradiction" and ref.get("usage_status") == "active"
                    and isinstance(identifier, str) and identifier):
                options = groups.setdefault(identifier, {})
                fact_id = fact.get("fact_id")
                key = fact_id if isinstance(fact_id, str) else None
                options[key] = {
                    "fact_id": key,
                    "text": fact.get("text"),
                    "evidence_refs": supporting,
                }
    return [
        {"contradiction_id": key, "status": "awaiting_human_resolution", "options": list(choices.values())}
        for key, choices in groups.items()
    ]
