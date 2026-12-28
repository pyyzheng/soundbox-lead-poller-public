"""按天最少优先 + 公区区轮：单元测试。"""

from __future__ import annotations

import os
import sys
import unittest

os.environ.setdefault("FEISHU_APP_TOKEN", "test_app_token")
os.environ.setdefault("FEISHU_TABLE_ID", "test_table_id")
os.environ.setdefault("FEISHU_APP_ID", "test_app_id")
os.environ.setdefault("FEISHU_APP_SECRET", "test_app_secret")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))

from daily_least_assign import (  # noqa: E402
    ASIA_ROSTER,
    ME_ROSTER,
    POOL_ASIA,
    POOL_ME,
    POOL_PUBLIC,
    PUBLIC_REGION_ASIA,
    PUBLIC_REGION_ME,
    align_newcomer_to_max,
    bump_count,
    counts_should_include,
    eligible_for_daily_least,
    is_daily_least_queue,
    next_public_region,
    pick_daily_least_assignee,
    pick_least_assignee,
    resolve_daily_least_pool,
)
from assignment_fields import (  # noqa: E402
    FIELD_AGENT_COUNTRY,
    FIELD_AGENT_PRODUCT,
    FIELD_ASSIGN_METHOD,
    FIELD_ASSIGN_SOURCE,
    FIELD_DUP_READY,
    FIELD_QUEUE_ASSIGNEE,
    FIELD_QUEUE_KEY,
    FIELD_ROTATION,
    FIELD_SUBOFFICE,
    FIELD_SYSTEM,
    WRITE_ASSIGN_AUTO,
)


def _fields(**kwargs):
    base = {
        FIELD_ASSIGN_METHOD: WRITE_ASSIGN_AUTO,
        FIELD_DUP_READY: "是",
        FIELD_ASSIGN_SOURCE: "无重复",
        FIELD_SUBOFFICE: "否",
        FIELD_QUEUE_ASSIGNEE: "",
        FIELD_QUEUE_KEY: "谷歌|中东区队列",
        FIELD_SYSTEM: "未命中规则",
        FIELD_AGENT_COUNTRY: "否",
        FIELD_AGENT_PRODUCT: "",
        FIELD_ROTATION: "是",
    }
    base.update(kwargs)
    return base


