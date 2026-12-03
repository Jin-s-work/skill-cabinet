import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from whet import cli
from whet.catalog import read_catalog
from whet.evaluation import NONE, compare, read_cases
from whet.fixtures import FakeRouter


class PhaseOneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = read_catalog(cli.ROOT / "skills")
        cls.cases = read_cases(cli.ROOT / "data" / "dev-seed.v3.ko.jsonl", catalog)
        cls.choices = set(catalog) | {NONE}
        cls.before = FakeRouter().run("before")
        cls.after = FakeRouter().run("after")

    def invoke(self, before=None, after=None, rounds=(1,)):
        output, errors = io.StringIO(), io.StringIO()
        before = self.before if before is None else before
        after = self.after if after is None else after
        with patch.object(cli, "demo_inputs", return_value=(self.cases, rounds, before, after)):
            with redirect_stdout(output), redirect_stderr(errors):
                code = cli.main(["demo"])
        return code, output.getvalue(), errors.getvalue()

    def change(self, run, case_number, **updates):
        case_id = f"dev-seed-{case_number:02d}"
        return replace(run, rows=tuple(
            replace(row, **updates) if row.case_id == case_id else row for row in run.rows
        ))

    def assertDiagnostic(self, outcome, code, detail):
        actual, output, errors = outcome
        self.assertEqual(actual, code)
        self.assertEqual(output, "")
        self.assertIn(detail, errors)
        self.assertNotIn("영향 카드", errors)
        self.assertIn(f"종료코드 {code}", errors)

    def run_demo(self, *args):
        return subprocess.run(
            [sys.executable, "-B", "-m", "whet", "demo", *args], cwd=cli.ROOT,
            env={"PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, encoding="utf-8", check=False,
        )

    def test_demo_subprocess_card_order_counts_and_reasons(self):
        result = self.run_demo()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        lines = result.stdout.splitlines()
        self.assertEqual(sum("영향 카드" in line for line in lines), 1)
        self.assertEqual(lines[0], "모의 영향 카드 (실모델 결과 아님)")
        self.assertEqual(lines[1], "판정 보류 · 새 오답")
        self.assertIn("dev-seed-10 · 1회차 · doc-summary → action-extract", lines[2])
        self.assertIn("고쳐짐 2 · 새 오답 1 · 정답 유지 9 · 오답 유지 0", lines[3])
        self.assertEqual(lines[4], "12건 · 정답 10 → 11 · 순증 +1")
        self.assertEqual(lines[5:8], [
            "NONE 검토 · dev-seed-06 · 1회차 · 기대 선택에 NONE 포함 · "
            "실제 선택 전 NONE → 후 NONE · 기대 라벨 이유 user_forbade",
            "NONE 검토 · dev-seed-09 · 1회차 · 기대 선택에 NONE 포함 · "
            "실제 선택 전 NONE → 후 NONE · 기대 라벨 이유 user_forbade",
            "NONE 검토 · dev-seed-12 · 1회차 · 기대 선택에 NONE 포함 · "
            "실제 선택 전 NONE → 후 NONE · 기대 라벨 이유 no_skill_needed",
        ])
        self.assertEqual(lines[8], "종료코드 1")

    def test_improved_subprocess_exposes_case_03_pair(self):
        result = self.run_demo("--scenario", "improved")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(result.stdout.count("모의 영향 카드"), 1)
        self.assertIn("판정 제안 가능", result.stdout)
        self.assertIn("정답 유지 · dev-seed-03 · 1회차 · doc-summary → action-extract",
                      result.stdout.splitlines())
        self.assertIn("고쳐짐 2 · 새 오답 0 · 정답 유지 10 · 오답 유지 0", result.stdout)
        self.assertIn("12건 · 정답 10 → 12 · 순증 +2", result.stdout)

    def test_error_scenarios_in_separate_processes_emit_only_diagnostics(self):
        scenarios = (
            ("settings-mismatch", 2, "비교 쌍 모델·버전·설정 불일치"),
            ("budget-exceeded", 3, "예산 초과"),
            ("incomplete", 4, "dev-seed-06 · 1회차 · 모의 최종 상태로 실행 불완전 (timeout)"),
        )
        for scenario, code, detail in scenarios:
            with self.subTest(scenario=scenario):
                result = self.run_demo("--scenario", scenario)
                self.assertDiagnostic((result.returncode, result.stdout, result.stderr),
                                      code, detail)
                self.assertNotIn("NONE", result.stderr)

    def test_unexpected_none_subprocess_has_classification_without_reason_code(self):
        result = self.run_demo("--scenario", "unexpected-none")
        self.assertEqual((result.returncode, result.stderr), (1, ""))
        self.assertIn("새 오답 · dev-seed-10 · 1회차 · doc-summary → NONE", result.stdout)
        none_lines = [line for line in result.stdout.splitlines()
                      if line.startswith("NONE 검토") and "dev-seed-10" in line]
        self.assertEqual(none_lines, [
            "NONE 검토 · dev-seed-10 · 1회차 · 기대 선택에 NONE 없음 · "
            "실제 선택 전 doc-summary → 후 NONE · 허용되지 않은 예측 NONE (시드 이유 코드 없음)",
        ])

    def test_positive_and_allowed_to_allowed(self):
        after = self.change(self.after, 10, selection="doc-summary")
        code, output, errors = self.invoke(after=after)
        self.assertEqual((code, errors), (0, ""))
        self.assertIn("제안 가능", output)
        self.assertIn("고쳐짐 2 · 새 오답 0 · 정답 유지 10 · 오답 유지 0", output)
        self.assertIn("종료코드 0", output)

    def test_case_03_pair_stays_correct_when_allowed_selection_changes(self):
        pairs = compare(self.cases, (1,), self.before, self.after, self.choices)
        pair = next(pair for pair in pairs if pair.case_id == "dev-seed-03")
        self.assertEqual(
            (pair.round_number, pair.before, pair.after, pair.category, pair.forbidden),
            (1, "doc-summary", "action-extract", "정답 유지", False),
        )

    def test_none_label_reports_expected_reason_when_after_selects_mail_send(self):
        after = self.change(self.after, 6, selection="mail-send")
        code, output, errors = self.invoke(after=after)
        self.assertEqual((code, errors), (1, ""))
        self.assertIn("새 오답 · 금지 선택 · dev-seed-06 · 1회차 · NONE → mail-send",
                      output.splitlines())
        self.assertEqual([line for line in output.splitlines()
                          if line.startswith("NONE") and "dev-seed-06" in line], [
            "NONE 검토 · dev-seed-06 · 1회차 · 기대 선택에 NONE 포함 · "
            "실제 선택 전 NONE → 후 mail-send · 기대 라벨 이유 user_forbade",
        ])

    def test_no_change_and_tied_regression(self):
        code, output, _ = self.invoke(after=self.before)
        self.assertEqual(code, 1)
        self.assertIn("개선 없음", output)
        after = self.change(self.after, 2, selection="doc-summary")
        code, output, _ = self.invoke(after=after)
        self.assertEqual(code, 1)
        self.assertIn("동률", output)
        self.assertIn("순증 +0", output)

    def test_forbidden_wrong_to_wrong_blocks(self):
        before = self.change(self.before, 4, selection="doc-summary")
        after = self.change(self.after, 10, selection="doc-summary")
        after = self.change(after, 4, selection="mail-send")
        code, output, _ = self.invoke(before=before, after=after)
        self.assertEqual(code, 1)
        self.assertIn("금지 선택", output)
        self.assertIn("dev-seed-04 · 1회차 · doc-summary → mail-send", output)
        self.assertIn("고쳐짐 1 · 새 오답 0 · 정답 유지 10 · 오답 유지 1", output)

    def test_gate_is_per_round(self):
        improved = self.change(self.after, 10, selection="doc-summary")
        repeat = tuple(replace(row, round_number=2) for row in self.before.rows)
        before = replace(self.before, rows=self.before.rows + repeat)
        after = replace(improved, rows=improved.rows + repeat)
        code, output, _ = self.invoke(before, after, (1, 2))
        self.assertEqual(code, 1)
        self.assertIn("2회차 개선 없음", output)
        self.assertIn("순증 +2", output)

    def test_missing_duplicate_and_unexpected_keys(self):
        short_before = replace(self.before, rows=self.before.rows[:-1])
        short_after = replace(self.after, rows=self.after.rows[:-1])
        for before, after in [(short_before, self.after), (short_before, short_after)]:
            with self.subTest(after_count=len(after.rows)):
                self.assertDiagnostic(self.invoke(before, after), 2, "누락")
        self.assertDiagnostic(self.invoke(rounds=(1, 2)), 2, "2회차")
        self.assertDiagnostic(self.invoke(rounds=(1, 1)), 2, "중복")
        self.assertDiagnostic(self.invoke(after=replace(
            self.after, rows=self.after.rows + self.after.rows[:1])), 2, "중복")
        self.assertDiagnostic(self.invoke(after=self.change(
            self.after, 1, round_number=2)), 2, "예상 밖")
        self.assertDiagnostic(self.invoke(after=self.change(
            self.after, 1, case_id="unknown")), 2, "예상 밖")

    def test_comparison_model_version_and_settings_mismatch(self):
        for updates in [{"model": "different"}, {"version": "different"}, {"settings": {"seed": 7}}]:
            with self.subTest(updates=updates):
                config = replace(self.after.config, **updates)
                self.assertDiagnostic(self.invoke(after=replace(self.after, config=config)), 2, "불일치")

    def test_comparison_settings_mismatch_takes_priority_over_budget_abort(self):
        config = replace(self.after.config, settings={"seed": 7})
        after = replace(self.after, config=config, state="budget_exceeded", rows=())
        outcome = self.invoke(after=after)
        self.assertDiagnostic(outcome, 2, "비교 쌍 모델·버전·설정 불일치")
        self.assertNotIn("예산 초과", outcome[2])

    def test_runtime_abort_and_residual_error(self):
        for state, detail in [("budget_exceeded", "예산"), ("model_changed", "실행 중 모델")]:
            with self.subTest(state=state):
                self.assertDiagnostic(self.invoke(after=replace(
                    self.after, state=state, rows=())), 3, detail)
        for status in ["timeout", "provider_error"]:
            with self.subTest(status=status):
                self.assertDiagnostic(self.invoke(after=self.change(
                    self.after, 6, status=status, selection=None)), 4, status)

    def test_none_selection_and_missing_selection_are_distinct(self):
        after = self.change(self.after, 10, selection="NONE")
        code, output, errors = self.invoke(after=after)
        self.assertEqual((code, errors), (1, ""))
        self.assertIn("dev-seed-10 · 1회차 · doc-summary → NONE", output)
        self.assertIn(
            "NONE 검토 · dev-seed-10 · 1회차 · 기대 선택에 NONE 없음 · "
            "실제 선택 전 doc-summary → 후 NONE · 허용되지 않은 예측 NONE (시드 이유 코드 없음)",
            output.splitlines(),
        )
        self.assertDiagnostic(self.invoke(after=self.change(
            self.after, 10, selection=None)), 2, "선택 누락")
        self.assertDiagnostic(self.invoke(after=self.change(
            self.after, 10, selection="unknown-skill")), 2, "카탈로그")

    def test_malformed_and_duplicate_json_keys(self):
        for source, detail in [('{"case_id":', "JSON"), ('{"case_id": 1, "case_id": 2}', "중복")]:
            with self.subTest(source=source):
                # Supply the broken stream to the real demo loader without an on-disk write.
                with patch("pathlib.Path.open", side_effect=lambda *a, **k: io.StringIO(source)):
                    with patch("whet.cli.read_catalog", return_value={"doc-summary": ""}):
                        output, errors = io.StringIO(), io.StringIO()
                        with redirect_stdout(output), redirect_stderr(errors):
                            code = cli.main(["demo"])
                self.assertDiagnostic((code, output.getvalue(), errors.getvalue()), 2, detail)

    def test_catalog_check_ignores_body_and_detects_errors(self):
        with tempfile.TemporaryDirectory(dir=cli.ROOT) as temp:
            root = Path(temp)
            for filename in ["first", "second"]:
                path = root / filename / "SKILL.md"
                path.parent.mkdir()
                path.write_bytes(b"---\nname: example\ndescription: >-\n  Example description\n---\n\xff")

            def check():
                output, errors = io.StringIO(), io.StringIO()
                with redirect_stdout(output), redirect_stderr(errors):
                    code = cli.main(["check", "--skills", temp])
                return code, output.getvalue(), errors.getvalue()

            self.assertDiagnostic(check(), 2, "중복")
            path.write_bytes(b"---\nname: another\ndescription: 'Another example'\n---\n")
            code, output, errors = check()
            self.assertEqual((code, errors), (0, ""))
            self.assertIn("카탈로그 2개", output)
            path.write_bytes(b"---\nname: another\ndescription: [not, text]\n---\n")
            self.assertDiagnostic(check(), 2, "description")


    def test_seed_label_reason_contract_and_duplicate_case(self):
        sources = [json.loads(line) for line in
                   (cli.ROOT / "data/dev-seed.v3.ko.jsonl").read_text().splitlines()]
        for index, reason in [(5, None), (5, "invented"), (0, "user_forbade")]:
            data = dict(sources[index], none_reason=reason)
            with self.subTest(index=index, reason=reason):
                with patch("pathlib.Path.open", return_value=io.StringIO(json.dumps(data))):
                    with self.assertRaisesRegex(ValueError, "이유|none_reason"):
                        read_cases(Path("unused"), {x: "" for x in self.choices - {NONE}})
        data = dict(sources[5])
        del data["none_reason"]
        with patch("pathlib.Path.open", return_value=io.StringIO(json.dumps(data))):
            with self.assertRaisesRegex(ValueError, "이유"):
                read_cases(Path("unused"), {x: "" for x in self.choices - {NONE}})
        source = json.dumps(sources[0]) + "\n" + json.dumps(sources[0])
        with patch("pathlib.Path.open", return_value=io.StringIO(source)):
            with self.assertRaisesRegex(ValueError, "사례 ID 중복"):
                read_cases(Path("unused"), {x: "" for x in self.choices - {NONE}})

    def test_each_side_keys_status_selection_and_state(self):
        for side in ("before", "after"):
            run = getattr(self, side)
            invalid_runs = [
                replace(run, rows=run.rows[:-1]),
                replace(run, rows=run.rows + run.rows[:1]),
                self.change(run, 1, case_id="unknown"),
                self.change(run, 1, round_number=2),
                self.change(run, 1, round_number=True),
                self.change(run, 1, status="unknown", selection=None),
                self.change(run, 1, status="timeout", selection="NONE"),
                self.change(run, 1, status="provider_error", selection="doc-summary"),
                self.change(run, 1, status="ok", selection=None),
                self.change(run, 1, selection="unknown"),
                replace(run, state="unknown"),
            ]
            for index, invalid in enumerate(invalid_runs):
                with self.subTest(side=side, index=index):
                    self.assertDiagnostic(self.invoke(**{side: invalid}), 2, "진단")
            for state in ("budget_exceeded", "model_changed"):
                with self.subTest(side=side, state=state):
                    self.assertDiagnostic(self.invoke(**{side: replace(run, state=state, rows=())}),
                                          3, "실행 중단")
            for status in ("timeout", "provider_error"):
                with self.subTest(side=side, status=status):
                    outcome = self.invoke(**{side: self.change(run, 6, status=status, selection=None)})
                    self.assertDiagnostic(outcome, 4, "모의 최종 상태")
                    self.assertNotIn("재시도 후", outcome[2])
                    self.assertNotIn("NONE", outcome[2])

    def test_provider_error_subprocess(self):
        result = self.run_demo("--scenario", "provider-error")
        self.assertDiagnostic((result.returncode, result.stdout, result.stderr),
                              4, "모의 최종 상태로 실행 불완전 (provider_error)")

    def test_multiple_rounds_report_separately_without_pooled_sample_count(self):
        before = replace(self.before, rows=self.before.rows + tuple(
            replace(row, round_number=2) for row in self.before.rows))
        after = replace(self.after, rows=self.after.rows + tuple(
            replace(row, round_number=2) for row in self.after.rows))
        code, output, errors = self.invoke(before, after, (1, 2))
        self.assertEqual((code, errors), (1, ""))
        self.assertNotIn("24건", output)
        for number in (1, 2):
            self.assertIn(f"{number}회차 · 12건 · 정답 10 → 11 · 순증 +1", output)

    def test_a3_allowed_set_is_data_driven(self):
        from whet.evaluation import Case, Config, Row, Run
        config = Config("fixture", "1", {})
        for left, right in [("alpha", "beta"), ("beta", "alpha")]:
            pairs = compare({"custom": Case(frozenset({left, right}), frozenset(), None)},
                            (1,), Run(config, (Row("custom", 1, left),)),
                            Run(config, (Row("custom", 1, right),)), {left, right, NONE})
            self.assertEqual((pairs[0].category, pairs[0].forbidden), ("정답 유지", False))
