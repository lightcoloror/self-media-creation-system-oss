# Search demand evidence

Use `material.source_type: search-query` for an active search topic and `existing-draft` when reworking an earlier draft. Before advancing either route to research or drafting, record the platform’s own search suggestions and check the top ten results for at least three organic posts about the same question. Check comments for recurring questions and record short observations in `real_comment_samples`.

Add the evidence to `framework_decision.demand_proof` when preparing the topic input. For confirmed search demand, use `topic_kind: search_seo`, `evidence_mode: verified_search`, `dropdown_matched: true` and the observed `organic_post_count`. When organic evidence is missing, use a return or defer outcome. A creator who explicitly chooses to continue with a non-search opinion or memo can use `topic_kind: opinion_or_memo` and `non_search_override_confirmed: true`. The regular human review still applies. Platform AI answers alone do not count as organic evidence.

After initializing the public toolchain, run these commands from the repository root. Replace `topic.input.json` with your topic input.

```sh
python self-media-creation-system/scripts/topic_angle_decision.py create --input topic.input.json --output self-media-creation-system/.runtime/my-topic.json
python self-media-creation-system/scripts/topic_angle_decision.py next-step --receipt self-media-creation-system/.runtime/my-topic.json --stage research
```

Carry the returned `demand_proof` into the top-level field of the Studio content fact card. Use the Studio revision pinned in the public toolchain. Both draft checks validate any proof present on the card. Cards still need the creator's fact confirmation and `canonical_status: locked_for_draft` before drafting. The checks validate the supplied record. Use the platform to collect and verify the evidence.
