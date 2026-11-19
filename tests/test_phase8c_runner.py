"""No experiment invocation: source fidelity, archive, exclusive attempt guard."""
import gzip,json,lzma,os,tempfile,unittest
import signal,subprocess,sys
from pathlib import Path
from unittest.mock import patch,MagicMock
from hybrid_benchmark import phase8c_runner as runner

def expected_runtime():
    p=Path('hybrid_benchmark/cc_fast.py').read_text().replace('from .computation_modality import planner','from .phase8c_study import planner').replace("study='paper1-computation-and-modality-v1'","study='paper1-thr-v3-adoption-v1'")
    return p.replace("logger.record('exception',backend.observe().sim_time,dict(type=type(exc).__name__,error=str(exc)))\n        raise", "logger.record('exception',backend.observe().sim_time,dict(type=type(exc).__name__,error=str(exc)))\n        # Persist public decision inputs before propagating any abort.\n        import gzip,pickle\n        from pathlib import Path\n        path=Path(output)/'public_inputs.pkl.gz'\n        if not path.exists():\n            with gzip.open(path,'xb') as stream:pickle.dump(public_inputs,stream,protocol=4)\n        raise")

class Tests(unittest.TestCase):
    def test_exact_shared_charged_runtime_with_raw_first_exception_diff_only(self):
        self.assertEqual(Path('hybrid_benchmark/phase8c_cc_fast.py').read_text(),expected_runtime())

    def test_lossless_archival_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);raw=b'Exact-public-payload\x00'*97
            with gzip.open(p/'public_inputs.pkl.gz','wb') as f:f.write(raw)
            event=b'{"event_type":"fee","paid_ns":731}\n';(p/'events.jsonl').write_bytes(event)
            runner.archive_closed_cell(p)
            with lzma.open(p/'public_inputs.pkl.xz','rb') as f:self.assertEqual(f.read(),raw)
            with gzip.open(p/'events.jsonl.gz','rb') as f:self.assertEqual(f.read(),event)
            with self.assertRaises(FileExistsError):runner.save(p/'events.jsonl.gz',{})

    def test_existing_formal_directory_cannot_invoke_or_replace_cells(self):
        with tempfile.TemporaryDirectory() as d,patch.object(runner,'R',Path(d)),patch.object(runner,'bindings',return_value={'bound':'source'}),patch.object(runner,'entries',return_value=()),patch.dict(os.environ,HYBRID_STANDARD_IMAGE=runner.STANDARD_IMAGE),patch.object(runner.subprocess,'run',side_effect=AssertionError('no rerun')):
            (Path(d)/'formal').mkdir()
            (Path(d)/'freeze.json').write_text(json.dumps(dict(source={'bound':'source'},entries=[])))
            with self.assertRaises(FileExistsError):runner.formal()

    def test_direct_cell_without_claim_and_invalid_index_never_run(self):
        with tempfile.TemporaryDirectory() as d,patch.object(runner,'R',Path(d)),patch.object(runner,'bindings',return_value={'bound':'source'}),patch('hybrid_benchmark.phase8c_cc_fast.run') as execute:
            (Path(d)/'freeze.json').write_text(json.dumps(dict(source={'bound':'source'})))
            with self.assertRaises(AssertionError):runner.cell(0,'charged-thr_v3')
            with self.assertRaises(AssertionError):runner.cell(-1,'charged-thr_v3')
            with self.assertRaises(AssertionError):runner.cell(480,'charged-thr_v3')
            execute.assert_not_called()

    def test_claim_is_bound_to_started_entry_and_consumed_exactly_once(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,HYBRID_STANDARD_IMAGE=runner.STANDARD_IMAGE):
            p=Path(d);c='charged-thr_v3';base='unit-only-not-experiment'
            (p/'batch.json').write_text(json.dumps(dict(study=runner.ID,conditions=runner.CONDITIONS,entries=[dict(entry=dict(instance_id=base))])))
            token=runner.issue_claim(p,0,c)
            (p/'attempts.jsonl').write_text(json.dumps(dict(event='STARTED',condition=c,claim_token=token,index=0,base=base))+'\n')
            with self.assertRaises(AssertionError):runner.consume_claim(p,0,c,'wrong-token',base)
            with self.assertRaises(AssertionError):runner.consume_claim(p,0,c,token,'wrong-base')
            runner.consume_claim(p,0,c,token,base)
            with self.assertRaises(FileExistsError):runner.consume_claim(p,0,c,token,base)

    def test_freeze_rejects_development_on_stale_source(self):
        with tempfile.TemporaryDirectory() as d,patch.object(runner,'R',Path(d)),patch.object(runner,'bindings',return_value={'current':'source'}),patch.dict(os.environ,HYBRID_STANDARD_IMAGE=runner.STANDARD_IMAGE):
            p=Path(d);(p/'development-r2').mkdir()
            for name in ('preformal-regression.log','runner-tests.log'):(p/name).write_text('OK\n')
            (p/'CODEX3_PREFORMAL_REVIEW.md').write_text('fixture only')
            (p/'development-audit.json').write_text(json.dumps(dict(status='PASSED')))
            (p/'preformal-gate.json').write_text(json.dumps(dict(status='PASSED',source={'current':'source'},evidence={})))
            (p/'development-r2/batch.json').write_text(json.dumps(dict(source={'stale':'source'})))
            with self.assertRaisesRegex(AssertionError,'Development did not test current source'):runner.freeze()

    def test_registry_import_does_not_prewarm_v3_implementations(self):
        code="import sys; import hybrid_benchmark.phase8c_study; assert 'planners.thr_v3.planner' not in sys.modules; assert 'planners.thr_v3_ablation.planner' not in sys.modules"
        subprocess.run([sys.executable,'-c',code],check=True)

    def test_parent_interrupt_signals_child_and_waits_for_raw_cleanup(self):
        child=MagicMock();child.wait.side_effect=[KeyboardInterrupt(),1];child.poll.return_value=None
        context=MagicMock();context.__enter__.return_value=child
        with patch.object(runner.subprocess,'Popen',return_value=context),self.assertRaises(KeyboardInterrupt):
            runner.run_child(['synthetic-no-process'],None)
        child.send_signal.assert_called_once_with(signal.SIGINT)
        self.assertEqual(child.wait.call_count,2)
        child.kill.assert_not_called()

    def test_analysis_preregistered_three_primaries_and_holm_known_values(self):
        from hybrid_benchmark.phase8c_statistics import holm_adjust
        p=Path('results/paper1-thr-v3-adoption-v1/analyze.py')
        # Exact arithmetic helper is pure stdlib here; importing NumPy is not
        # needed inside the standard Docker, whose scientific stack is host-only.
        text=p.read_text()
        self.assertIn("('stress','charged-thr_v2')",text)
        self.assertIn("('nominal','charged-thr_v3_air_disabled')",text)
        self.assertIn("('nominal','charged-forward')",text)
        self.assertEqual(holm_adjust([.03,.01,.04]),[.06,.03,.06])
        self.assertEqual(holm_adjust([1.,0.,.02]),[1.,0.,.04])
        with self.assertRaises(ValueError):holm_adjust([float('nan')])

if __name__=='__main__':unittest.main()
