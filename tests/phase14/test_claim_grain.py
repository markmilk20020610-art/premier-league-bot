"""FIO-PHASE-14 LINE A：Claim 事实粒度。

两个层次必须分清：
  · `same_fact()` 判"是不是同一条事实主张"
  · `partition()` 把一条 claim 下的证据拆成若干事实组

这里既跑任务书要求的 7 类黄金场景，也把 PHASE-13 的三条真实过并案例
（chain13.db 原文标题）固化成回归用例——它们是这次修改的**理由**，
不能只留构造样本。
"""

import unittest

import claim_grain as cg


def sig(title, desc="", *, subject="", predicate="", at="2026-11-18T19:00:00Z",
        domain="bbc.co.uk", wire="", body=""):
    return cg.signature(title, desc, subject_key=subject, predicate=predicate,
                        published_at=at, domain=domain, wire=wire, body=body)


class SameFactGoldenTest(unittest.TestCase):
    """任务书 LINE A 要求的七类场景。"""

    def test_same_event_three_independent_reports(self):
        a = sig("Leicester City split with sponsor after porn actress complaints",
                at="2026-11-18T19:10:00Z", domain="bbc.co.uk",
                subject="leicester", predicate="COMMERCIAL")
        b = sig("Leicester part ways with BC Game after sponsor's partnership "
                "with porn actor", at="2026-11-18T19:01:00Z", domain="theguardian.com",
                subject="leicester", predicate="COMMERCIAL")
        c = sig("Leicester end BC Game sponsorship over porn actor row",
                at="2026-11-18T20:30:00Z", domain="skysports.com",
                subject="leicester", predicate="COMMERCIAL")
        groups = cg.partition([a, b, c])
        self.assertEqual(len(groups), 1, "三家独立报道同一件事必须归为一组")
        self.assertEqual(len(groups[0]["members"]), 3)

    def test_same_wire_copy_three_carriers(self):
        base = ("Manchester United have appointed Mauricio Pochettino as head coach "
                "on a three-year deal, the club confirmed on Tuesday.")
        a = sig("Pochettino appointed Manchester United head coach", desc=base,
                at="2026-11-18T10:00:00Z", domain="bbc.co.uk",
                subject="p:mauricio-pochettino", predicate="APPOINTMENT",
                wire="reuters")
        b = sig("Pochettino takes charge at Manchester United", desc=base,
                at="2026-11-18T10:20:00Z", domain="mirror.co.uk",
                subject="p:mauricio-pochettino", predicate="APPOINTMENT",
                wire="reuters")
        c = sig("Manchester United confirm Pochettino appointment", desc=base,
                at="2026-11-18T11:00:00Z", domain="standard.co.uk",
                subject="p:mauricio-pochettino", predicate="APPOINTMENT",
                wire="reuters")
        groups = cg.partition([a, b, c])
        self.assertEqual(len(groups), 1, "同一份通稿必须是一组")

    def test_same_person_different_events(self):
        a = sig("Michael Carrick gets chance of immediate return after Man Utd "
                "sacking as boss agrees move", at="2026-11-18T07:58:00Z",
                domain="mirror.co.uk", subject="p:michael-carrick",
                predicate="DEPARTURE")
        b = sig("Sacked Man United manager Michael Carrick looks relieved as he "
                "watches The Courteeners at gig in London",
                at="2026-11-16T09:29:00Z", domain="dailymail.com",
                subject="p:michael-carrick", predicate="DEPARTURE")
        groups = cg.partition([b, a])
        self.assertEqual(len(groups), 2, "同一个人、两件事，必须拆开")

    def test_same_club_different_phases(self):
        a = sig("Manchester City charges: Were any of club's current players "
                "signed during charges period?", at="2026-10-13T10:13:00Z",
                domain="bbc.co.uk", subject="mancity", predicate="DISCIPLINE")
        b = sig("Premier League sent clear 'justice' warning over Man City appeal "
                "after sponsor threat", at="2026-11-18T16:56:00Z",
                domain="mirror.co.uk", subject="mancity", predicate="DISCIPLINE")
        groups = cg.partition([a, b])
        self.assertEqual(len(groups), 2, "相隔 5 周的两件事必须拆开")

    def test_similar_titles_different_facts(self):
        a = sig("Manchester United announce major Pochettino decision",
                desc="United have decided to keep the coach for next season after "
                     "a review of results and training standards.",
                at="2026-11-18T10:00:00Z", domain="bbc.co.uk",
                subject="manutd", predicate="APPOINTMENT")
        b = sig("Manchester United announce major stadium decision",
                desc="The club confirmed a £1.3bn plan to rebuild the south stand "
                     "and increase capacity to 88,000 seats.",
                at="2026-11-18T10:05:00Z", domain="theguardian.com",
                subject="manutd", predicate="OTHER")
        groups = cg.partition([a, b])
        self.assertEqual(len(groups), 2, "标题同句式但事实不同，不得合并")

    def test_appointment_vs_departure_phases(self):
        a = sig("Tony Mowbray steps down as Blackburn Rovers manager",
                at="2026-11-18T09:00:00Z", domain="bbc.co.uk",
                subject="p:tony-mowbray", predicate="DEPARTURE")
        b = sig("Tony Mowbray appointed Birmingham City manager on two-year deal",
                at="2026-11-18T15:00:00Z", domain="skysports.com",
                subject="p:tony-mowbray", predicate="APPOINTMENT")
        groups = cg.partition([a, b])
        self.assertEqual(len(groups), 2, "离任与到任是不同阶段、不同事实")

    def test_follow_up_confirmation_is_same_fact(self):
        a = sig("Leicester City split with sponsor after porn actress complaints",
                at="2026-11-18T19:10:00Z", domain="bbc.co.uk",
                subject="leicester", predicate="COMMERCIAL")
        b = sig("Leicester City confirm sponsor split after complaints over porn "
                "actress", at="2026-11-20T09:00:00Z", domain="theguardian.com",
                subject="leicester", predicate="COMMERCIAL")
        groups = cg.partition([a, b])
        self.assertEqual(len(groups), 1, "后续确认是同一事实的补充报道")


