"""Independent scalar arithmetic and CPU-only regression tests."""
import math
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from va.common import raw, sha
from . import core
from .storage import publish, retained


def independent(nodes, pairs, rows):
    """No shared metric kernel; explicit binary density and receiver sets."""
    m={r['entity_id']:r['service_id'] for r in rows}; groups={s:{u for u in nodes if m[u]==s} for s in sorted(set(m.values()))}
    edges={(u,v):n for u,v,n in pairs if u!=v}; k=len(groups)
    within=[]; between=[]
    for s,A in groups.items():
        within.append(sum((u,v) in edges for u in A for v in A)/(len(A)**2))
        for t,B in groups.items():
            if s!=t: between.append(sum((u,v) in edges for u in A for v in B)/(len(A)*len(B)))
    intra=math.fsum(within)/k; inter=math.fsum(between)/(k*(k-1))
    T=math.fsum(1+math.log(n) for n in edges.values()); B=math.fsum(1+math.log(n) for (u,v),n in edges.items() if m[u]!=m[v])
    R=len({v for u,v in edges if m[u]!=m[v]})
    # Alternative whole-matrix formulation of undirected modularity.
    w={(u,v):1+math.log(n) for (u,v),n in edges.items()}
    a={(u,v):w.get((u,v),0)+w.get((v,u),0) for u in nodes for v in nodes if u!=v}
    d={u:math.fsum(a.get((u,v),0) for v in nodes) for u in nodes}
    M=math.fsum(a.get((u,v),0)-d[u]*d[v]/(2*T) for u in nodes for v in nodes if m[u]==m[v])/(2*T) if T else None
    return dict(SM=intra-inter,Static_ICP=B/T if T else 0,IFN=R/k,SM_intra=intra,SM_inter=inter,
                B=B,T=T,R=R,K=k,modularity=M,sizes={s:len(g) for s,g in groups.items()},
                boundary_pairs=sum(m[u]!=m[v] for u,v in edges),total_pairs=len(edges),
                boundary_sites=sum(n for (u,v),n in edges.items() if m[u]!=m[v]),total_sites=sum(edges.values()))


