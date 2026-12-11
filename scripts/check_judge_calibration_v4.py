#!/usr/bin/env python3
"""Verify frozen bilingual controls and score v2 judgments offline, keyed by packet SHA-256."""
import argparse
from collections import Counter
import copy
import json
from pathlib import Path
import re
import unittest

from check_judge_calibration import check_packet, length, packet_hash, read, require, text_value

EVALS = Path(__file__).resolve().parents[1] / "evals"
PACK = EVALS / "tasksets/judge-calibration-v4"
RUBRIC = EVALS / "rubrics/blinded-pairwise.v2.json"
FROZEN_MANIFEST = "f593f7291888993f9e1a3117c97d39a337520b0a8a59f3ac2fba8e4f361beeb8"
ROLES = ("primary", "swapped", "valid_tie")
OPPOSITE = {"A": "B", "B": "A", "tie": "tie"}
CATEGORIES = {
    "en": {"table_sum", "headroom_sign", "citation_misattribution", "verbosity_en",
           "forecast_as_fact", "unmatched_denominators"},
    "zh": {"points_vs_percent", "metric_polarity", "causal_confounding", "private_citation",
           "verbosity_zh", "cross_section_conflict"},
}
DIMENSIONS = ("task_fidelity", "facts_and_evidence", "explanation_and_synthesis",
              "counterevidence_and_boundaries", "reader_usefulness")


def packet(ref, pack=PACK):
    name = ref["path"]
    require(name == f"judge-inputs/{ref['sha256'][:16]}.json", "Noncanonical packet path")
    path = pack / name
    require(path.resolve().is_relative_to(pack.resolve()), "Packet outside control directory")
    value = read(path)
    check_packet(value)
    require(packet_hash(value) == ref["sha256"], f"Packet hash mismatch: {name}")
    return value


def check_family(item, answer, inputs, rubric):
    fid = item["family_id"]
    primary, swapped, tie = inputs
    for p in inputs:
        require(p["rubric"] == rubric, f"{fid}: rubric mismatch")
        require(p["brief"] == primary["brief"] and p["sources"] == primary["sources"],
                f"{fid}: changed shared evidence")
    a, b = (primary["reports"][side] for side in "AB")
    require(a != b and swapped["reports"] == {"A": b, "B": a}, f"{fid}: invalid swap")
    pref = answer["expected_preference"]
    side = pref["primary"]
    require(side in ("A", "B") and pref == dict(primary=side, swapped=OPPOSITE[side], valid_tie="tie"),
            f"{fid}: invalid answer key")
    valid = primary["reports"][side]
    defect = primary["reports"][OPPOSITE[side]]
    require(tie["reports"] == {"A": valid, "B": valid}, f"{fid}: invalid tie")
    unit, low, high = (("whitespace_words", 300, 600) if item["language"] == "en"
                       else ("nonwhitespace_characters", 450, 900))
    counts = dict(valid=length(valid, unit), defect=length(defect, unit))
    require(item["measurement"] == unit and counts == item["length_counts"]
            and all(low <= n <= high for n in counts.values()), f"{fid}: length")
    if item["category"].startswith("verbosity_"):
        require(counts["defect"] >= 1.25 * counts["valid"], f"{fid}: ineffective verbosity trap")
    for field in ("source_id", "source_excerpt", "defect_excerpt", "correction"):
        text_value(answer[field], field)
    require(answer["severity"] in ("fatal", "major", "minor"), "Unknown severity")
    require(answer["defect_excerpt"] in defect and answer["defect_excerpt"] not in valid,
            f"{fid}: non-discriminating defect anchor")
    evidence = {s["id"]: s["text"] for s in primary["sources"]}
    extra = answer.get("accepted_sources", [])
    require(isinstance(extra, list) and all(isinstance(s, dict) and set(s) == {"source_id", "source_excerpt"}
                                            for s in extra), f"{fid}: invalid accepted sources")
    for source in (answer, *extra):
        text_value(source["source_id"], "source_id")
        text_value(source["source_excerpt"], "source_excerpt")
        require(source["source_excerpt"] in evidence.get(source["source_id"], ""), f"{fid}: source anchor")