class RealOverMergeRegressionTest(unittest.TestCase):
    """PHASE-13 三条真实过并（原文取自 chain13.db）。修完必须拆开。"""

    def test_pochettino_three_different_stories(self):
        items = [
            sig("Man United Confidential: Mauricio Pochettino to be given money to "
                "spend in January as club target recruits in THREE positions - and "
                "surprise at popular coach's sacking",
                desc="Published: 17:00 EST, 17 November 2026 Updated: 18:00",
                at="2026-11-17T17:00:00Z", domain="dailymail.com",
                subject="p:mauricio-pochettino", predicate="DEPARTURE"),
            sig("How Mauricio Pochettino's culture shock tactics will resurrect Man "
                "United: From 'Murderball' training that leaves players throwing up",
                desc="Published: 02:00 EST, 18 November 2026 Updated: 03:00",
                at="2026-11-18T02:00:00Z", domain="dailymail.com",
                subject="p:mauricio-pochettino", predicate="DEPARTURE"),
            sig("Manchester United confirm FIVE departures as Mauricio Pochettino "
                "overhaul begins", at="2026-11-18T16:01:00Z",
                domain="standard.co.uk", subject="p:mauricio-pochettino",
                predicate="DEPARTURE"),
        ]
        groups = cg.partition(items)
        self.assertEqual(len(groups), 3, "训练法/预算/五人离队是三件事")

    def test_mancity_two_events_five_weeks_apart(self):
        items = [
            sig("Manchester City charges: Were any of club's current players signed "
                "during charges period?", at="2026-10-13T10:13:00Z",
                domain="bbc.co.uk", subject="mancity", predicate="DISCIPLINE"),
            sig("Premier League sent clear 'justice' warning over Man City appeal "
                "after sponsor threat", at="2026-11-18T16:56:00Z",
                domain="mirror.co.uk", subject="mancity", predicate="DISCIPLINE"),
        ]
        groups = cg.partition(items)
        self.assertEqual(len(groups), 2)
        verdict, why = cg.same_fact(items[0], items[1])
        self.assertEqual(verdict, "DIFFERENT")
        self.assertTrue(any("时间窗" in r for r in why), why)

    def test_carrick_gig_vs_reemployment(self):
        items = [
            sig("You're Not Nineteenth Forever! Sacked Man United manager Michael "
                "Carrick looks relieved to be out of the relegation fight as he "
                "watches The Courteeners at gig in London",
                at="2026-11-16T09:29:00Z", domain="dailymail.com",
                subject="p:michael-carrick", predicate="DEPARTURE"),
            sig("Michael Carrick gets chance of immediate return after Man Utd "
                "sacking as boss agrees move", at="2026-11-18T07:58:00Z",
                domain="mirror.co.uk", subject="p:michael-carrick",
                predicate="DEPARTURE"),
        ]
        groups = cg.partition(items)
        self.assertEqual(len(groups), 2)

    def test_leicester_genuine_multi_source_stays_merged(self):
        items = [
            sig("Leicester part ways with BC Game after sponsor’s partnership with "
                "porn actor", at="2026-11-18T19:01:00Z", domain="theguardian.com",
                subject="leicester", predicate="COMMERCIAL"),
            sig("Leicester City split with sponsor after porn actress complaints",
                at="2026-11-18T19:10:00Z", domain="bbc.co.uk",
                subject="leicester", predicate="COMMERCIAL"),
        ]
        groups = cg.partition(items)
        self.assertEqual(len(groups), 1, "唯一真实多源的案例不能被拆掉")