class CoreTests(unittest.TestCase):
    def fixture(self):
        nodes=[f'u{i:02d}' for i in range(26)]
        return nodes, [[nodes[i],nodes[(i+1)%24],i%3+1] for i in range(24)]

    def test_complete_cap_and_isolates(self):
        n,p=self.fixture(); b=core.build(n,p,[],13)
        self.assertEqual(len(b['cuts']),10); self.assertEqual(b['deferred'],n[-2:])
        for c in b['cuts']:
            self.assertEqual(len(c['assignments']),26); self.assertLessEqual(max(c['sizes']),13)
            self.assertTrue(all(len(g)>1 for g in c['groups'] if any(u in n[-2:] for u in g)))
            self.assertAlmostEqual(c['modularity'],independent(n,p,c['assignments'])['modularity'],12)

    def test_zero_affinity_explicit_unsupported(self):
        with self.assertRaisesRegex(ValueError,'UNSUPPORTED_ZERO_CALL_AFFINITY'): core.build([str(i) for i in range(26)],[],[],13)

    def test_attachment_priority_ambiguity_overflow_no_recursion(self):
        nodes=list('abcdefgh'); graph=core.affinity(nodes,[['a','b',1]])
        def r(i,k,u,v): return dict(id=str(i),kind=k,source=u,target=v)
        links=[r(1,'NESTED_TYPE','c','a'),r(2,'EXTENDS','c','b'),r(3,'FIELD_TYPE','d','a'),
               r(4,'FIELD_TYPE','d','b'),r(5,'NESTED_TYPE','e','a'),r(6,'NESTED_TYPE','f','a'),
               r(7,'NESTED_TYPE','g','c')]
        groups, deferred, audit=core.attach(graph,links,3); reasons={r['entity_id']:r['reason'] for r in audit}
        self.assertIn(('a','c','e'),groups);self.assertEqual(reasons['d'],'AMBIGUOUS_TYPED_PLACEMENT')
        self.assertEqual(reasons['f'],'CAPACITY_DEFERRED');self.assertEqual(reasons['g'],'NO_EVIDENCE_PLACEMENT')
        self.assertEqual(reasons['h'],'NO_EVIDENCE_PLACEMENT')

    def test_equal_score_canonical_tie_and_disconnected_fallback(self):
        g=core.affinity(list('abcd'),[['a','b',1],['c','d',1]])
        pick=core.merge_choice([('d',),('b',),('c',),('a',)],g,2)
        self.assertEqual((pick['A'],pick['B']),(('a',),('b',)))
        fallback=core.merge_choice([('a','b'),('c','d')],g,4)
        self.assertFalse(fallback['positive_edge_preferred']);self.assertLess(fallback['gain'],0)

    def test_directed_counts_then_log_then_symmetrize(self):
        g=core.affinity(['a','b'],[['a','b',2],['b','a',3],['a','a',7]])
        self.assertAlmostEqual(g['W'],2+math.log(2)+math.log(3))
        with self.assertRaisesRegex(ValueError,'DUPLICATE_AGGREGATE'):core.affinity(['a','b'],[['a','b',1],['a','b',1]])

    def test_callsite_owner_aggregation_and_mirrors(self):
        from va.external_eval import call_graph
        ent={'m1':{'owner_id':'a'},'m2':{'owner_id':'b'},'m3':{'owner_id':'b'}}
        def s(i,a,b,offset):return dict(id=i,caller_id=a,kind='METHOD_INVOCATION',declared_target=dict(status='RESOLVED_LOCAL',target=dict(stable_id=b)),span=dict(file_id='f',start_utf8_byte=offset,end_utf8_byte=offset+1))
        graph,audit=call_graph([s('1','m1','m2',1),s('2','m1','m3',1),s('3','m1','m2',2),s('4','m2','m1',3)],ent,{'a','b'},'snap')
        self.assertEqual(graph['positive_pairs'],[['a','b',2],['b','a',1]])
        self.assertEqual(audit['dispositions']['DECLARATION_MIRROR_SAME_SITE_TYPE_TARGET'],1)

    def test_interrupted_publication_retention_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'P0.jsonl'; p=dict(validated_state=dict(state_id='test',assignments=[]));p['record_hash']=sha(raw(p))
            def fail():raise RuntimeError('simulated interruption')
            with self.assertRaises(RuntimeError):publish(f,p,before_commit=fail)
            self.assertFalse(f.exists());self.assertTrue(f.with_name('P0.jsonl.part').exists())
            h=publish(f,p);publish(Path(tmp)/'SEAL.json',dict(P0_sha256=h,record_hash=p['record_hash'],state_id='test'))
            for advice in (None,{'bad':'unknown service'},'malformed'):
                kept,status=retained(tmp,advice=advice);self.assertEqual(kept,p);self.assertEqual(status['provider_calls'],0)
            with self.assertRaisesRegex(ValueError,'PROTECTED_OUTPUT'):publish(f,dict(changed=True))
            f.write_bytes(b'corrupt')
            with self.assertRaisesRegex(ValueError,'CORRUPT_RETAINED'):retained(tmp)

    def test_order_invariance_and_selection_plateau(self):
        n,p=self.fixture();a=core.build(n,p,[],13);b=core.build(n[::-1],p[::-1],[],13)
        self.assertEqual(raw(a),raw(b)); self.assertEqual(core.select(a['cuts']),core.select(b['cuts']))
        cs=[dict(K=k,modularity=0.2,partition_identity=str(k)) for k in core.KS]
        self.assertEqual(core.select(cs)['K'],3);self.assertEqual(core.select(cs)['plateau_K'],list(core.KS))

    def test_original_host_rejects_missing_unknown_empty_overload(self):
        from va.initializer import validate_map
        e=dict(components={str(i):str(i) for i in range(6)},masses={str(i):1 for i in range(6)},constraints=dict(min_mass=1,max_mass=3,additional=[]))
        cat=dict(catalog=[dict(id=s) for s in ('S01','S02','S03')])
        valid={str(i):f'S{(i//2)+1:02d}' for i in range(6)}
        self.assertFalse(validate_map(dict(owners=valid),e,cat))
        for bad in ({k:v for k,v in valid.items() if k!='0'},{**valid,'unknown':'S01'},{str(i):'S01' for i in range(6)}):
            self.assertTrue(validate_map(dict(owners=bad),e,cat))


def run_tests(output):
    import io
    stream=io.StringIO(); suite=unittest.defaultTestLoader.loadTestsFromTestCase(CoreTests)
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    record=dict(kind='SYNTHETIC_TESTS',tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                status='PASS' if result.wasSuccessful() else 'FAIL',log=stream.getvalue(),scope='MECHANICS_ONLY_NOT_JAVA_QUALITY')
    publish(output,record)
    if not result.wasSuccessful():raise ValueError(stream.getvalue())
    return record
