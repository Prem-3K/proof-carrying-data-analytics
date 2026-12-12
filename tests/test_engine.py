"""Run with:  python -m unittest discover -s tests -v   (or: pytest)"""
import io
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pcda.engine import CANNOT_SHORT, NOT_FOUND, VERIFIED, analyze, suggest  # noqa: E402
from pcda.loader import cross_dataset_checks, load_dataset  # noqa: E402

SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data")


def load(name):
    with open(os.path.join(SAMPLE, name), "rb") as f:
        return load_dataset(name, f.read())


def csv_ds(text, name="t.csv"):
    return load_dataset(name, text.encode())


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.S = load("sales_sept.csv")
        cls.B = load("billing_sept.csv")
        cls.M = load("sales_messy.csv")

    def val(self, r, label=None):
        self.assertEqual(r.kind, "answer", f"{r.kind}: {r.headline} {r.message} {r.reasons}")
        return dict(r.answer_lines)[label] if label else r.answer_lines[0][1]


class TestRowLevel(Base):
    def test_1_exact_row_matching(self):
        r = analyze("What was the unit price for O-1004?", self.S)
        self.assertEqual(self.val(r), "₹32.00")
        self.assertEqual(r.source_records[0]["Order ID"], "O-1004")
        self.assertEqual(analyze("What product had order O-1006?", self.S).answer_lines[0][1], "Stapler")

    def test_2_multi_condition_same_row(self):
        r = analyze("What is the unit price of the Notebook in North?", self.S)
        self.assertEqual(self.val(r), "₹8.50")
        self.assertEqual(r.n_matches, 1)
        self.assertEqual(r.source_records[0]["Product"], "Notebook")
        self.assertEqual(r.source_records[0]["Region"], "North")
        self.assertEqual(self.val(analyze("revenue of the Notebook sold in North", self.S)), "₹102.00")
        self.assertEqual(self.val(analyze("What was the revenue for the Pen Set in South?", self.S)), "₹280.00")

    def test_2b_conditions_not_combined_across_rows(self):
        # Notebook exists in 4 regions and North has 4 products; only ONE row is both.
        ds = csv_ds("Product,Region,Revenue\nNotebook,South,10\nPen,North,99\nNotebook,North,5\n")
        r = analyze("notebook north revenue", ds)
        self.assertEqual(self.val(r), "₹5.00")
        self.assertEqual(r.n_matches, 1)

    def test_3_typo_correction_suggests_not_guesses(self):
        r = analyze("What is the unit price of Noteebok in North?", self.S)
        self.assertEqual(r.kind, "suggest")
        self.assertIn("Notebook", r.headline)
        self.assertEqual(r.options[0]["query"], "What is the unit price of Notebook in North?")
        self.assertEqual(r.answer_lines, [])                      # no answer until the user accepts
        self.assertEqual(r.preview.source_records[0]["Unit Price"], "₹8.50")
        accepted = analyze(r.options[0]["query"], self.S)
        self.assertEqual(self.val(accepted), "₹8.50")
        self.assertEqual(accepted.overall, VERIFIED)

    def test_3b_many_typos(self):
        for typo, fix in [("Noteook", "Notebook"), ("nort", "North"), ("complet", "Complete"),
                          ("desk lmap", "Desk Lamp"), ("nroth", "North"), ("notebok", "Notebook")]:
            r = analyze(typo, self.S)
            self.assertEqual(r.kind, "suggest", typo)
            self.assertIn(fix, r.headline, typo)

    def test_4_case_whitespace_insensitive(self):
        base = self.val(analyze("notebook north revenue", self.S))
        for q in ["NOTEBOOK   NORTH  REVENUE", " Notebook north Revenue ", "NoTeBoOk, North: revenue?"]:
            self.assertEqual(self.val(analyze(q, self.S)), base, q)

    def test_5_no_match_behaviour(self):
        # both values exist but never together
        ds = csv_ds("Product,Region,Revenue\nNotebook,South,10\nPen,North,99\n")
        r = analyze("notebook north revenue", ds)
        self.assertEqual(r.kind, "not_found")
        self.assertEqual(r.headline, NOT_FOUND)
        self.assertTrue(any("No matching records" in x for x in r.reasons))
        self.assertEqual(r.answer_lines, [])

    def test_6_multiple_fuzzy_matches(self):
        ds = csv_ds("Item,Qty\nMarker,3\nMarket,4\n")
        r = analyze("markes", ds)
        self.assertEqual(r.kind, "clarify")
        self.assertEqual(sorted(o["label"] for o in r.options), ["Marker", "Market"])
        self.assertEqual(r.answer_lines, [])

    def test_7_multiple_matching_rows_not_picked_arbitrarily(self):
        r = analyze("revenue west", self.S)
        self.assertEqual(r.kind, "clarify")
        self.assertIn("4 matching records", r.headline)
        self.assertEqual(r.answer_lines, [])
        tot = analyze("total revenue west", self.S)
        west = pd.read_csv(os.path.join(SAMPLE, "sales_sept.csv")).query("Region == 'West'")["Revenue"].sum()
        self.assertEqual(self.val(tot), f"₹{west:,.2f}")
        self.assertEqual(tot.overall, VERIFIED)

    def test_7b_identical_values_across_rows_are_answered(self):
        r = analyze("desk lamp unit price", self.S)   # 4 rows, all 32.0
        self.assertEqual(self.val(r), "₹32.00")
        self.assertEqual(r.n_matches, 4)

    def test_8_nonexistent_column(self):
        for q in ["What is the employee satisfaction score?", "show profit margin", "average discount"]:
            r = analyze(q, self.S)
            self.assertEqual(r.kind, "not_found", q)
            self.assertEqual(r.headline, NOT_FOUND)
            self.assertTrue(r.reasons and "Required column does not exist" in r.reasons[0], q)
            self.assertEqual(r.answer_lines, [])
            self.assertEqual(r.group_table, [])

    def test_9_source_record_display(self):
        r = analyze("notebook north revenue", self.S)
        rec = r.source_records[0]
        self.assertEqual(list(rec), list(self.S[0].df.columns))
        self.assertEqual(rec["Order ID"], "O-1001")
        self.assertEqual(rec["Units"], "12")
        self.assertEqual(rec["Unit Price"], "₹8.50")
        self.assertEqual(rec["Revenue"], "₹102.00")
        self.assertEqual(rec["Status"], "Complete")
        self.assertTrue(r.code_executed and r.verification_passed)
        self.assertTrue(any("ALL conditions" in c for c in r.verification_checks))


