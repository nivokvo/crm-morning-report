"""Утренний отчёт по сделкам Битрикс24 в Telegram.

Берёт сделки через входящий вебхук Битрикс24 (REST: crm.deal.list, crm.status.list,
user.get), считает по каждому менеджеру: открытые сделки, зависшие без движения,
просроченные по дате закрытия, выигранные вчера. Шлёт сводку в Telegram.

Запуск:
  python3 report.py --demo                 # на тестовых данных, печать в консоль
  B24_WEBHOOK=https://x.bitrix24.by/rest/1/abc/ TG_TOKEN=... TG_CHAT=... python3 report.py
"""
import argparse, datetime as dt, json, os, sys, urllib.parse, urllib.request
from collections import defaultdict

STUCK_DAYS = int(os.environ.get("STUCK_DAYS", "5"))
HERE = os.path.dirname(os.path.abspath(__file__))


def b24(webhook, method, params=None):
    """Вызов REST Битрикс24 с постраничной выборкой (по 50 записей)."""
    out, start = [], 0
    while True:
        q = dict(params or {}, start=start)
        url = webhook.rstrip("/") + "/" + method + ".json"
        req = urllib.request.Request(url, data=urllib.parse.urlencode(flat(q)).encode())
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        res = data.get("result", [])
        if isinstance(res, dict):
            return res
        out += res
        if "next" not in data:
            return out
        start = data["next"]


def flat(d, prefix=""):
    """{'filter': {'CLOSED': 'N'}} -> {'filter[CLOSED]': 'N'} для form-encoded запроса."""
    items = {}
    for k, v in d.items():
        key = f"{prefix}[{k}]" if prefix else str(k)
        if isinstance(v, dict):
            items.update(flat(v, key))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                items[f"{key}[{i}]"] = x
        else:
            items[key] = v
    return items


def load(webhook):
    if webhook is None:
        return json.load(open(os.path.join(HERE, "fixtures", "demo.json"), encoding="utf-8"))
    select = ["ID", "TITLE", "STAGE_ID", "OPPORTUNITY", "CURRENCY_ID", "ASSIGNED_BY_ID",
              "DATE_CREATE", "DATE_MODIFY", "CLOSEDATE", "CLOSED", "STAGE_SEMANTIC_ID"]
    since = (dt.date.today() - dt.timedelta(days=2)).isoformat()
    deals = b24(webhook, "crm.deal.list", {"select": select, "filter": {"CLOSED": "N"}})
    deals += b24(webhook, "crm.deal.list", {"select": select,
                 "filter": {"CLOSED": "Y", ">=CLOSEDATE": since}})
    stages = b24(webhook, "crm.status.list", {"filter": {"ENTITY_ID": "DEAL_STAGE"}})
    users = b24(webhook, "user.get", {})
    return {"deals": deals,
            "stages": {s["STATUS_ID"]: s["NAME"] for s in stages},
            "users": {u["ID"]: (u.get("NAME", "") + " " + u.get("LAST_NAME", "")).strip() for u in users}}


def day(s):
    return dt.date.fromisoformat(s[:10]) if s else None


def build(data, today):
    """Считает сводку. Возвращает словарь менеджер -> показатели и итог."""
    yday = today - dt.timedelta(days=1)
    per = defaultdict(lambda: {"open": 0, "sum": 0.0, "stuck": [], "overdue": [], "won": 0, "won_sum": 0.0, "new": 0})
    for d in data["deals"]:
        who = data["users"].get(str(d["ASSIGNED_BY_ID"]), "id " + str(d["ASSIGNED_BY_ID"]))
        m, amount = per[who], float(d.get("OPPORTUNITY") or 0)
        if day(d.get("DATE_CREATE")) == yday:
            m["new"] += 1
        if d.get("CLOSED") == "Y":
            if d.get("STAGE_SEMANTIC_ID") == "S" and day(d.get("CLOSEDATE")) == yday:
                m["won"] += 1
                m["won_sum"] += amount
            continue
        m["open"] += 1
        m["sum"] += amount
        idle = (today - day(d["DATE_MODIFY"])).days
        if idle >= STUCK_DAYS:
            m["stuck"].append((idle, d))
        close = day(d.get("CLOSEDATE"))
        if close and close < today:
            m["overdue"].append(((today - close).days, d))
    return per


def money(x):
    return f"{x:,.0f}".replace(",", " ")


def render(data, per, today):
    lines = [f"Сделки на {today:%d.%m}"]
    total_stuck = sum(len(m["stuck"]) for m in per.values())
    total_won = sum(m["won_sum"] for m in per.values())
    lines.append(f"Открыто {sum(m['open'] for m in per.values())}, зависло {total_stuck}, "
                 f"вчера выиграно на {money(total_won)}")
    for who, m in sorted(per.items(), key=lambda kv: -len(kv[1]["stuck"]) - len(kv[1]["overdue"])):
        lines.append("")
        lines.append(f"{who}: в работе {m['open']} на {money(m['sum'])}, новых вчера {m['new']}, выиграно {m['won']}")
        for idle, d in sorted(m["stuck"], key=lambda x: -x[0])[:5]:
            stage = data["stages"].get(d["STAGE_ID"], d["STAGE_ID"])
            lines.append(f"  без движения {idle} дн: {d['TITLE']} ({stage}, {money(float(d.get('OPPORTUNITY') or 0))})")
        for late, d in sorted(m["overdue"], key=lambda x: -x[0])[:5]:
            lines.append(f"  срок закрытия прошёл {late} дн назад: {d['TITLE']}")
    return "\n".join(lines)


def send(token, chat, text):
    for i in range(0, len(text), 4000):
        body = urllib.parse.urlencode({"chat_id": chat, "text": text[i:i + 4000]}).encode()
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", body, timeout=30).read()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--demo", action="store_true", help="тестовые данные вместо Битрикс24")
    a = ap.parse_args()
    webhook = None if a.demo else os.environ.get("B24_WEBHOOK")
    if not a.demo and not webhook:
        sys.exit("нужен B24_WEBHOOK или --demo")
    today = dt.date(2026, 12, 15) if a.demo else dt.date.today()
    data = load(webhook)
    text = render(data, build(data, today), today)
    token, chat = os.environ.get("TG_TOKEN"), os.environ.get("TG_CHAT")
    if token and chat:
        send(token, chat, text)
    print(text)


if __name__ == "__main__":
    main()
