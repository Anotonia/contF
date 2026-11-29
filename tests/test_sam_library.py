"""SYNTHETIC fixtures for the offline Sam peer pattern library."""
from contextlib import redirect_stdout
import csv
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from contf.cli import main
from contf.sam_features import PATTERNS, TIKTOK_LEAD_CHARS, TRACKS, extract, tag_fingerprint
from contf.sam_library import (
    PATTERN_LIBRARY_SCHEMA_VERSION, Observation, Video, assess, baseline, compare, evidence_direction,
    pattern_library, write_json,
)
from contf.sam_score import score_track


def video(creator, index, views=100, step=0, title="Balance Sheet for a furniture shop", duration=420):
    return Video(f"synthetic-{creator}-{index}", creator, creator, "accounting_cash_flow", "",
                 title, duration, views, step)


def cohort(positive=True):
    return [Observation(video(str(creator), index), index < 4, index < 4, positive and creator == 0 and index == 0,
                        4.0 if index < 4 else 1.0,
                        {"statements_as_tools": (index < 3 or 4 <= index < 6) if positive
                         else (index < 2 or 4 <= index)})
            for creator in range(5) for index in range(10)]


class FeaturesTest(unittest.TestCase):
    def test_statement_spelling_variants(self):
        for title in ("How to read a cash-flow statement", "Read a Profit & Loss Statement"):
            self.assertTrue(extract("youtube_long", title, None)["statements_as_tools"])

    def test_tiktok_lead_keeps_complete_word_before_punctuation(self):
        statement = " balance sheet"
        lead = "x" * (TIKTOK_LEAD_CHARS - len(statement)) + statement
        for suffix in ("!", " next"):
            self.assertTrue(extract("tiktok", lead + suffix, None)["statements_as_tools"])
        self.assertFalse(extract("tiktok", lead + "s", None)["statements_as_tools"])

    def test_purchase_without_business_context_is_not_an_owner_origin(self):
        for caption in ("I bought a pair of shoes", "I sold my old couch"):
            self.assertFalse(extract("tiktok", caption, None)["owner_origin_story"])
        self.assertTrue(extract("tiktok", "I bought a furniture business", None)["owner_origin_story"])

    def test_build_deliverable_needs_a_project_being_built(self):
        for title in ("Making a workshop budget", "Making good money from a desk job"):
            self.assertFalse(extract("youtube_long", title, None)["named_build_deliverable"])
        for title in ("Building the Ultimate Hybrid Workholding Bench", "The Nicest Table I’ve Ever Built"):
            self.assertTrue(extract("youtube_long", title, None)["named_build_deliverable"])

    def test_specific_workshop_and_cash_tags(self):
        tags = extract("youtube_long", "I built a table from scrap wood — but profit isn’t cash", 600)
        for pattern in ("first_person_build", "named_build_deliverable", "material_constraint",
                        "cash_vs_book_profit", "5_to_18m"):
            self.assertTrue(tags[pattern], pattern)
        self.assertFalse(tags["payroll_pressure"])
        self.assertFalse(tags["over_18m"])

    def test_only_workshop_price_is_not_margin(self):
        tags = extract("youtube_shorts", "I built a $500 workbench", None)
        self.assertTrue(tags["costed_build"])
        self.assertFalse(tags["price_to_margin"])
        self.assertIsNone(tags["at_most_30s"])

    def test_tiktok_lead_discards_trailing_text_and_hashtags(self):
        text = "#BalanceSheet " + ("ordinary words " * 18) + " Balance Sheet "
        self.assertFalse(extract("tiktok", text, None)["statements_as_tools"])
        self.assertTrue(extract("youtube_long", text, None)["statements_as_tools"])
        self.assertIsNone(extract("tiktok", "#shorts @handle ", None)["statements_as_tools"])