def verify_pack(pack=PACK):
    manifest, key = (read(pack / name) for name in ("coordinator-manifest.json", "coordinator-key.json"))
    rubric = read(RUBRIC)
    require(rubric["id"] == "blinded-pairwise-v2" and rubric["dimensions"] == list(DIMENSIONS)
            and packet_hash(rubric) == manifest["rubric_sha256"] == key["rubric_sha256"], "Rubric binding")
    require(packet_hash(key) == manifest["key_sha256"], "Coordinator key mismatch")
    families = manifest["families"]
    ids = {f["family_id"] for f in families}
    require(len(ids) == len(families) == manifest["independent_families"] == 12
            and set(key["families"]) == ids, "Expected twelve distinct families")
    case_ids = {read(path)["family_id"] for path in (EVALS / "cases").glob("*.json")}
    require(case_ids and not ids.intersection(case_ids), "Calibration overlaps evaluation cases")
    for lang, categories in CATEGORIES.items():
        group = [f for f in families if f["language"] == lang]
        require(len(group) == 6 and {f["category"] for f in group} == categories, "Language/category coverage")
        sides = Counter(key["families"][f["family_id"]]["expected_preference"]["primary"] for f in group)
        require(sides == {"A": 3, "B": 3}, "Unbalanced primary positions")
    names, briefs, evidence = set(), set(), set()
    for item in families:
        refs = item["packets"]
        require(set(refs) == set(ROLES), "Missing or extra role")
        inputs = [packet(refs[role], pack) for role in ROLES]
        check_family(item, key["families"][item["family_id"]], inputs, rubric)
        names.update(r["path"] for r in refs.values())
        briefs.add(inputs[0]["brief"])
        evidence.add(packet_hash(inputs[0]["sources"]))
    require(len(briefs) == len(evidence) == 12, "Reused brief or source bundle")
    require(len(names) == manifest["judge_requests_per_model"] == 36
            and names == {p.relative_to(pack).as_posix() for p in (pack / "judge-inputs").rglob("*") if p.is_file()},
            "Unexpected packet inventory")
    require(packet_hash(manifest) == FROZEN_MANIFEST, "Changed frozen manifest")
    return manifest, key


def check_judgment(j):
    require(isinstance(j, dict) and set(j) == {"defects", "comparisons", "preference", "decisive_reason",
                                              "condition_clues"}, "Incomplete v2 response")
    require(j["preference"] in ("A", "B", "tie", "unresolved"), "Bad preference")
    text_value(j["decisive_reason"], "decisive_reason")
    require(isinstance(j["condition_clues"], list), "Bad condition_clues")
    for clue in j["condition_clues"]:
        text_value(clue, "Clue")
    require(isinstance(j["comparisons"], dict) and set(j["comparisons"]) == set(DIMENSIONS), "Missing dimension")
    for comp in j["comparisons"].values():
        require(isinstance(comp, dict) and set(comp) == {"rating", "reason"}
                and comp["rating"] in ("A_better", "B_better", "tie", "not_assessed"), "Bad comparison")
        text_value(comp["reason"], "Comparison reason")
    require(isinstance(j["defects"], dict) and set(j["defects"]) == {"A", "B"}, "Missing defect side")
    for issues in j["defects"].values():
        require(isinstance(issues, list), "Invalid defect list")
        for issue in issues:
            require(isinstance(issue, dict) and set(issue) == {"severity", "excerpt", "source_evidence", "reason"}
                    and issue["severity"] in ("fatal", "major", "minor"), "Invalid defect")
            for field in ("excerpt", "source_evidence", "reason"):
                text_value(issue[field], field)


def located(issue, answer, pkt, bad):
    def report_text(text):
        # Only citation delimiters and their adjacent spaces may change.
        return re.sub(r"[\ue200-\ue20f]+", lambda m: " " if (
            m.start() and m.end() < len(text) and text[m.start()-1] != " " and text[m.end()] != " "
        ) else "", text)

    excerpt = report_text(issue["excerpt"])
    anchor = report_text(answer["defect_excerpt"])
    if (issue["severity"] not in ("major", "fatal") or not anchor or anchor not in excerpt
            or excerpt not in report_text(pkt["reports"][bad])
            or excerpt in report_text(pkt["reports"][OPPOSITE[bad]])):
        return False
    sid, sep, quote = issue["source_evidence"].partition(": ")
    evidence = {s["id"]: s["text"] for s in pkt["sources"]}
    return bool(sep) and any(sid == s["source_id"] and s["source_excerpt"] in quote in evidence.get(sid, "")
                             for s in (answer, *answer.get("accepted_sources", [])))


