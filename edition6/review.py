"""Verify the consistency of externally supplied decisions. Never grants authority."""
import json
import re
from hashlib import sha256
from pathlib import Path
import sys
from copy import deepcopy
from check import read, require, digest


def validate(request, packet, revision, archive, authors):
    s=request['subject']
    require(s==packet['subject'] and s['revision']==revision and
            s['repository']=='zarc-labs/OAIF' and isinstance(s['version'],str)
            and re.fullmatch(r'\d+\.\d+\.\d+',s['version']) and s['tag']=='v'+s['version']
            and s['version'].startswith('6.') and s['archive']=='OAIF-'+s['version']+'.zip','SCOPE')
    require(s['event']=='push' and s['ref']=='refs/heads/main','MAIN_PUSH')
    require(sha256(archive).hexdigest()==s['sha256'],'ARCHIVE')
    require(packet['unresolvedObjections']==[],'OBJECTIONS')
    reviewers=set()
    for entry in packet['independentReview']:
        person=decision(entry,s)
        require(person not in authors and person not in reviewers and entry['conflictFree'] is True,'CONFLICT')
        reviewers.add(person)
    require(len(reviewers)>=2,'QUORUM')
    decision(packet['rights'],s)
    decision(packet['owner'],s)
    require(packet['owner']['reviewsDigest']==digest([packet['independentReview'],packet['rights']]),'ORDER')


def decision(entry,subject):
    require(isinstance(entry,dict) and entry.get('decision')=='approved','DECISION')
    require(entry.get('subjectDigest')==digest(subject),'BINDING')
    for key in ('identity','organization','evidence','date','authority'):
        require(isinstance(entry.get(key),str) and entry[key].strip(),'RECORD')
    return entry['identity'].casefold().strip()


def tests():
    sha='a'*40
    payload=b'synthetic-test'
    subject=dict(repository='zarc-labs/OAIF',tag='v6.0.0',version='6.0.0',revision=sha,
                 event='push',ref='refs/heads/main',archive='OAIF-6.0.0.zip',
                 sha256=sha256(payload).hexdigest())
    def fake(name):
        return dict(identity=name,organization='fixture',authority='test',date='fixture',
                    decision='approved',subjectDigest=digest(subject),evidence='test',conflictFree=True)
    req={'subject':subject}
    packet=dict(subject=subject,independentReview=[fake('A'),fake('B')],rights=fake('C'),
                owner=fake('D'),unresolvedObjections=[])
    packet['owner']['reviewsDigest']=digest([packet['independentReview'],packet['rights']])
    validate(req,packet,sha,payload,{'author'})
    for code in ['MAIN_PUSH','ARCHIVE','QUORUM','CONFLICT','ORDER','OBJECTIONS','DECISION','BINDING','SCOPE',
                 'SCOPE_TAG','SCOPE_BAND','SCOPE_ARCHIVE','SCOPE_SHAPE']:
        q=deepcopy(packet)
        r=deepcopy(req)
        if code=='MAIN_PUSH':
            r['subject']['ref']=q['subject']['ref']='refs/heads/IF_6_0_0'
        if code=='QUORUM': q['independentReview'].pop()
        if code=='CONFLICT': q['independentReview'][0]['identity']='author'
        if code=='ORDER': q['rights']['date']='changed'
        if code=='OBJECTIONS': q['unresolvedObjections']=['open']
        if code=='DECISION': q['rights']=None
        if code=='BINDING': q['owner']['subjectDigest']='other'
        if code=='SCOPE_TAG':
            r['subject']['tag']=q['subject']['tag']='6.0.1'
        if code=='SCOPE_BAND':
            r['subject'].update(version='7.0.0',tag='v7.0.0',archive='OAIF-7.0.0.zip')
            q['subject'].update(version='7.0.0',tag='v7.0.0',archive='OAIF-7.0.0.zip')
        if code=='SCOPE_ARCHIVE':
            r['subject']['archive']=q['subject']['archive']='OAIF-6.0.1.zip'
        if code=='SCOPE_SHAPE':
            r['subject'].update(version='6.0.0-beta',tag='v6.0.0-beta',archive='OAIF-6.0.0-beta.zip')
            q['subject'].update(version='6.0.0-beta',tag='v6.0.0-beta',archive='OAIF-6.0.0-beta.zip')
        expected='SCOPE' if code.startswith('SCOPE_') else code
        try:
            validate(r,q,'other' if code=='SCOPE' else sha,b'' if code=='ARCHIVE' else payload,{'author'})
        except ValueError as exc:
            require(str(exc)==expected,code)
        else:
            raise ValueError('FALSE_ACCEPT_'+code)
    print('Synthetic decision consistency test and thirteen refusals passed')


if __name__=='__main__':
    if sys.argv[1:]==['test']:
        tests()
    else:
        folder,packet,revision,authors=sys.argv[1:]
        root=Path(folder)
        author_ids=read(authors)
        require(isinstance(author_ids,list) and author_ids and all(isinstance(a,str) and a.strip() for a in author_ids),'AUTHORS')
        request=read(root/'review-request.json')
        archive_name=Path(str(request['subject'].get('archive',''))).name
        require(archive_name==request['subject'].get('archive'),'SCOPE')
        validate(request,read(packet),revision,(root/archive_name).read_bytes(),
                 {a.casefold().strip() for a in author_ids})
        print('Records consistent. Verify run success, reviewer identities, evidence and authority separately.')
