"""Apply pilot exclusions to the new records before running them."""
from run_apibank_b30 import OUT,read,freeze
from collections import Counter

def select():
    reasons={}
    def reject(ids,why):
        for i in ids:reasons.setdefault(i,[]).append(why)
    reject([151,152,154,179,204,216],'credentials_missing_from_user')
    reject([159,239],'requested_time_not_supported_by_appointment_schema')
    reject([160],'price_requested_but_only_order_id_available')
    reject([163,235,236,237,293],'history_query_ignores_year')
    reject([167,272],'missing_date_or_time_anchor')
    reject([170,171,172,268,269],'device_id_schema')
    reject([175],'email_used_as_username_without_link')
    reject([184,185,186],'document_fallback')
    reject([192,193,194,195,196,197,289],'null_input_incompatible_with_validated_v1')
    reject([196,197,214,215,216,217],'unchanged_state')
    reject([200],'unlabelled_old_and_new_alarm_times')
    reject([213],'cancel_instead_but_reference_modifies_another_appointment')
    reject([225],'stock_year_mismatch')
    reject([230,252,296],'incomplete_reference')
    reject([236],'personal_history_ambiguous')
    reject([238,294],'missing_attendees_or_end_time')
    reject([239,240,241,242,243,244,258,295],'equivalent_padded_name_rejected')
    reject([253],'new_bank_and_token_databases_unlinked')
    reject([256,258],'missing_measurements')
    reject([267],'treatments_requested_but_only_descriptions_available')
    reject([271,272,286],'retrieval_mismatch')
    reject([276],'adult_child_split_missing')
    reject([287],'deletion_instead_of_reminder')
    reject([291,294,296],'missing_tool_discovery')
    reject([295],'patient_name_missing')
    review=read(OUT/'screen.json')
    assert len(review)==153
    extension={}
    audit={}
    for ep,r in review.items():
        idx=int(ep[3:])
        if 'unordered_measurements' in r['flags']:
            reject([idx],'equivalent_measurement_order_rejected')
        for item in r['audit']:
            if item['action']['name']=='Calculator':
                from apis.calculator import Calculator
                formula=item['action']['arguments']['formula']
                probe=Calculator().call('('+formula+')')
                if probe['output']==item['action']['output']:
                    reject([idx],'equivalent_parentheses_rejected')
        meta={k:r[k] for k in ('source','sha256','public_sha','steps')}
        audit[ep]=dict(**meta,excluded=reasons.get(idx,[]))
        if idx in reasons:continue
        assert all(a['score']=='pass' and a['action'].get('exception') is None and a['action']['output'] is not None for a in r['audit']),ep
        assert all(flag in ['no_change:'+s for s in ['ImageCaption','SpeechRecognition','Wiki','PlayMusic','ForgotPassword']] for flag in r['flags']),ep
        extension[ep]=meta
    freeze(OUT/'eligibility.json',audit)
    freeze(OUT/'extension.json',extension)
    print('kept',Counter(ep[:2] for ep in extension),'excluded',len(reasons),'points',sum(r['steps'] for r in extension.values()))
    print('retained',list(extension))

if __name__=='__main__':
    import sys
    from run_apibank_b30 import ROOT
    sys.path.insert(0,str(ROOT/'upstream/api-bank'))
    select()
