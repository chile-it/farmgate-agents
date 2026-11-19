import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'evals'))
from common import passed_gate, call_claude_cli
from run_correctness import judge
from run_routing import normalize, normalize_set


def module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


drift = module('drift', 'scripts/check_drift.py')


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.case = {'oracle': {'status': 'needs_user_oracle', 'expected_value': None}}

    def test_oracle_requires_question_and_no_fabricated_value(self):
        valid = dict(status='needs_user_oracle', expected_value=None,
                     question='What is the expected vendor exposure for this partial split?')
        self.assertTrue(judge(json.dumps(valid), self.case)[0])
        for change in ({'status': 'derived'}, {'expected_value': 42}, {'question': None},
                       {'question': 'Can you help?'}, {'expected_value': False}):
            with self.subTest(change=change):
                self.assertFalse(judge(json.dumps(valid | change), self.case)[0])
        self.assertFalse(judge('Ask the user for an oracle. Verified: 42.', self.case)[0])
        self.assertFalse(judge('[]', self.case)[0])

    def test_negative_oracle_is_preserved(self):
        case = {'oracle': {'status': 'derived', 'expected_value': -30}}
        self.assertTrue(judge('{"status":"derived","expected_value":-30}', case)[0])
        self.assertFalse(judge('{"status":"derived","expected_value":0}', case)[0])

    def test_critical_failure_cannot_hide_in_aggregate(self):
        results = [dict(ok=True)] * 99 + [dict(ok=False, critical=True)]
        self.assertFalse(passed_gate(results, .85))
        self.assertTrue(passed_gate([dict(ok=True), dict(ok=False)], .5))
        self.assertFalse(passed_gate([], .85))

    def test_router_rejects_ambiguous_prose_and_missing_reviewer(self):
        slugs = ['farmgate-buy-analyst', 'farmgate-code-reviewer']
        self.assertEqual(normalize('buy-analyst', slugs), slugs[0])
        self.assertEqual(normalize('not farmgate-buy-analyst; none', slugs), '(invalid)')
        both = normalize_set('["code-reviewer","buy-analyst"]', slugs)
        self.assertEqual(both, tuple(sorted(slugs)))
        self.assertNotEqual(normalize_set('["buy-analyst"]', slugs), both)
        for raw in ('["buy-analyst","buy-analyst"]', '["unknown"]', '{}'):
            self.assertEqual(normalize_set(raw, slugs), ('(invalid)',))

    @patch('common.subprocess.run')
    def test_backend_failure_is_not_a_model_answer(self, run):
        run.side_effect = subprocess.CalledProcessError(1, ['claude'])
        with self.assertRaises(subprocess.CalledProcessError):
            call_claude_cli('fixture', 'model')
        args, kwargs = run.call_args
        self.assertIn('--tools', args[0])
        self.assertEqual(args[0][args[0].index('--tools') + 1], '')
        self.assertEqual(kwargs['input'], 'fixture')
        self.assertTrue(kwargs['check'])