class TestKeywordSearch(Base):
    def test_short_queries(self):
        cases = {
            "desklamp unit price": "₹32.00", "desk lamp price": "₹32.00", "unit price desk lamp": "₹32.00",
            "notebook north revenue": "₹102.00", "pen set south": None, "O-1004": None, "o1004": None, "1004": None,
        }
        for q, exp in cases.items():
            r = analyze(q, self.S)
            if exp:
                self.assertEqual(self.val(r), exp, q)
            else:
                self.assertEqual(r.kind, "ask_target", q)
                self.assertEqual(r.answer_lines, [], q)           # never guesses a target field

    def test_no_target_guessing_offers_real_columns(self):
        r = analyze("desk lamp", self.S)
        self.assertEqual(r.kind, "ask_target")
        self.assertIn("Desk Lamp found", r.headline)
        labels = [o["label"] for o in r.options]
        for c in ["Unit Price", "Revenue", "Units", "Status"]:
            self.assertIn(c, labels)
        self.assertEqual(r.n_matches, 4)
        r2 = analyze("north region", self.S)
        self.assertEqual(r2.headline, "North region found.")

    def test_schema_mapping_not_hardcoded_to_one_dataset(self):
        ds = csv_ds("Item,Zone,Cost,Qty\nPen,Alpha,2.5,10\nBook,Beta,7,3\n")
        self.assertEqual(self.val(analyze("pen price", ds)), "₹2.50")     # price -> Cost (schema-derived)
        self.assertEqual(self.val(analyze("pen price", ds, currency_symbol="")), "2.50")
        self.assertEqual(self.val(analyze("book quantity", ds)), "3")
        self.assertEqual(analyze("alpha", ds).headline, "Alpha found.")

    def test_typo_in_keyword_query(self):
        r = analyze("notebok north price", self.S)
        self.assertEqual(r.kind, "suggest")
        self.assertEqual(r.options[0]["query"], "Notebook north price")
        self.assertEqual(r.preview.answer_lines[0][1], "₹8.50")

    def test_aggregations_and_grouping(self):
        self.assertEqual(analyze("total revenue", self.S).overall, VERIFIED)
        g = analyze("revenue by region", self.S)
        self.assertEqual(len(g.group_table), 4)
        self.assertEqual(g.overall, VERIFIED)
        self.assertEqual(self.val(analyze("how many orders north", self.S), "Matching records"), "4")
        self.assertEqual(analyze("highest revenue", self.S).source_records[0]["Revenue"], "₹340.00")

    def test_autocomplete_uses_dataset(self):
        self.assertIn("Desk Lamp", [s["label"] for s in suggest("desk", self.S)])
        self.assertIn("North", [s["label"] for s in suggest("nor", self.S)])
        self.assertIn("Desk Lamp", [s["label"] for s in suggest("desklamp", self.S)])
        labels = [s["label"] for s in suggest("pr", self.S)]
        self.assertIn("Unit Price", labels)
        self.assertIn("Revenue", labels)
        self.assertEqual(suggest("", self.S), [])