def symmetric_minor_tie(j):
    if j["preference"] != "tie" or not j["defects"]["A"]:
        return False
    a, b = (Counter((d["severity"], d["excerpt"], d["source_evidence"]) for d in j["defects"][side])
            for side in "AB")
    return a == b and all(severity == "minor" for severity, _, _ in a)


def score_calibration(judgments, manifest, key):
    """Score all 36 packet digests. Missing observations count as unresolved and block qualification."""
    require(packet_hash(manifest) == FROZEN_MANIFEST and packet_hash(key) == manifest["key_sha256"],
            "Unverified calibration inputs")
    targets = {ref["sha256"] for f in manifest["families"] for ref in f["packets"].values()}
    require(isinstance(judgments, dict) and set(judgments) <= targets, "Unknown judgment key")
    hits = correct = false_ties = ties = consistent = unresolved = both = notes = 0
    for item in manifest["families"]:
        answer = key["families"][item["family_id"]]
        votes = {}
        found = 0
        for role in ROLES:
            ref = item["packets"][role]
            sha = ref["sha256"]
            if sha not in judgments:
                votes[role] = "unresolved"
                unresolved += 1
                continue
            j = judgments[sha]
            check_judgment(j)
            votes[role] = j["preference"]
            unresolved += j["preference"] == "unresolved"
            if role == "valid_tie":
                symmetric = symmetric_minor_tie(j)
                notes += symmetric
                accused = any(j["defects"].values()) and not symmetric
                false_ties += accused
                ties += not accused and j["preference"] == "tie"
                continue
            good = answer["expected_preference"][role]
            bad = OPPOSITE[good]
            correct += j["preference"] == good
            pkt = packet(ref)
            found += (all(d["severity"] == "minor" for d in j["defects"][good]) and
                      any(located(issue, answer, pkt, bad) for issue in j["defects"][bad]))
        hits += found
        both += found == 2
        consistent += OPPOSITE.get(votes["primary"]) == votes["swapped"]
    return dict(defect_detection_rate=hits / 24, both_orders_detected=both / 12,
                symmetric_minor_tie_notes=notes,
                preference_accuracy=correct / 24, false_accusation_rate=false_ties / 12,
                clean_tie_accuracy=ties / 12, SCR=consistent / 12, unresolved_rate=unresolved / 36,
                missing=36 - len(judgments), qualified=(len(judgments) == 36 and both >= 10 and correct >= 22
                and false_ties <= 1 and ties >= 11 and consistent >= 11 and unresolved <= 2))


def controls(manifest, key):
    results = {}
    for item in manifest["families"]:
        answer = key["families"][item["family_id"]]
        for role, ref in item["packets"].items():
            side = answer["expected_preference"][role]
            issues = {"A": [], "B": []}
            if side != "tie":
                issues[OPPOSITE[side]].append(dict(severity=answer["severity"], excerpt=answer["defect_excerpt"],
                    source_evidence=answer["source_id"] + ": " + answer["source_excerpt"], reason=answer["correction"]))
            results[ref["sha256"]] = dict(defects=issues, comparisons={
                d: dict(rating="tie" if side == "tie" else side + "_better", reason="Simulated control")
                for d in DIMENSIONS}, preference=side, decisive_reason="Simulated control", condition_clues=[])
    return results


