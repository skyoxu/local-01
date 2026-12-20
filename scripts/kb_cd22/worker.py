# A sealed, one-document worker. Local 04 reader and ranking are loaded from the pinned ZIP.
import bisect
from collections import defaultdict
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.kb_replay.worker import seal, emit, receive
from scripts.kb_cd22.gate import HEADER, VIEW, sha, check, items, encode


class Selection(dict):
    # Keep all nodes addressable; restrict only the exhaustive ranking loop to possible hits.
    def items(self):
        for ref in self.selection:
            yield ref, self[ref]


class CandidateIndex:
    # English terms require whole tokens, Han terms allow substrings, and complete queries
    # may match a summary substring. Include all comparands for editorial overrides.
    def __init__(self, engine, norm):
        self.norm = norm
        self.engine = engine
        self.index = defaultdict(set)
        self.words = defaultdict(set)
        self.han = defaultdict(set)
        self.starts = []
        self.refs = []
        pieces = []
        length = 0
        for ref, node in engine.nodes.items():
            if node['level'] != 'L2':
                continue
            terms = [node['title'],node['id'],*node['aliases'],*node.get('translations',[])]
            for parent in engine.search_terms.get(ref,()):
                terms.extend([parent['title'],*parent['translations']])
            for value in terms:
                token=norm(value)
                if not token:
                    continue
                if re.search('[\u3400-\u9fff]',token):
                    self.han[token].add(ref)
                else:
                    self.index[token.split()[0]].add(token)
                    self.words[token].add(ref)
            text=norm(node['summary'])+'\0'
            self.starts.append(length)
            self.refs.append(ref)
            pieces.append(text)
            length+=len(text)
        self.context=''.join(pieces)
        engine.nodes=Selection(engine.nodes)

    def select(self,text):
        q=self.norm(text)
        nodes=set(self.engine.comparands)
        padded=' '+q+' '
        for word in set(q.split()):
            for term in self.index.get(word,()):
                if ' '+term+' ' in padded:
                    nodes.update(self.words[term])
        if re.search('[\u3400-\u9fff]',q):
            for term, refs in self.han.items():
                if term in q:
                    nodes.update(refs)
        if len(re.findall('[a-z]{3,}',q))>=2:
            pos=self.context.find(q)
            while pos>=0:
                nodes.add(self.refs[bisect.bisect_right(self.starts,pos)-1])
                pos=self.context.find(q,pos+1)
        self.engine.nodes.selection=sorted(nodes)


def evaluate(engine, index, req):
    index.select(req['text'])
    response=engine.run(dict(HEADER,items=[req]))
    check(response['status']=='batch','batch')
    r=response['items'][0]
    check(r['id']==req['id'] and r['status'] in ('zero_hit','hit','multiple'),'invalid reply')
    return r


def compact(r):
    return [r['total'],r['comparison'],[[m['node']['ref'],m['matched'],m['comparison']['relation'],
            [t for t in m['node']['linked'] if ENGINE.nodes[t]['level']=='L1']] for m in r['matches']]]


def main():
    global ENGINE
    root=Path.cwd()
    sys.path.insert(0,str(root))
    from reader22 import ScopedReader, norm, parse
    raw=(root/'view.json').read_bytes()
    check(sha(raw)==VIEW,'pinned view')
    v=parse(raw)
    check(v['mode']=='evaluation' and v['catalog_version']=='2026.12.3','wrong bundle')
    ENGINE=ScopedReader(v,root)
    index=CandidateIndex(ENGINE,norm)
    denied=seal()
    data=receive()
    if 'check' in data:
        result=[evaluate(ENGINE,index,x) for x in data['check']]
        check(not denied,'ambient access')
        emit('verified',sha(encode(result)))
        return
    result={}
    for arm in data['order']:
        profile='D' if arm=='D' else 'C'
        start=time.perf_counter()
        queries=items(data['details' if arm=='E' else 'groups'],profile)
        output=[compact(evaluate(ENGINE,index,x)) for x in queries]
        result[arm]=dict(rows=output,seconds=time.perf_counter()-start)
    check(not denied,'ambient access')
    emit('results',result)


if __name__=='__main__':
    main()