class DailyLeastPoolTests(unittest.TestCase):
    def test_resolve_pools(self):
        self.assertEqual(resolve_daily_least_pool("谷歌|中东区队列"), POOL_ME)
        self.assertEqual(resolve_daily_least_pool("Facebook|亚洲区队列"), POOL_ASIA)
        self.assertEqual(resolve_daily_least_pool("谷歌|南美非洲公区队列"), POOL_PUBLIC)
        self.assertIsNone(resolve_daily_least_pool("谷歌|欧洲公区队列"))
        self.assertTrue(is_daily_least_queue("阿里国际站|中东区队列"))
        self.assertFalse(is_daily_least_queue("谷歌|欧洲公区队列"))

    def test_pick_least_tie_break_roster_order(self):
        counts = {"Gigi": 3, "Cathy": 3, "Jannice": 3}
        self.assertEqual(pick_least_assignee(ME_ROSTER, counts), "Gigi")
        counts = {"Tiya": 5, "Kevin": 5, "Rita": 4, "Zoe": 5}
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, counts), "Rita")
        self.assertEqual(
            pick_least_assignee(ASIA_ROSTER, {"Tiya": 2, "Kevin": 2, "Rita": 2, "Zoe": 2}),
            "Tiya",
        )

    def test_me_picks_lower_count(self):
        counts = {"Gigi": 0, "Jannice": 10, "Cathy": 7, "Kevin": 0, "Rita": 0, "Zoe": 0}
        pick = pick_daily_least_assignee("谷歌|中东区队列", counts, PUBLIC_REGION_ME)
        self.assertIsNotNone(pick)
        assert pick is not None
        self.assertEqual(pick.assignee, "Cathy")
        self.assertFalse(pick.advance_public_region)

    def test_public_alternates_region(self):
        counts = {"Gigi": 0, "Jannice": 1, "Cathy": 2, "Tiya": 9, "Kevin": 1, "Rita": 3, "Zoe": 0}
        pick1 = pick_daily_least_assignee("谷歌|南美非洲公区队列", counts, PUBLIC_REGION_ME)
        assert pick1 is not None
        self.assertEqual(pick1.assignee, "Jannice")
        self.assertTrue(pick1.advance_public_region)
        self.assertEqual(pick1.next_public_region, PUBLIC_REGION_ASIA)

        bump_count(counts, pick1.assignee)
        pick2 = pick_daily_least_assignee(
            "谷歌|南美非洲公区队列", counts, pick1.next_public_region or PUBLIC_REGION_ASIA
        )
        assert pick2 is not None
        self.assertEqual(pick2.assignee, "Kevin")
        self.assertEqual(pick2.next_public_region, PUBLIC_REGION_ME)

    def test_asia_skips_zoe_even_with_lowest_count(self):
        counts = {"Tiya": 2, "Kevin": 1, "Rita": 3, "Zoe": 0}
        pick = pick_daily_least_assignee("谷歌|亚洲区队列", counts, PUBLIC_REGION_ME)
        assert pick is not None
        self.assertEqual(pick.assignee, "Kevin")

    def test_agency_gap_then_least_prefers_behind(self):
        """Cathy 因代理累计升高后，中东普通单应补给 Jannice。"""
        counts = {"Gigi": 0, "Jannice": 5, "Cathy": 5, "Kevin": 0, "Rita": 0, "Zoe": 0}
        bump_count(counts, "Cathy")  # 阿联酋代理
        bump_count(counts, "Cathy")
        pick = pick_daily_least_assignee("Facebook|中东区队列", counts, PUBLIC_REGION_ME)
        assert pick is not None
        self.assertEqual(pick.assignee, "Jannice")

    def test_counts_exclude_manual(self):
        self.assertTrue(counts_should_include(final_assignee="Cathy", manual_assignee=""))
        self.assertFalse(counts_should_include(final_assignee="Cathy", manual_assignee="Gigi"))
        self.assertTrue(counts_should_include(final_assignee="Jannice", manual_assignee=""))
        self.assertFalse(counts_should_include(final_assignee="Jannice", manual_assignee="Cathy"))
        self.assertFalse(counts_should_include(final_assignee="Snow", manual_assignee=""))

    def test_newcomer_align(self):
        counts = {"Gigi": 12, "Cathy": 8}
        align_newcomer_to_max(counts, "Cathy", ME_ROSTER)
        # Cathy already in roster — align sets her to max of roster
        self.assertEqual(counts["Cathy"], 12)

    def test_newcomer_start_line_join_day_matches_peer_stock(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, totals_from_split

        split = {
            "Gigi": {"yesterday": 1, "today": 1},
            "Cathy": {"yesterday": 1, "today": 0},
            "Tiya": {"yesterday": 5, "today": 0},
            "Kevin": {"yesterday": 3, "today": 2},
            "Rita": {"yesterday": 3, "today": 1},
            "Zoe": {"yesterday": 0, "today": 0},
        }
        raised = apply_newcomer_start_line(split, today=date(2026, 9, 15))
        self.assertEqual(raised, ["Zoe"])
        self.assertEqual(split["Zoe"]["yesterday"] + split["Zoe"]["today"], 5)
        self.assertEqual(split["Zoe"]["today"], 0)
        totals = totals_from_split(split)
        pick = pick_daily_least_assignee(
            "谷歌|亚洲区队列", totals, PUBLIC_REGION_ME, today=date(2026, 9, 15)
        )
        assert pick is not None
        self.assertEqual(pick.assignee, "Rita")

    def test_newcomer_start_line_next_day_pads_yesterday_only(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, bump_count, totals_from_split

        split = {
            "Gigi": {"yesterday": 1, "today": 1},
            "Cathy": {"yesterday": 1, "today": 0},
            "Tiya": {"yesterday": 2, "today": 1},
            "Kevin": {"yesterday": 2, "today": 0},
            "Rita": {"yesterday": 2, "today": 0},
            "Zoe": {"yesterday": 0, "today": 0},
        }
        apply_newcomer_start_line(split, today=date(2026, 9, 16))
        self.assertEqual(split["Zoe"], {"yesterday": 2, "today": 0})
        totals = totals_from_split(split)
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals), "Zoe")

        bump_count(totals, "Zoe")
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals), "Kevin")

        bump_count(totals, "Kevin")
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals), "Rita")

    def test_newcomer_start_line_does_not_follow_peer_today_after_join_day(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, bump_count, totals_from_split

        split = {
            "Gigi": {"yesterday": 1, "today": 0},
            "Cathy": {"yesterday": 1, "today": 0},
            "Tiya": {"yesterday": 2, "today": 1},
            "Kevin": {"yesterday": 2, "today": 1},
            "Rita": {"yesterday": 2, "today": 0},
            "Zoe": {"yesterday": 0, "today": 0},
        }
        apply_newcomer_start_line(split, today=date(2026, 9, 16))
        self.assertEqual(split["Zoe"]["yesterday"], 2)
        self.assertEqual(split["Zoe"]["today"], 0)
        totals = totals_from_split(split)
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals), "Zoe")
        bump_count(totals, "Zoe")
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals), "Rita")

    def test_newcomer_start_line_does_not_double_pad_after_real_leads(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, totals_from_split

        # 次日已实接到与昨日存量相同的单，不再把昨日再垫一层
        split = {
            "Gigi": {"yesterday": 1, "today": 0},
            "Cathy": {"yesterday": 1, "today": 0},
            "Tiya": {"yesterday": 2, "today": 0},
            "Kevin": {"yesterday": 2, "today": 0},
            "Rita": {"yesterday": 2, "today": 0},
            "Zoe": {"yesterday": 0, "today": 2},
        }
        raised = apply_newcomer_start_line(split, today=date(2026, 9, 16))
        self.assertEqual(raised, [])
        self.assertEqual(split["Zoe"], {"yesterday": 0, "today": 2})
        totals = totals_from_split(split)
        self.assertEqual(totals["Zoe"], 2)
        self.assertEqual(totals["Kevin"], 2)

    def test_newcomer_start_line_expires_after_two_days(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, totals_from_split

        split = {
            "Gigi": {"yesterday": 0, "today": 0},
            "Cathy": {"yesterday": 0, "today": 0},
            "Tiya": {"yesterday": 9, "today": 0},
            "Kevin": {"yesterday": 2, "today": 0},
            "Rita": {"yesterday": 2, "today": 0},
            "Zoe": {"yesterday": 0, "today": 0},
        }
        raised = apply_newcomer_start_line(split, today=date(2026, 9, 17))
        self.assertEqual(raised, [])
        self.assertEqual(split["Zoe"], {"yesterday": 0, "today": 0})
        self.assertEqual(pick_least_assignee(ASIA_ROSTER, totals_from_split(split)), "Zoe")

    def test_tiya_join_day_aligns_to_asia_peer_max(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, totals_from_split

        split = {
            "Gigi": {"yesterday": 1, "today": 0},
            "Cathy": {"yesterday": 1, "today": 0},
            "Tiya": {"yesterday": 0, "today": 0},
            "Zoe": {"yesterday": 2, "today": 1},
            "Kevin": {"yesterday": 3, "today": 1},
            "Rita": {"yesterday": 2, "today": 0},
        }
        raised = apply_newcomer_start_line(split, today=date(2026, 9, 29))
        self.assertEqual(raised, ["Tiya"])
        self.assertEqual(split["Tiya"]["yesterday"] + split["Tiya"]["today"], 4)
        self.assertEqual(split["Tiya"]["today"], 0)
        pick = pick_daily_least_assignee(
            "谷歌|亚洲区队列",
            totals_from_split(split),
            PUBLIC_REGION_ME,
            today=date(2026, 9, 29),
        )
        assert pick is not None
        self.assertEqual(pick.assignee, "Rita")

    def test_eligible_daily_least(self):
        self.assertTrue(eligible_for_daily_least(_fields()))
        self.assertFalse(
            eligible_for_daily_least(_fields(**{FIELD_QUEUE_KEY: "谷歌|欧洲公区队列"}))
        )
        self.assertFalse(
            eligible_for_daily_least(_fields(**{FIELD_QUEUE_ASSIGNEE: "Cathy"}))
        )

    def test_rita_trip_pause_skips_her_until_resume_day(self):
        from datetime import date

        from daily_least_assign import is_assignment_paused

        counts = {"Tiya": 5, "Kevin": 5, "Rita": 0, "Zoe": 0, "Gigi": 1, "Cathy": 1}
        self.assertTrue(is_assignment_paused("Rita", date(2026, 12, 9)))
        self.assertTrue(is_assignment_paused("Rita", date(2026, 12, 13)))
        self.assertFalse(is_assignment_paused("Rita", date(2026, 12, 14)))
        self.assertFalse(is_assignment_paused("Tiya", date(2026, 12, 10)))

        paused = pick_daily_least_assignee(
            "谷歌|亚洲区队列", counts, PUBLIC_REGION_ME, today=date(2026, 12, 10)
        )
        assert paused is not None
        self.assertEqual(paused.assignee, "Tiya")

        public = pick_daily_least_assignee(
            "谷歌|南美非洲公区队列", counts, PUBLIC_REGION_ASIA, today=date(2026, 12, 10)
        )
        assert public is not None
        self.assertEqual(public.assignee, "Tiya")

        resumed = pick_daily_least_assignee(
            "谷歌|亚洲区队列", counts, PUBLIC_REGION_ME, today=date(2026, 12, 14)
        )
        assert resumed is not None
        self.assertEqual(resumed.assignee, "Rita")

        from daily_least_assign import (
            assignment_pause_note,
            should_resume_agent_hold,
            should_resume_queue_hold,
        )

        note = assignment_pause_note("Rita")
        self.assertEqual(note, "出差暂停，2026-12-14自动恢复")
        self.assertFalse(
            should_resume_queue_hold("Rita", "停用", date(2026, 12, 14), date(2026, 12, 13))
        )
        self.assertTrue(
            should_resume_queue_hold("Rita", "停用", date(2026, 12, 14), date(2026, 12, 14))
        )
        self.assertFalse(
            should_resume_queue_hold("Rita", "停用", None, date(2026, 12, 14))
        )
        self.assertFalse(
            should_resume_agent_hold("Rita", "停用", note, date(2026, 12, 13))
        )
        self.assertTrue(
            should_resume_agent_hold("Rita", "停用", note, date(2026, 12, 14))
        )
        self.assertFalse(
            should_resume_agent_hold("Rita", "启用", note, date(2026, 12, 14))
        )

    def test_middle_east_pauses_gigi_and_includes_jannice(self):
        from datetime import date

        from daily_least_assign import apply_newcomer_start_line, totals_from_split

        today = date(2026, 12, 30)
        for queue in ("谷歌|中东区队列", "谷歌|中东/非洲区队列", "谷歌|南美非洲公区队列"):
            for counts, expected in (
                ({"Gigi": 0, "Cathy": 0, "Jannice": 0}, "Cathy"),
                ({"Gigi": 0, "Cathy": 1, "Jannice": 0}, "Jannice"),
                ({"Gigi": 0, "Cathy": 1, "Jannice": 2}, "Cathy"),
            ):
                pick = pick_daily_least_assignee(queue, counts, PUBLIC_REGION_ME, today=today)
                assert pick is not None
                self.assertEqual(pick.assignee, expected)

        split = {
            "Gigi": {"yesterday": 9, "today": 0},
            "Cathy": {"yesterday": 1, "today": 1},
            "Jannice": {"yesterday": 0, "today": 0},
        }
        raised = apply_newcomer_start_line(split, today=date(2026, 12, 28))
        self.assertEqual(raised, ["Jannice"])
        self.assertEqual(totals_from_split(split)["Jannice"], 2)

    def test_next_public_region(self):
        self.assertEqual(next_public_region(PUBLIC_REGION_ME), PUBLIC_REGION_ASIA)
        self.assertEqual(next_public_region(PUBLIC_REGION_ASIA), PUBLIC_REGION_ME)


if __name__ == "__main__":
    unittest.main()