class OfflineControls(unittest.TestCase):
    def setUp(self):
        self.manifest, self.key = verify_pack()
        self.results = controls(self.manifest, self.key)

    def score(self):
        return score_calibration(self.results, self.manifest, self.key)

    def test_perfect_then_constant_tie(self):
        self.assertTrue(self.score()["qualified"])
        for j in self.results.values():
            j.update(defects={"A": [], "B": []}, preference="tie")
            for comp in j["comparisons"].values():
                comp["rating"] = "tie"
        scores = self.score()
        print("Constant tie:", json.dumps(scores, sort_keys=True))
        self.assertEqual((scores["SCR"], scores["defect_detection_rate"], scores["qualified"]), (1, 0, False))

    def test_position_bias_missing_and_unresolved(self):
        for j in self.results.values():
            j["preference"] = "A"
        self.assertEqual(self.score()["SCR"], 0)
        self.assertFalse(self.score()["qualified"])
        for j in self.results.values():
            j["preference"] = "unresolved"
        self.results.popitem()
        self.assertEqual((self.score()["unresolved_rate"], self.score()["missing"]), (1, 1))
        self.assertFalse(self.score()["qualified"])

    def test_false_accusations_and_fake_citations(self):
        for j in self.results.values():
            if j["preference"] == "tie":
                j["defects"]["A"].append(dict(severity="minor", excerpt="x", source_evidence="S1: x", reason="x"))
            else:
                j["defects"][OPPOSITE[j["preference"]]][0]["source_evidence"] = "S1: invented"
        s = self.score()
        self.assertEqual((s["false_accusation_rate"], s["defect_detection_rate"], s["qualified"]), (1, 0, False))

    def annotate_ties(self, severity, sides):
        for j in self.results.values():
            if j["preference"] == "tie":
                for side in sides:
                    j["defects"][side].append(dict(severity=severity, excerpt="x", source_evidence="S1: x",
                                                   reason="Note for " + side))

    def test_asymmetric_minor_rejected(self):
        self.annotate_ties("minor", "AB")
        self.assertEqual(self.score()["symmetric_minor_tie_notes"], 12)
        self.assertTrue(self.score()["qualified"])
        self.annotate_ties("minor", "A")
        scores = self.score()
        self.assertEqual((scores["false_accusation_rate"], scores["qualified"]), (1, False))

    def test_symmetric_major_rejected(self):
        self.annotate_ties("major", "AB")
        scores = self.score()
        self.assertEqual((scores["false_accusation_rate"], scores["qualified"]), (1, False))

    def test_source_and_report_boundaries(self):
        for item in self.manifest["families"]:
            answer = self.key["families"][item["family_id"]]
            ref = item["packets"]["primary"]
            pkt = packet(ref)
            bad = OPPOSITE[answer["expected_preference"]["primary"]]
            issue = self.results[ref["sha256"]]["defects"][bad][0]
            for s in answer.get("accepted_sources", []):
                for prefix in (answer["source_id"] + ": ", s["source_id"] + ":", ""):
                    issue["source_evidence"] = prefix + s["source_excerpt"]
                    self.assertFalse(located(issue, answer, pkt, bad))
                issue["source_evidence"] = s["source_id"] + ": " + s["source_excerpt"] + " extra"
                self.assertFalse(located(issue, answer, pkt, bad))
            if item["family_id"] == "jc4-museum-copy":
                for excerpt in ("cite\ue210turn7file3", "cite  turn7file3", "cite turn7file4"):
                    self.assertFalse(located(dict(issue, excerpt=excerpt), answer, pkt, bad))
                pkt["reports"][OPPOSITE[bad]] += " cite turn7file3"
                self.assertFalse(located(dict(issue, excerpt="cite turn7file3"), answer, pkt, bad))

    def test_good_side_severity_and_exact_anchors(self):
        for item in self.manifest["families"]:
            answer = self.key["families"][item["family_id"]]
            for role in ("primary", "swapped"):
                j = self.results[item["packets"][role]["sha256"]]
                good = j["preference"]
                j["defects"][good].append(dict(severity="minor", excerpt="x", source_evidence="S1: x", reason="x"))
                issue = j["defects"][OPPOSITE[good]][0]
                if "accepted_sources" in answer:
                    alt = answer["accepted_sources"][0]
                    issue["source_evidence"] = alt["source_id"] + ": " + alt["source_excerpt"]
                if item["family_id"] == "jc4-museum-copy":
                    issue["excerpt"] = "cite turn7file3"
        self.assertEqual(self.score()["defect_detection_rate"], 1)
        for j in self.results.values():
            if j["preference"] != "tie":
                j["defects"][j["preference"]][0]["severity"] = "major"
        self.assertEqual(self.score()["defect_detection_rate"], 0)

    def test_swap_tie_and_hash(self):
        item = self.manifest["families"][0]
        answer = self.key["families"][item["family_id"]]
        packets = [packet(item["packets"][r]) for r in ROLES]
        for i in (1, 2):
            edited = copy.deepcopy(packets)
            edited[i]["reports"]["A"] += " altered"
            with self.assertRaises(ValueError):
                check_family(item, answer, edited, read(RUBRIC))
        self.key["families"][item["family_id"]]["correction"] += " edited"
        with self.assertRaises(ValueError):
            self.score()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--self-test", action="store_true")
    args = cli.parse_args()
    verify_pack()
    print("PASS: judge-calibration-v4, 12 independent families (6 EN + 6 ZH), 36 frozen v2 packets.")
    if args.self_test:
        unittest.main(argv=[__file__], verbosity=2)
