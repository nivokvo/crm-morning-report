import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import report

T = dt.date(2026, 12, 15)


def deal(**kw):
    d = {"ID": "1", "TITLE": "Сделка", "ASSIGNED_BY_ID": "1", "OPPORTUNITY": "100", "STAGE_ID": "NEW",
         "DATE_CREATE": "2026-12-01", "DATE_MODIFY": "2026-12-15", "CLOSEDATE": "2026-12-30", "CLOSED": "N"}
    d.update(kw)
    return d


class Build(unittest.TestCase):
    def per(self, *deals):
        return report.build({"deals": list(deals), "users": {"1": "Анна"}, "stages": {}}, T)["Анна"]

    def test_stuck_after_threshold(self):
        m = self.per(deal(DATE_MODIFY="2026-12-10"), deal(DATE_MODIFY="2026-12-11"))
        self.assertEqual(len(m["stuck"]), 1)  # 5 дней — зависла, 4 — нет

    def test_overdue_only_open(self):
        m = self.per(deal(CLOSEDATE="2026-12-14"), deal(CLOSED="Y", STAGE_SEMANTIC_ID="F", CLOSEDATE="2026-12-01"))
        self.assertEqual((m["open"], len(m["overdue"])), (1, 1))

    def test_won_yesterday_counts_sum(self):
        m = self.per(deal(CLOSED="Y", STAGE_SEMANTIC_ID="S", CLOSEDATE="2026-12-14", OPPORTUNITY="250"),
                     deal(CLOSED="Y", STAGE_SEMANTIC_ID="S", CLOSEDATE="2026-12-10", OPPORTUNITY="900"))
        self.assertEqual((m["won"], m["won_sum"]), (1, 250.0))

    def test_flat_params(self):
        self.assertEqual(report.flat({"filter": {"CLOSED": "N"}, "select": ["ID"]}),
                         {"filter[CLOSED]": "N", "select[0]": "ID"})


if __name__ == "__main__":
    unittest.main()