class BuildTest(unittest.TestCase):
    def test_json_uses_lf_even_with_windows_text_defaults(self):
        class WindowsTextPath(type(Path())):
            def open(self, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
                if mode == "w" and newline is None:
                    newline = "\r\n"
                return super().open(mode, buffering, encoding, errors, newline)

        with TemporaryDirectory() as tmp:
            output = WindowsTextPath(tmp) / "synthetic.json"
            write_json(output, {"synthetic": 1})
            self.assertEqual(output.read_bytes(), b'{\n  "synthetic": 1\n}\n')

    def test_median_and_display_edges(self):
        rows = [video("synthetic", i, v, 10) for i, v in enumerate([100] * 8 + [300, 400])]
        rows.extend(video("small", i, 500) for i in range(9))
        rows.extend(video("zero", i, 0) for i in range(10))
        rows.append(video("synthetic", 10, None, None))
        observed, accounts = assess("youtube_long", rows)
        stats = baseline(rows, observed, accounts)
        self.assertEqual([stats[k] for k in ("eligible", "hits", "robust_hits", "borderline")], [10, 2, 1, 1])
        self.assertEqual(stats["eligible_accounts"], 1)
        self.assertEqual(accounts["synthetic"]["median_views"], 100)
        self.assertEqual(baseline([], [], {})["status"], "not_estimable")

    def test_matched_creator_lift_and_leave_one_out(self):
        rows = cohort()
        for i in range(10):
            features = {"statements_as_tools": True}
            rows.append(Observation(video("all_tagged", i), i == 0, i == 0, False, 1.0, features))
        n = compare(rows, "statements_as_tools")
        self.assertEqual((n["tagged_hits"], n["tagged_non_hits"], n["matched_accounts"]), (15, 10, 5))
        self.assertEqual(n["available"]["tagged_accounts"], 6)
        self.assertAlmostEqual(n["lift"], 2.25)
        self.assertAlmostEqual(n["leave_one_creator_out"]["min"], 2.25)
        self.assertEqual(n["leave_one_creator_out"]["attempted"], 5)
        r = compare([x for x in rows if not x.borderline], "statements_as_tools")
        self.assertEqual(r["tagged_hits"], 14)
        self.assertEqual(evidence_direction(n, r), "positive")

    def test_under_threshold_not_a_scoring_signal(self):
        rows = [r for r in cohort() if r.video.creator in ("0", "1", "2", "3")]
        n = compare(rows, "statements_as_tools")
        self.assertEqual(n["status"], "untested")
        self.assertIn("matched_accounts", n["below_threshold"])
        self.assertEqual(evidence_direction(n, n), "insufficient")
        q = compare(cohort(positive=False), "statements_as_tools")
        self.assertLess(q["lift"], 1)
        self.assertEqual(evidence_direction(q, q), "negative")


class ScorerTest(unittest.TestCase):
    def setUp(self):
        positive = cohort()
        negative = cohort(positive=False)
        def patterns(rows):
            return pattern_library([
                Observation(r.video, r.hit, r.robust, r.borderline, r.multiple,
                            {p.id: r.features.get(p.id) for p in PATTERNS}) for r in rows
            ])
        self.library = {
            "schema_version": PATTERN_LIBRARY_SCHEMA_VERSION,
            "tag_fingerprint": tag_fingerprint(),
            "tracks": {
                "youtube_long": patterns(positive), "tiktok": patterns(negative), "instagram": patterns([]),
            },
        }

    def test_score_rejects_a_different_rule_with_the_same_pattern_ids(self):
        revised = (replace(PATTERNS[0], terms=(r"\bsynthetic\b",)), *PATTERNS[1:])
        with patch("contf.sam_features.PATTERNS", revised), self.assertRaisesRegex(ValueError, "rebuild patterns.json"):
            score_track(self.library, "youtube_long", "Read a balance sheet")

    def test_score_rejects_legacy_library_with_no_tag_fingerprint(self):
        legacy = {**self.library, "schema_version": 1}
        del legacy["tag_fingerprint"]
        with self.assertRaisesRegex(ValueError, "missing or mismatched tag fingerprint"):
            score_track(legacy, "youtube_long", "Read a balance sheet")

    def test_score_is_track_specific_and_irrelevant_concept_not_mixed(self):
        title = "Read a balance sheet"
        long = score_track(self.library, "youtube_long", title, "Payroll is due before cash arrives.")
        short = score_track(self.library, "tiktok", title)
        self.assertGreater(long["evidence_score"], 50)
        self.assertLess(short["evidence_score"], 50)
        self.assertEqual(long["scored_patterns"][0]["id"], "statements_as_tools")
        self.assertEqual(long["concept_tags_not_scored"], ["cash_due_before_cash_in", "payroll_pressure"])
        self.assertIsNone(score_track(self.library, "instagram", title)["evidence_score"])

    def test_concept_only_proxy_not_a_grade_when_no_match(self):
        value = score_track(self.library, "youtube_long", " ", "News from Sam")
        self.assertEqual(value["mode"], "concept_proxy")
        self.assertIsNone(value["evidence_score"])
        self.assertIn("concept_as_hypothetical_public_text_not_validated_on_internal_briefs", value["reasons"])
        with self.assertRaises(ValueError):
            score_track(self.library, "youtube_long", "", "", -1)


class CLITest(unittest.TestCase):
    def run_sam(self, *args):
        stdout = StringIO()
        with patch("sys.argv", ["contf", "sam-patterns", *map(str, args)]), redirect_stdout(stdout):
            self.assertEqual(main(), 0)
        return stdout.getvalue()

    def test_synthetic_csv_build_score_and_replay(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp)
            output = source / "output"
            for track in TRACKS:
                with (source / f"{track}.csv").open("w", encoding="utf-8", newline="") as handle:
                    writer = csv.writer(handle)
                    writer.writerow(("track", "platform", "id", "channel_id", "account", "dimension",
                                     "url", "title", "duration", "views", "views_precision"))
                    if track == "youtube_long":
                        for creator in range(5):
                            account = f"SYNTHETIC-{creator}"
                            for index in range(10):
                                title = "Read a balance sheet" if index in (0, 1, 2, 4, 5) else "Shop update"
                                writer.writerow((track, "youtube", f"{account}-{index}", account, account,
                                                 "accounting_cash_flow", "", title, 420,
                                                 400 if index < 4 else 100, 0))
            self.assertIn("youtube_long: descriptive_baseline; 5 accounts, 20/50 hits",
                          self.run_sam("build", "--input", source, "--output", output))
            score = json.loads(self.run_sam("score", "--library", output / "patterns.json", "--track",
                                           "youtube_long", "--title", "Read a balance sheet"))
            self.assertGreater(score["evidence_score"], 50)
            replay = self.run_sam("replay", "--input", source, "--expected", output)
            self.assertIn("Byte-identical baselines.json:", replay)
            self.assertIn("Byte-identical patterns.json:", replay)


if __name__ == "__main__":
    unittest.main()
