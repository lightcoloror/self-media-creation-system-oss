"""Synthetic adapter for existing delivery tests; never a real listening receipt."""
import video_delivery as v


def bind_plan(manifest, save):
    plan=v.performance_template(manifest)
    for area in plan['areas'].values():
        area.update(decision='not_needed',reason='Synthetic short fixture has no additional cue in this area.')
    script=v.bound(manifest['script_ref']).read_text(encoding='utf-8-sig')
    quote=script.strip().splitlines()[0]
    plan['cues']=[dict(id='synthetic-focus',area='visual_focus',kind='cut',quote=quote,
        start_seconds=0,end_seconds=min(1,manifest['timeline']['duration_seconds']),
        intent='Preserve the synthetic outro distinction.',decision='Retain separate synthetic cut.',
        reason='Exercise the real binding checker without claiming human perception.',
        expected_result='The synthetic final review records separate outro meaning.',
        scope='Synthetic test only, not an actual content outcome.',
        source_ref=manifest['script_ref'],source_quote=quote,requires_change=True,
        before_ref=manifest['edited_media'])]
    plan['areas']['visual_focus'].update(decision='use',cue_ids=['synthetic-focus'])
    plan['feedback_dispositions']=[dict(id=r['id'],source_ref=r['ref'],decision=r['decision'],
        reason='Synthetic feedback is explicitly carried into the cue.',
        cue_ids=['synthetic-focus'] if r['decision']=='applied' else []) for r in manifest['facts']['feedback']]
    import purpose_continuity
    context=purpose_continuity.validate_context(v.bound(manifest['context_manifest_ref']))
    for row in context['feedback']:
        plan['feedback_dispositions'].append(dict(id='context:'+row['artifact_id'],
            source_ref={k:row['source'][k] for k in ('path','sha256')},decision='not_applicable',
            reason='Synthetic context-only feedback is outside this simulated shot.',cue_ids=[]))
    plan['pacing']['reason']='No viewers were tested; speed remains an untested production choice.'
    manifest['performance_plan_ref']=v.covers.reference(save(plan))
    return plan


def review(manifest, final_ref, save):
    value=v.performance_review_template(manifest,final_ref)
    plan=v.performance_plan(manifest)
    for row,cue in zip(value['observations'],plan['cues']):
        row.update(status='observed_as_planned',observation='Synthetic record only: separate outro retained.',
            change_note='Synthetic source-to-final fixture change; not real editing approval.')
        evidence=dict(video_ref=final_ref,cue_id=cue['id'],plan_sha256=value['plan_sha256'],
            start_seconds=cue['start_seconds'],end_seconds=cue['end_seconds'],
            observation=row['observation'],before_ref=cue['before_ref'],change_note=row['change_note'])
        row['after_evidence_ref']=v.covers.reference(save(evidence))
    return value
