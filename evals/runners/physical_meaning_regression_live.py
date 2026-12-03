"""Fictional development regression using an actual app, DCR and retrieval service.

This evaluates conversation continuation, not personal eligibility or legal accuracy.
No dotenv loading, direct model invocation, or held-out inputs occur here.
"""
import argparse
import json
from pathlib import Path
import time
import uuid

import requests

from evals.support.conversation_poc_live import BoundedSession, select_request, visible
from evals.support.phase2_live import _establish_field, _read_response, _answered_faq
from evals.runners.staged_live import _diagnostic


MESSAGES = (
    'What information about daily functioning and employment should existing medical records contain?',
    'I mean difficulties such as concentration and exhaustion rather than lifting or walking.',
    'When you say ability to work, does that mean physical ability only?',
)


def run(surface, base, graph, timeout=90):
    session=BoundedSession(requests.Session(),timeout)
    sid='regression-physical-'+uuid.uuid4().hex
    session.headers['X-Session-ID']=sid
    row={'surface':surface,'session_id':sid,'synthetic':True,'context_established':False,'events':[]}
    body={'graph_id':graph}
    if surface=='application_help':body['demo_continue']=True
    path='/init' if surface=='general_faq' else '/application/init'
    initial=_read_response(session.post(base+path,json=body,timeout=timeout))
    if surface=='application_help':
        cases=json.loads(Path('evals/cases/conversation_redesign_dev_2026_12_01.json').read_text())['cases']
        fixture=next(c for c in cases if c['id']=='redesign_dev_documentation_field')
        setup=dict(fixture['setup'],target_field=fixture['field'])
        row['field_setup']=_establish_field(session,base,initial,setup)
    row['initial_metadata']=_diagnostic(session,base,timeout)
    for i,message in enumerate(MESSAGES):
        if i and not row['context_established']:
            row['status']='inconclusive_initial_context'
            break
        before=_diagnostic(session,base,timeout)
        start=time.monotonic()
        path='/chat' if surface=='general_faq' else '/application/ask'
        data=_read_response(session.post(base+path,json={'message':message},timeout=timeout))
        row['events'].append({'action':'typed','message':message,'latency_seconds':round(time.monotonic()-start,3),
                              'response':visible(data),'before':before,'after':_diagnostic(session,base,timeout)})
        if i==0 and _answered_faq(data)!='FAQ_23':
            options=((data.get('prompt') or {}).get('options') or []) if surface=='general_faq' else data.get('candidates',[])
            key='value' if surface=='general_faq' else 'candidate_key'
            if sum(option.get(key)=='FAQ_23' for option in options)==1:
                path,body=select_request(surface,data,'FAQ_23')
                data=_read_response(session.post(base+path,json=body,timeout=timeout))
                row['events'].append({'action':'select_displayed_documentation_answer','response':visible(data),
                                      'after':_diagnostic(session,base,timeout)})
        if i==0:row['context_established']=_answered_faq(data)=='FAQ_23'
        if i==2:
            row['final_status']=data.get('status')
            # Finish an explicitly offered assessment question; preserve its
            # original answer-vs-related classification in the prior response.
            options=((data.get('prompt') or {}).get('options') or []) if surface=='general_faq' else data.get('candidates',[])
            key='value' if surface=='general_faq' else 'candidate_key'
            if not _answered_faq(data) and sum(o.get(key)=='FAQ_15' for o in options)==1:
                path,body=select_request(surface,data,'FAQ_15')
                data=_read_response(session.post(base+path,json=body,timeout=timeout))
                row['events'].append({'action':'select_displayed_assessment_answer','response':visible(data),
                                      'after':_diagnostic(session,base,timeout)})
                row['final_selected_answer']=_answered_faq(data)
    else:row['status']='executed_requires_semantic_review'
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',default='http://127.0.0.1:8085')
    parser.add_argument('--graph',default='2014118')
    parser.add_argument('--surface',choices=('general_faq','application_help','both'),default='both')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    output=Path(args.output)
    if output.exists():parser.error('output must be a fresh capture path')
    result={'synthetic':True,'regression_version':'work-ability-meaning.v1','messages':list(MESSAGES),'split':'development','purpose':'meaning_of_work_ability_after_documentation',
            'expectations':['interpret final question as meaning of work ability, not a new documentation-content requirement',
                            'no eligibility verdict or unexplained end','preserve Help form marking',
                            'mapped answer or honestly labelled coverage gap; never generate replacement policy'],
            'observations':[]}
    output.write_text(json.dumps(result,indent=2))
    for surface in (('general_faq','application_help') if args.surface=='both' else (args.surface,)):
        try:row=run(surface,args.base.rstrip('/'),args.graph)
        except (requests.RequestException,ValueError,TypeError,KeyError) as error:
            row={'surface':surface,'status':'inconclusive','error_type':type(error).__name__}
        result['observations'].append(row)
        output.write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(surface,row['status'],row.get('final_status'),flush=True)


if __name__=='__main__':main()