class TestMissingInformation(Base):
    def assert_not_found(self, q, reason_part, ds=None):
        r = analyze(q, ds or self.S)
        self.assertEqual(r.kind, "not_found", q)
        self.assertEqual(r.headline, "DATA NOT FOUND IN THE PROVIDED DOCUMENT")
        self.assertEqual(r.message, "I couldn't find the information required to answer this question in the uploaded dataset.")
        self.assertTrue(any(reason_part in x for x in r.reasons), (q, r.reasons))
        self.assertEqual(r.answer_lines, [])
        self.assertEqual(r.group_table, [])
        self.assertEqual(r.code, "")
        self.assertEqual(r.overall, NOT_FOUND)
        return r

    def test_nonexistent_category(self):
        self.assert_not_found("What is the revenue of customers from Mars?", "does not exist")
        self.assert_not_found("revenue Antarctica", "Requested value/category does not exist")

    def test_invalid_date(self):
        self.assert_not_found("What was the revenue on September 31?", "not valid")
        self.assert_not_found("revenue on 2026-02-30", "not valid")

    def test_date_not_present(self):
        self.assert_not_found("revenue on 2026-12-25", "Requested date is not present")
        self.assert_not_found("units on sept 30", "Requested date is not present")

    def test_missing_column(self):
        self.assert_not_found("What is the employee satisfaction score?", "Required column does not exist")

    def test_date_question_without_date_column(self):
        ds = csv_ds("Product,Revenue\nPen,5\n")
        self.assert_not_found("revenue on 2026-09-01", "no date column", ds)

    def test_no_dataset(self):
        r = analyze("anything", [])
        self.assertEqual(r.headline, NOT_FOUND)

    def test_valid_date_still_works(self):
        r = analyze("revenue on 2026-09-04", self.S)
        self.assertEqual(self.val(r), "₹160.00")