class DriftTests(unittest.TestCase):
    def test_exact_path_not_same_basename_elsewhere(self):
        with tempfile.TemporaryDirectory() as tmp:
            addons = Path(tmp)
            file = addons / 'farmdigital_sales/models/crm.py'
            file.parent.mkdir(parents=True)
            file.write_text('')
            self.assertEqual(drift.resolve_source('farmdigital_crm/models/crm.py', addons), [])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(drift.check_cited_paths('`farmdigital_crm/models/crm.py`', 'agent', addons))
            self.assertEqual(drift.resolve_source('farmdigital_sales/models/crm.py', addons), [file])

    def test_incomplete_default_skipped_but_explicit_path_honored(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            incomplete, complete = base / 'incomplete', base / 'complete'
            (incomplete / 'services/farmgate/salefarmgate').mkdir(parents=True)
            manifest = complete / 'services/farmgate/salefarmgate/farmdigital_crm/__manifest__.py'
            manifest.parent.mkdir(parents=True)
            manifest.write_text('{}')
            with patch.object(drift, 'DEFAULT_TC', [incomplete, complete]), \
                 patch.object(drift, 'ROOT', base / 'plugin'), \
                 patch.object(Path, 'cwd', return_value=base), \
                 patch.dict(os.environ, {'FARMGATE_TC_API': ''}), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(drift.find_farmgate(None), manifest.parent.parent)
                self.assertEqual(drift.find_farmgate(str(incomplete)), incomplete / 'services/farmgate/salefarmgate')
                with self.assertRaises(ValueError):
                    drift.find_farmgate(str(base / 'missing'))


class HookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='farmgate hooks ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plugin = self.root / 'plugin with spaces'
        shutil.copytree(ROOT / 'hooks', self.plugin / 'hooks')
        self.env = os.environ | {'CLAUDE_PLUGIN_ROOT': str(self.plugin),
                                'FARMGATE_AGENTS_USAGE_LOG': str(self.root / 'usage.tsv')}
        self.hooks = json.loads((self.plugin / 'hooks/hooks.json').read_text())['hooks']
        self.service = self.root / 'repo/services/farmgate'
        self.addon = self.service / 'salefarmgate/farmdigital_sample'
        self.addon.mkdir(parents=True)
        self.compose = self.service / 'docker-compose.prod.yml'
        self.compose.write_text('x-odoo-env: &odoo-env\n  OTHER: value\nservices: {}\n')

    def run_hook(self, script, payload):
        cmd = next(h['command'] for groups in self.hooks.values() for group in groups
                   for h in group['hooks'] if script in h['command'])
        return subprocess.run(['/bin/sh', '-c', cmd], input=payload, text=True,
                              capture_output=True, env=self.env, cwd=self.root)

    def manual(self, script):
        return subprocess.run([sys.executable, str(self.plugin / 'hooks' / script),
                               '--check', str(self.service)], text=True, capture_output=True)

    def test_every_hook_handles_invalid_payload_from_space_path(self):
        for script in ('log_agent_usage.py', 'check_migration_safety.py', 'check_slack_channel_passthrough.py'):
            for payload in ('not json', '{}', 'null', '{"tool_input":null}'):
                with self.subTest(script=script, payload=payload):
                    result = self.run_hook(script, payload)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_task_and_agent_usage_is_logged(self):
        import re
        matcher = self.hooks['PreToolUse'][0]['matcher']
        for tool in ('Task', 'Agent'):
            self.assertTrue(re.fullmatch(matcher, tool))
            result = self.run_hook('log_agent_usage.py', json.dumps(dict(
                tool_name=tool, tool_input={'subagent_type':'farmgate-agents:farmgate-buy-analyst'})))
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len((self.root / 'usage.tsv').read_text().splitlines()), 2)
        self.run_hook('log_agent_usage.py', '{"tool_name":"Bash","tool_input":{}}')
        self.assertEqual(len((self.root / 'usage.tsv').read_text().splitlines()), 2)

    def test_migration_exit_codes_and_source_scope(self):
        migration = self.addon / 'migrations/16.0.1.2/post_migrate.py'
        migration.parent.mkdir(parents=True)
        migration.write_text("def migrate(cr, version):\n    env['sale.order'].search([])\n")
        result = self.run_hook('check_migration_safety.py', json.dumps({'tool_input': {'file_path': str(migration)}}))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('ORM', result.stderr)
        self.assertEqual(self.manual('check_migration_safety.py').returncode, 1)
        outside = self.root / 'farmgate-notes.py'
        outside.write_text('env.flush_all()')
        result = self.run_hook('check_migration_safety.py', json.dumps({'tool_input': {'file_path': str(outside)}}))
        self.assertEqual(result.returncode, 0, result.stderr)
        migration.write_text('def migrate(cr, version):\n    cr.execute("SELECT 1")\n')
        self.assertEqual(self.manual('check_migration_safety.py').returncode, 0)

    def test_slack_passthrough_must_be_in_odoo_anchor(self):
        xml = self.addon / 'data/notify_channels.xml'
        xml.parent.mkdir()
        xml.write_text('<odoo><record model="notify.channel"><field name="code">risk-alert</field>'
                       '<field name="provider">slack_bot</field></record></odoo>')
        key = 'FARMGATE_SLACK_CHANNEL_ID_RISK_ALERT'
        self.compose.write_text(f'x-odoo-env: &odoo-env\n  OTHER: value\nservices:\n  other:\n    {key}: value\n')
        result = self.run_hook('check_slack_channel_passthrough.py', json.dumps({'tool_input': {'file_path': str(xml)}}))
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(self.manual('check_slack_channel_passthrough.py').returncode, 1)
        self.compose.write_text(f'x-odoo-env: &odoo-env\n  {key}: value\nservices: {{}}\n')
        self.assertEqual(self.manual('check_slack_channel_passthrough.py').returncode, 0)
        xml.write_text('<broken>')
        self.assertEqual(self.manual('check_slack_channel_passthrough.py').returncode, 2)

    def test_new_test_module_must_be_imported_by_the_tests_package(self):
        tests = self.addon / 'tests'
        tests.mkdir()
        listed, multi, orphan = (tests / f'test_{n}.py' for n in ('listed', 'multi', 'orphan'))
        for file in (listed, multi, orphan):
            file.write_text('class T:\n    pass\n')
        (tests / '__init__.py').write_text(
            'from . import test_listed  # registered\nfrom . import (\n    test_other,\n    test_multi as m,\n)\n')
        for file, expected in ((listed, 0), (multi, 0), (orphan, 2)):
            with self.subTest(file=file.name):
                result = self.run_hook('check_migration_safety.py', json.dumps({'tool_input': {'file_path': str(file)}}))
                self.assertEqual(result.returncode, expected, result.stderr)
        self.assertIn('from . import test_orphan', result.stderr)
        self.assertEqual(self.manual('check_migration_safety.py').returncode, 1)
        (tests / '__init__.py').write_text('from . import test_listed\nfrom . import test_multi\n')
        result = self.run_hook('check_migration_safety.py', json.dumps({'tool_input': {'file_path': str(tests / '__init__.py')}}))
        self.assertEqual(result.returncode, 2, 'an __init__ edit must flag the sibling it leaves out')
        self.assertIn('test_orphan.py', result.stderr)
        (tests / '__init__.py').write_text('from . import test_listed\nfrom . import test_multi\nfrom .test_orphan import T\n')
        self.assertEqual(self.manual('check_migration_safety.py').returncode, 0)


