"""Keep rough-cut acceptance and encoded final timing independently bound."""
import copy
import math
import rough_cut_checks as checks


SCHEMA = 'self-media.final-timeline.v1'


def check(manifest, final, validate):
    reference = manifest.get('final_timeline_ref')
    if not reference:
        # Older, timing-preserving render routes retain their original contract.
        return validate(manifest['timeline'], final)
    plan = checks.load(checks.bound(reference))
    if (plan.get('schema') != SCHEMA or plan.get('candidate') != final
            or plan.get('source_media') != manifest['edited_media']):
        raise ValueError('final_timeline_media_or_source_changed')
    checks.bound(final)
    checks.bound(plan['source_media'])
    basis_ref = plan['edit_plan_ref']
    basis = checks.load(checks.bound(basis_ref))
    if basis.get('accepted_rough_input') != manifest['edited_media']:
        raise ValueError('final_timeline_edit_plan_rough_source_changed')
    receipt_ref = plan['edit_render_receipt_ref']
    registered = [*manifest.get('render_chain_refs', []), manifest.get('render_receipt_ref')]
    if receipt_ref not in registered:
        raise ValueError('final_timeline_edit_render_not_in_current_render_chain')
    receipt = checks.load(checks.bound(receipt_ref))
    checks._mvp().validate_ffmpeg_execution_receipt(receipt)
    inputs = [row.get('artifact', {}) for row in receipt['inputs']]
    if not all(any(all(item.get(k) == v for k, v in ref.items()) for item in inputs)
               for ref in (basis_ref, plan['source_media'])):
        raise ValueError('final_timeline_edit_plan_not_a_render_input')
    args = receipt['command']
    if '-filter_complex' not in args:
        raise ValueError('final_timeline_explicit_trim_and_atempo_render_required')
    graph = args[args.index('-filter_complex') + 1]
    expected, cursor = [], 0.0
    for i, row in enumerate(basis['segments']):
        a, b, speed = (row[key] for key in ('start', 'end', 'speed'))
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (a,b,speed)):
            raise ValueError('final_timeline_finite_edit_values_required')
        if not 0 <= a < b or speed <= 0 or abs(row['target'] - cursor) > .001:
            raise ValueError('final_timeline_edit_plan_gap_or_invalid_speed')
        for expression in (f'[src{i}]trim=start={a}:end={b},setpts=(PTS-STARTPTS)/{speed}',
                           f'[aud{i}]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,atempo={speed}'):
            if expression not in graph:
                raise ValueError('final_timeline_map_disagrees_with_executed_render')
        target_end = cursor + (b-a) / speed
        expected.append(dict(id=f'final-{i+1:03}', source_ref=plan['source_media'], source_start=a, source_end=b,
                             target_start=cursor, target_end=target_end, speed=speed, purpose=row['name']))
        cursor = target_end
    actual = plan['timeline']['segments']
    if expected != actual:
        raise ValueError('final_timeline_map_disagrees_with_edit_plan')
    result = validate(plan['timeline'], final)
    return dict(result, source_media=plan['source_media'], edit_plan_ref=basis_ref,
                timeline_ref=reference, edit_render_receipt_ref=receipt_ref)


def subtitle_check(manifest, validator):
    config = manifest['final_subtitles']
    media = checks.load(checks.bound(manifest['final_timeline_ref']))['candidate']
    _, refs = checks.vkp_transcript(media, checks.bound(config['vkp_run_ref']))
    snapshot = copy.deepcopy(manifest)
    snapshot['edited_media'] = media
    snapshot['timeline'] = checks.load(checks.bound(manifest['final_timeline_ref']))['timeline']
    snapshot['subtitles'] = config
    # Current ASR cannot be replaced by a reviewed cue list from another clock.
    observations = checks.load(checks.bound(config['asr_ref']))
    if observations.get('source_vkp_raw_ref') != refs[1]:
        raise ValueError('final_subtitles_current_encoded_vkp_source_required')
    import video_delivery
    return validator(snapshot, video_delivery.validate_timeline(snapshot['timeline'], media))