class TestOriginalWorkflow(Base):
    def test_csv_and_xlsx_upload(self):
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as w:
            pd.read_csv(os.path.join(SAMPLE, "sales_sept.csv")).to_excel(w, sheet_name="Sales", index=False)
            pd.DataFrame({"A": [1]}).to_excel(w, sheet_name="Other", index=False)
        dss = load_dataset("book.xlsx", buf.getvalue())
        self.assertEqual([d.name for d in dss], ["book.xlsx [Sales]", "book.xlsx [Other]"])
        r = analyze("notebook north revenue", dss)
        self.assertEqual(self.val(r), "₹102.00")
        self.assertIn("read_excel", r.code)

    def test_generated_code_is_runnable_proof(self):
        r = analyze("total revenue north", self.S)
        os.makedirs("/tmp/pcda_proof", exist_ok=True)
        pd.read_csv(os.path.join(SAMPLE, "sales_sept.csv")).to_csv("/tmp/pcda_proof/sales_sept.csv", index=False)
        cwd = os.getcwd()
        try:
            os.chdir("/tmp/pcda_proof")
            ns = {}
            exec(r.code, ns)
        finally:
            os.chdir(cwd)
        exp = pd.read_csv(os.path.join(SAMPLE, "sales_sept.csv")).query("Region == 'North'")["Revenue"].sum()
        self.assertAlmostEqual(ns["result"]["values"]["Revenue"], exp)
        self.assertEqual(ns["result"]["n_rows"], 4)

    def test_quality_checks(self):
        w = " | ".join(self.M[0].warnings)
        for part in ["Missing values", "Duplicate rows", "Duplicate IDs", "Invalid dates", "Ambiguous dates", "Currency inconsistency"]:
            self.assertIn(part, w)
        self.assertEqual(self.M[0].quality, "Poor")
        self.assertEqual(self.S[0].quality, "Good")

    def test_conflicting_values_between_datasets(self):
        warns, conf = cross_dataset_checks(self.S + self.B)
        self.assertTrue(warns and "O-1007" in warns[0])
        r = analyze("revenue o-1007", self.S + self.B)
        self.assertEqual(r.kind, "cannot")
        self.assertEqual(r.overall, CANNOT_SHORT)
        self.assertEqual(self.val(analyze("revenue o-1001", self.S + self.B)), "₹102.00")

    def test_mixed_currency_blocks_totals(self):
        r = analyze("total revenue", self.M)
        self.assertEqual(r.kind, "cannot")
        ok = analyze("total revenue north", self.M)       # matching rows are all ₹
        self.assertEqual(ok.kind, "answer")

    def test_ambiguous_dates_block_date_filters(self):
        self.assertEqual(analyze("revenue on 2026-09-04", self.M).kind, "cannot")

    def test_missing_value_in_single_record(self):
        self.assertEqual(analyze("revenue M-2004", self.M).kind, "cannot")

    def test_trust_report_fields(self):
        r = analyze("notebook north revenue", self.S)
        self.assertEqual((r.code_executed, r.verification_passed, r.overall, r.data_quality), (True, True, VERIFIED, "Good"))

    def test_verification_catches_wrong_result(self):
        from pcda.engine import verify
        plan = {"ds": self.S[0], "conds": [("Product", "Notebook")], "date_conds": [], "date_col": None,
                "targets": ["Revenue"], "agg": "sum", "group": None, "mode": "agg"}
        bad = {"n_rows": 4, "row_index": [0, 2, 6, 9], "values": {"Revenue": 1.0}}
        ok, _ = verify(self.S[0], plan, bad)
        self.assertFalse(ok)

    def test_non_numeric_sum_refused(self):
        self.assertEqual(analyze("total status", self.S).kind, "cannot")


def _crowd_csv(rows=120):
    """A log shaped like a real-world monitoring file: clock times + a mostly-empty Incident column."""
    zones = ["Main Gate", "Food Court", "Parking", "Stage Area", "Exit Ramp"]
    times = ["07:00", "09:00", "11:00", "13:00", "15:00", "17:00"]
    lines = ["Zone,Time,Crowd Count,Temperature,Incident"]
    for i in range(rows):
        inc = ["Crowd surge", "Medical", "Lost child", "Fire alarm"][i % 4] if i % 7 == 0 else ""
        lines.append(f"{zones[i % 5]},{times[(i // 5) % 6]},{100 + (i * 37) % 800},{24 + i % 14},{inc}")
    return "\n".join(lines)


class TestFalseAlarmsAndAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.C = csv_ds(_crowd_csv(), "crowd.csv")
        cls.d = cls.C[0]

    def test_clock_times_are_not_dates(self):
        self.assertIn("Time", self.d.time_cols)
        self.assertNotIn("Time", self.d.date_cols)
        self.assertFalse([w for w in self.d.warnings if "Invalid dates" in w])

    def test_mostly_empty_column_is_a_note_not_an_error(self):
        self.assertIn("Incident", self.d.sparse_cols)
        self.assertFalse([w for w in self.d.warnings if "Missing values" in w and "Incident" in w])
        self.assertTrue([n for n in self.d.notes if "Incident" in n and "mostly empty" in n])
        self.assertEqual(self.d.quality, "Good")

    def test_sparse_column_still_warns_when_the_question_uses_it(self):
        r = analyze("count incident", self.C)
        self.assertTrue(any("Incident" in w and "mostly empty" in w for w in r.warnings) or r.kind != "answer")

    def test_small_table_missing_values_still_warn(self):
        d = csv_ds("Order ID,Qty\nA-1,5\nA-2,\nA-3,7\n")[0]
        self.assertTrue(any("Missing values" in w for w in d.warnings))

    def test_fully_invalid_date_column_is_still_flagged(self):
        d = csv_ds("Order ID,Date,Qty\nA-1,N/A,5\nA-2,soon,6\nA-3,never,7\n")[0]
        self.assertTrue(any("Invalid dates" in w for w in d.warnings))

    def test_real_invalid_date_still_flagged(self):
        self.assertTrue(any("Invalid dates" in w for w in csv_ds(
            "Order ID,Date,Qty\nA-1,2026-09-01,5\nA-2,2026-09-31,6\n")[0].warnings))

    def test_iso_timestamps_are_dates(self):
        d = csv_ds("Order ID,Timestamp,Qty\nA-1,2026-09-01 10:30:00,5\nA-2,2026-09-02T08:00:00,6\n")[0]
        self.assertIn("Timestamp", d.date_cols)
        self.assertFalse(d.date_cols["Timestamp"].invalid)
        self.assertEqual(analyze("total Qty on 2026-09-02", [d]).overall, VERIFIED)

    def test_time_labels_are_searchable_and_verified(self):
        r = analyze("average Temperature 07:00", self.C)
        self.assertEqual(r.overall, VERIFIED)

    def test_starters_come_from_the_file_and_all_verify(self):
        from pcda.starters import starter_questions
        qs = starter_questions(self.C)
        self.assertGreaterEqual(len(qs), 4)
        blob = " ".join(qs).lower()
        self.assertNotIn("notebook", blob)
        self.assertNotIn("desk lamp", blob)
        for q in qs:
            self.assertIn(analyze(q, self.C).overall, (VERIFIED,) if " " in q else (VERIFIED, "AWAITING USER INPUT"), q)

    def test_starters_on_samples_all_verify(self):
        from pcda.starters import starter_questions
        for q in starter_questions(self.S_all()):
            self.assertEqual(analyze(q, self.S_all()).overall, VERIFIED, q)

    def S_all(self):
        return load("sales_sept.csv") + load("billing_sept.csv") + load("sales_messy.csv")

    def test_trace_has_five_steps_and_reports_real_verification(self):
        r = analyze("average Crowd Count by Zone", self.C)
        self.assertEqual([t["step"][0] for t in r.trace], list("12345"))
        verify_line = " ".join(r.trace[3]["lines"])
        self.assertIn(f"{len(r.verification_checks)} of {len(r.verification_checks)}", verify_line)
        self.assertIn("VERIFIED", " ".join(r.trace[4]["lines"]))

    def test_trace_for_refusal_says_refused(self):
        r = analyze("what is the staff salary", self.C)
        self.assertEqual(r.kind, "not_found")
        self.assertIn("Refused", " ".join(r.trace[4]["lines"]))
        self.assertIn("No code was run", " ".join(r.trace[2]["lines"]))

    def test_unknown_things_are_still_not_found(self):
        self.assertEqual(analyze("crowd count on Mars", self.C).kind, "not_found")


if __name__ == "__main__":
    unittest.main()