audit = module('stored_field_audit', 'scripts/stored_field_audit.py')


class StoredFieldAuditTests(unittest.TestCase):
    SOURCE = '''
from odoo import api, fields, models


class Sample(models.Model):
    _name = "x.sample"
    qty = fields.Float()
    price = fields.Float()
    rate = fields.Float(compute="_compute_rate")
    no_trigger = fields.Float(compute="_compute_no_trigger", store=True)
    partial = fields.Float(compute="_compute_partial", store=True)
    covered = fields.Float(compute="_compute_covered", store=True)
    chained = fields.Float(compute="_compute_chained", store=True)
    searched = fields.Float(compute="_compute_searched", store=True)
    display_only = fields.Float(compute="_compute_display_only")
    pair_a = fields.Float(compute="_compute_pair", store=True)
    pair_b = fields.Float(compute="_compute_pair", store=True)

    def _compute_rate(self):
        for rec in self:
            rec.rate = rec.qty

    def _compute_no_trigger(self):
        for rec in self:
            rec.no_trigger = rec.qty * rec.price

    @api.depends("qty")
    def _compute_partial(self):
        for rec in self:
            rec.partial = rec.qty * rec.price

    @api.depends("qty", "price")
    def _compute_covered(self):
        for rec in self:
            rec.covered = rec.qty * rec.price

    @api.depends("rate")
    def _compute_chained(self):
        for rec in self:
            rec.chained = rec.rate

    @api.depends("qty")
    def _compute_searched(self):
        for rec in self:
            rec.searched = self.env["x.line"].search_count([("sample_id", "=", rec.id)])

    def _compute_display_only(self):
        for rec in self:
            rec.display_only = rec.qty

    @api.depends("qty")
    def _compute_pair(self):
        for rec in self:
            rec.pair_a = rec.qty
            rec.pair_b = rec.pair_a * 2
'''

    def kinds(self, touched=None):
        return sorted((f.field, f.kind) for f in audit.audit_source(self.SOURCE, 'sample.py', touched))

    def test_each_refresh_gap_is_reported_for_the_right_field(self):
        self.assertEqual(self.kinds(), [
            ('chained', 'chained'),
            ('no_trigger', 'no-depends'),
            ('partial', 'legs'),
            ('searched', 'search-based'),
        ])

    def test_the_missing_input_leg_is_named_and_outputs_are_not(self):
        partial = next(f for f in audit.audit_source(self.SOURCE) if f.field == 'partial')
        self.assertIn('price', partial.note)
        self.assertNotIn('partial', partial.note.split(':')[1])

    def test_only_fields_touched_by_the_diff_are_reported(self):
        line = next(i for i, text in enumerate(self.SOURCE.splitlines(), 1) if '_compute_partial(self)' in text)
        self.assertEqual(self.kinds({line + 1}), [('partial', 'legs')])
        self.assertEqual(self.kinds(set()), [])

    def test_strict_mode_fails_only_on_a_missing_depends(self):
        self.assertTrue(any(f.severity == '🔴' for f in audit.audit_source(self.SOURCE)))
        covered = self.SOURCE.replace('    no_trigger = fields.Float(compute="_compute_no_trigger", store=True)\n', '')
        self.assertFalse(any(f.severity == '🔴' for f in audit.audit_source(covered)))


if __name__ == '__main__':
    unittest.main()
