"""Offline reference replay for the unsampled L1 and L2 records."""
import csv,json
from collections import Counter
from run_apibank_b30 import OUT,ROOT,episode,read,save,points,digest,native,freeze,pilot
from routerlab.apibank.validated import Validated,gold_call,render
from audit_apibank_etp import READS
from validate_apibank import mutations

def review():
    samples=ROOT/'upstream/api-bank/lv1-lv2-samples'
    pilot.groups()
    seen={r["source"] for r in read(pilot.BASE/'manifests/apibank_jev_s42.json')['episodes']}
    files=[]
    for f in sorted(samples.glob('*/*.jsonl')):
        source=f.relative_to(samples).as_posix()
        rows=[json.loads(s) for s in f.read_text(encoding='utf8').splitlines()]
        names={r['api_name'] for r in rows if r['role']=='API'}
        if source not in seen and names and not names.intersection({'Translate','Dictionary'}):
            files.append((f,source,rows))
    assert len(files)==153
    review={}
    with native(ROOT) as (catalog,_):
        judge=Validated(catalog)
        for i,(f,source,rows) in enumerate(files,150):
            level=int(f.parent.name[6])
            ep=f'L{level}-{i:03}'
            ps=list(points(ep,level,rows))
            t=episode.public(ps,catalog)
            env=episode.Environment(level,t)
            flags=[]
            audit=[]
            for p in ps:
                name=p.target['api_name']
                args=p.target['param_dict']
                call=gold_call(p)
                a=env.act(call)
                if a.get('exception') or a.get('output') is None:flags.append('execution:'+str(a.get('exception')))
                if name not in READS and a.get('before')==a.get('after'):flags.append('no_change:'+name)
                checks=Counter()
                try:
                    score=judge(p,call)['reason']
                    if score!='pass':flags.append(score)
                    if score=='pass':
                        for case,test in mutations(p,'invalid_token'):
                            s=judge(p,test)
                            checks[s['reason']]+=1
                            if s['correct']:flags.append('mutation:'+case)
                        if name=='RecordHealthData':
                            fields=p.target['result']['input']
                            rev=dict(fields,health_data=fields['health_data'][::-1])
                            if judge(p,render(name,rev))['correct'] is False:flags.append('unordered_measurements')
                except Exception as exc:
                    score=type(exc).__name__+':'+str(exc)[:100]
                    flags.append(score)
                audit.append(dict(key=p.key,call=call,score=score,controls=checks,action=a))
            review[ep]=dict(source=source,sha256=digest(f.read_bytes()),public_sha=episode.fingerprint(t),
                            steps=len(ps),flags=flags,user=t['user'],audit=audit)
            if i%25==0: print(i,flush=True)
    save(OUT/'screen.json',review)
    print(Counter(f for r in review.values() for f in r['flags']))
if __name__=='__main__':review()