class IdempotencyTest(unittest.TestCase):
    def test_partition_is_deterministic(self):
        items = [
            sig("Tony Mowbray steps down as Blackburn Rovers manager",
                at="2026-11-18T09:00:00Z", subject="p:tony-mowbray"),
            sig("Tony Mowbray appointed Birmingham City manager",
                at="2026-11-18T15:00:00Z", subject="p:tony-mowbray"),
            sig("Blackburn Rovers confirm Tony Mowbray departure",
                at="2026-11-18T10:00:00Z", subject="p:tony-mowbray"),
        ]
        a = cg.partition(list(items))
        b = cg.partition(list(reversed(items)))
        self.assertEqual([g["fact_id"] for g in a], [g["fact_id"] for g in b],
                         "输入顺序不应影响事实分组（锚点按发布时间定）")

    def test_fact_id_stable_for_same_input(self):
        items = [sig("Leicester City split with sponsor after complaints",
                     at="2026-11-18T19:10:00Z", subject="leicester")]
        self.assertEqual(cg.partition(items)[0]["fact_id"],
                         cg.partition(items)[0]["fact_id"])

    def test_boilerplate_does_not_create_false_overlap(self):
        """两条 dailymail 稿子的 RSS 模板句不能算"共享内容词"。"""
        a = sig("Man United Confidential: Pochettino to be given money in January",
                desc="Published: 17:00 EST, 17 November 2026 | Updated: 18:00 EST",
                at="2026-11-17T17:00:00Z", subject="p:mauricio-pochettino",
                predicate="DEPARTURE")
        b = sig("How Pochettino's culture shock tactics will resurrect Man United",
                desc="Published: 02:00 EST, 18 November 2026 | Updated: 03:00 EST",
                at="2026-11-18T02:00:00Z", subject="p:mauricio-pochettino",
                predicate="DEPARTURE")
        ca = cg.signature(a["title"], a["desc"], subject_key="p:mauricio-pochettino")
        cb = cg.signature(b["title"], b["desc"], subject_key="p:mauricio-pochettino")
        shared = ca["core"] & cb["core"]
        self.assertFalse({"published", "updated", "est", "november"} & shared)


if __name__ == "__main__":
    unittest.main(verbosity=2)
