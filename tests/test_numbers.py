"""Every headline number in the README is re-read from the recorded result files.

If a result file changes, or a number in the README is edited by hand, this test fails and names the number. Each
check is (what the README says, the value recomputed from results/*.json, formatted the same way).
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def load(name):
    return json.loads((ROOT / "results" / name).read_text())


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def sealed_metric(metric):
    return next(t for t in load("sealed.json")["tests"] if t["metric"] == metric)


def claims():
    out = []
    add = lambda label, text: out.append((label, text))

    d, c, m, p = (sealed_metric(k) for k in ("approved_default_rate", "fault_values_corrected_overall",
                                              "months_over_target", "profit"))
    add("headline defaults", f"**{pct(d['trustchain_mean'])}** vs {pct(d['fixed_mean'])}")
    add("headline lies caught", f"**{pct(c['trustchain_mean'], 0)}** vs {pct(c['fixed_mean'], 0)}")
    add("headline promise", f"**{m['trustchain_mean']:.1f}** vs {m['fixed_mean']:.1f}")
    add("headline profit", f"**+{round((p['trustchain_mean'] / p['fixed_mean'] - 1) * 100)}%**")
    add("sealed wins", f"{d['trustchain_better']}/20, {c['trustchain_better']}/20 and {m['trustchain_better']}/20")
    add("sealed profit wins", f"earned more on {p['trustchain_better']}/20")

    s = load("same_approval.json")["summary"]
    add("approval rates", f"TrustChain approves {pct(s['as_run_approval_rate']['trustchain'])} of applicants and the "
                          f"typical pipeline {pct(s['as_run_approval_rate']['typical'])}")
    at = s["at_typical_rate"]
    add("same volume defaults", f"{pct(at['default_rate']['trustchain_mean'])} vs {pct(at['default_rate']['typical_mean'])} defaults "
                                f"({at['default_rate']['trustchain_better']} of 20 draws)")
    add("same volume profit", f"{round((at['profit']['trustchain_mean'] / at['profit']['typical_mean'] - 1) * 100)}% more profit")
    eq = s["same_approvals_and_reviews_per_1000"]
    add("same approvals and reviews", f"{eq['trustchain']['defaults']:.1f} vs {eq['typical_same_reviews']['defaults']:.1f} defaults per 1,000")

    g = load("grey_zone.json")["summary"]
    add("grey zone reviews", f"{round(g['as_run']['per_1000']['reviews'])} to {round(g['grey_to_reject_line']['per_1000']['reviews'])} per 1,000")
    add("grey zone profit", f"lowers profit in {20 - g['grey_to_reject_line']['profit_vs_as_run']['trustchain_better']} of 20 draws")

    r = load("reader_eval.json")
    add("reader unseen layouts", f"{pct(r['field_accuracy']['held_out_formats']['llm'])} of figures right, against "
                                 f"{pct(r['field_accuracy']['held_out_formats']['rules'])}")
    add("reader wrong values", f"{r['verifier']['wrong_values_accepted']} wrong values accepted")

    i = load("injection_eval.json")["summary"]
    add("injection", f"{i['cases']} prompt-injection attacks | {round(i['attack_auto_approved']['trustchain'] * i['cases'])} loans "
                     f"auto-approved (a typical pipeline: {round(i['attack_auto_approved']['typical_pipeline'] * i['cases'])} of {i['cases']})")

    q = load("copilot_eval.json")["summary"]
    add("copilot", f"{q['fully_correct']} of {q['questions']} right")

    rv = load("reviewer_errors.json")["summary"]
    add("reviewer fooled", f"stay at {pct(rv['0.5']['defaults_among_approved'])} (typical pipeline {pct(rv['typical']['defaults_among_approved'])})")

    a = load("audit_checks.json")
    gw, gt = a["guarantee"]["trustchain"], a["guarantee"]["fixed"]
    add("promise kept", f"in {gw['whole_period']['draws_within_promise']} of 20 draws (typical pipeline: "
                        f"{gt['whole_period']['draws_within_promise']} of 20); after the downturn in "
                        f"{gw['after_downturn']['draws_within_promise']} of 20 (typical: {gt['after_downturn']['draws_within_promise']} of 20)")
    at_ = a["attribution"]
    found = at_["counts"]["named_exact_document"] + at_["counts"]["several_errors_together"]
    add("audit", f"Audit of {at_['audited_defaults']:,} bad loans")
    add("audit found", f"found it in {found} of {at_['evidence_to_blame']}")

    e = {run["target_default_rate_approved"]: run["aggregate"] for run in load("external_lendingclub.json")["runs"]}
    add("external lies", f"({pct(e[0.12]['trustchain']['fault_values_corrected_overall'], 0)} vs {pct(e[0.12]['fixed']['fault_values_corrected_overall'], 0)})")
    add("external 12%", f"approves only {pct(e[0.12]['trustchain']['final_approve_rate'], 0)}")
    add("external 18%", f"approves {pct(e[0.18]['trustchain']['final_approve_rate'], 0)} and has fewer defaults than the typical "
                        f"pipeline ({pct(e[0.18]['trustchain']['approved_default_rate'])} vs {pct(e[0.18]['fixed']['approved_default_rate'])})")

    rows = load("same_approval.json")["per_seed"]

    def per_1000(r, who):
        x = r[who]
        n = x["approved"] / x["approval_rate"]
        return x["approved"] * 1000 / n, x["approved"] * x["default_rate"] * 1000 / n

    mean = lambda v: sum(v) / len(v)
    ta, td = (mean([per_1000(r, "typical_as_run")[k] for r in rows]) for k in (0, 1))
    ca, cd = (mean([per_1000(r, "trustchain_as_run")[k] for r in rows]) for k in (0, 1))
    add("impact typical", f"the typical pipeline approves **{ta:.0f}** and **{td:.0f}** are not repaid")
    add("impact trustchain", f"TrustChain approves **{ca:.0f}** and **{cd:.0f}** are not repaid")
    add("impact turned away", f"about {(ta - ca) - (td - cd):.0f} more applicants who would have repaid")

    b = load("benchmark.json")
    add("speed", f"{int(b['decisions_per_second'])} decisions per second per CPU core")
    return out


class ReadmeNumbers(unittest.TestCase):
    """Each number below is recomputed from the result files and must appear in the README exactly."""

    def test_every_headline_number_matches_the_result_files(self):
        missing = [f"{label}: README should say {text!r}" for label, text in claims() if text not in README]
        self.assertEqual(missing, [], "\n" + "\n".join(missing))

    def test_the_check_covers_enough_numbers(self):
        self.assertGreaterEqual(len(claims()), 25)


if __name__ == "__main__":
    unittest.main()
