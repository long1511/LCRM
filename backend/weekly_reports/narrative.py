"""The written part of a weekly report.

A language model gets the metrics with member names swapped for M1, M2, ... and
nothing else: no lead, contact or message content. Its answer must be JSON in
a fixed shape, and any sentence quoting a number that is not in the metrics is
dropped and reported in `warnings`, because an invented figure in a manager's
report is worse than a missing sentence. With no model configured, or when the
answer fails twice, fixed rules write the summary instead.
"""

import copy
import json
import logging
import re
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)

PROMPT_VERSION = "weekly-v1"
SECTIONS = ("highlights", "risks", "actions")
MAX_ITEMS = 4
MAX_CHARS = 300
LANGUAGES = {"en": "English", "vi": "Vietnamese"}
OPENAI_URL = "https://api.openai.com/v1/chat/completions"

SYSTEM_PROMPT = """You write the weekly sales summary for the managers of a small company.
Rules:
- Use only the numbers in the JSON you are given. Do not invent numbers, names or causes.
- Team members are called M1, M2, ... Keep those labels exactly.
- Each list holds at most 4 short sentences. Risks and actions must follow from the numbers.
- Write in {language}.
Reply with one JSON object and nothing else:
{{"headline": "...", "highlights": ["..."], "risks": ["..."], "actions": ["..."]}}"""

_LABEL = re.compile(r"\bM\d+\b")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")


class NarrativeError(ValueError):
    pass


def openai_client():
    """A callable (system, user) -> str, or None when no key is configured."""
    key = settings.WEEKLY_REPORT_OPENAI_API_KEY
    if not key:
        return None
    model = settings.WEEKLY_REPORT_MODEL

    def complete(system, user):
        body = json.dumps(
            {
                "model": model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            }
        ).encode()
        request = urllib.request.Request(
            OPENAI_URL,
            data=body,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 (fixed https URL)
            return json.load(response)["choices"][0]["message"]["content"] or ""

    complete.model_name = model
    return complete


def pseudonymize(metrics):
    """A copy of `metrics` safe to send out, and the label -> name map to undo it."""
    payload = copy.deepcopy(metrics)
    labels = {}
    for i, member in enumerate(payload.get("members", []), 1):
        labels[f"M{i}"] = member["name"]
        member["name"] = f"M{i}"
    return payload, labels


def parse(raw):
    try:
        data = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise NarrativeError("not valid JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("headline"), str):
        raise NarrativeError("missing headline")
    result = {"headline": data["headline"].strip()[:MAX_CHARS]}
    for section in SECTIONS:
        items = data.get(section, [])
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise NarrativeError(f"{section} must be a list of strings")
        result[section] = [i.strip()[:MAX_CHARS] for i in items if i.strip()][
            :MAX_ITEMS
        ]
    if not result["headline"]:
        raise NarrativeError("empty headline")
    return result


def _numbers_in(value, found):
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, int | float):
        found.update({float(value), float(abs(value))})
    elif isinstance(value, dict):
        for v in value.values():
            _numbers_in(v, found)
    elif isinstance(value, list):
        for v in value:
            _numbers_in(v, found)
    return found


def _to_float(token):
    # "1,200" is a thousands separator; "12.5" or "12,5" is a decimal.
    if re.fullmatch(r"\d{1,3}(,\d{3})+", token):
        return float(token.replace(",", ""))
    return float(token.replace(",", "."))


def check_numbers(narrative, payload):
    """Drop sentences that quote a number the metrics do not contain."""
    allowed = _numbers_in(payload, set())
    dropped = []

    def ok(text):
        numbers = [_to_float(n) for n in _NUMBER.findall(_LABEL.sub("", text))]
        return all(n in allowed for n in numbers)

    clean = {"headline": narrative["headline"]}
    if not ok(clean["headline"]):
        dropped.append(clean["headline"])
        clean["headline"] = ""
    for section in SECTIONS:
        clean[section] = []
        for sentence in narrative[section]:
            (clean[section] if ok(sentence) else dropped).append(sentence)
    return clean, dropped


def restore_names(narrative, labels):
    def swap(text):
        return _LABEL.sub(lambda m: labels.get(m.group(0), m.group(0)), text)

    return {
        "headline": swap(narrative["headline"]),
        **{s: [swap(t) for t in narrative[s]] for s in SECTIONS},
    }


def write(metrics, language="en", llm=None):
    """(narrative, source, model_name, warnings) for `metrics`."""
    llm = llm if llm is not None else openai_client()
    if llm is None:
        return rules_narrative(metrics, language), "rules", "", []

    payload, labels = pseudonymize(metrics)
    system = SYSTEM_PROMPT.format(language=LANGUAGES[language])
    user = json.dumps(payload, ensure_ascii=False)
    problem = ""
    for _attempt in range(2):
        try:
            narrative = parse(llm(system, user))
        except NarrativeError as exc:
            problem = str(exc)
            user = f"{user}\n\nYour last answer was rejected ({exc}). Reply with the JSON object only."
            continue
        except Exception as exc:
            # The class name only: HTTP errors can echo request headers.
            problem = f"model call failed ({type(exc).__name__})"
            logger.warning("Weekly report model call failed: %s", type(exc).__name__)
            break
        clean, dropped = check_numbers(narrative, payload)
        warnings = [
            f"Dropped a sentence with a number not in the metrics: {s}" for s in dropped
        ]
        if not clean["headline"]:
            clean["headline"] = rules_narrative(metrics, language)["headline"]
        model_name = getattr(llm, "model_name", "custom")
        return restore_names(clean, labels), "ai", model_name, warnings

    fallback = rules_narrative(metrics, language)
    return fallback, "rules", "", [f"AI summary unavailable, used the rules: {problem}"]


_TEXT = {
    "en": {
        "headline": "New leads: {leads}. Logged interactions: {touches}. Deals won: {won}.",
        "up": "{what} rose from {before} to {now}.",
        "down": "{what} fell from {before} to {now}.",
        "new_leads": "New leads",
        "touches": "Logged interactions",
        "won": "Deals won",
        "top_source": "Most new leads came from {source} ({count}).",
        "stale": "Open leads with no contact for 7 days: {n}.",
        "overdue": "Open tasks past their due date: {n}.",
        "silent": "Members with no logged interactions ({n}): {names}.",
        "low_connect": "Only {pct}% of {calls} calls connected.",
        "do_stale": "Assign follow-ups for the leads with no contact in 7 days.",
        "do_overdue": "Review the overdue tasks in the next team meeting.",
        "do_connect": "Try calling at different hours to reach more people.",
        "do_keep": "Keep the current pace and review again next week.",
    },
    "vi": {
        "headline": "Lead mới: {leads}. Tương tác được ghi lại: {touches}. Deal chốt được: {won}.",
        "up": "{what} tăng từ {before} lên {now}.",
        "down": "{what} giảm từ {before} xuống {now}.",
        "new_leads": "Lead mới",
        "touches": "Tương tác được ghi lại",
        "won": "Deal chốt được",
        "top_source": "Nhiều lead mới nhất đến từ {source} ({count}).",
        "stale": "Lead đang mở chưa được liên hệ trong 7 ngày: {n}.",
        "overdue": "Việc đang mở đã quá hạn: {n}.",
        "silent": "Thành viên chưa ghi lại tương tác nào ({n}): {names}.",
        "low_connect": "Chỉ {pct}% trong {calls} cuộc gọi kết nối được.",
        "do_stale": "Giao việc gọi lại cho các lead chưa liên hệ 7 ngày.",
        "do_overdue": "Rà lại các việc quá hạn trong buổi họp nhóm tới.",
        "do_connect": "Thử gọi vào khung giờ khác để gặp được nhiều khách hơn.",
        "do_keep": "Giữ nhịp hiện tại và xem lại vào tuần sau.",
    },
}


def rules_narrative(metrics, language="en"):
    t = _TEXT[language]
    touches = metrics["interactions"]["total"]
    leads = metrics.get("leads", {}).get("new")
    won = metrics.get("deals", {}).get("won")
    highlights, risks, actions = [], [], []

    for key, change in (("new_leads", leads), ("touches", touches), ("won", won)):
        if change and change["change"]:
            word = "up" if change["change"] > 0 else "down"
            highlights.append(
                t[word].format(
                    what=t[key], before=change["last_week"], now=change["this_week"]
                )
            )
    sources = metrics.get("leads", {}).get("top_sources")
    if sources:
        highlights.append(t["top_source"].format(**sources[0]))

    stale = metrics.get("leads", {}).get("open_not_contacted_7d", 0)
    if stale:
        risks.append(t["stale"].format(n=stale))
        actions.append(t["do_stale"])
    overdue = metrics.get("tasks", {}).get("open_overdue", 0)
    if overdue:
        risks.append(t["overdue"].format(n=overdue))
        actions.append(t["do_overdue"])
    silent = [m["name"] for m in metrics.get("members", []) if not m["interactions"]]
    if silent:
        risks.append(t["silent"].format(n=len(silent), names=", ".join(silent[:3])))
    rate, calls = (
        metrics["interactions"]["connect_rate_pct"],
        metrics["interactions"]["calls"],
    )
    if calls >= 10 and rate is not None and rate < 30:
        risks.append(t["low_connect"].format(pct=rate, calls=calls))
        actions.append(t["do_connect"])
    if not actions:
        actions.append(t["do_keep"])

    headline = t["headline"].format(
        leads=leads["this_week"] if leads else 0,
        touches=touches["this_week"],
        won=won["this_week"] if won else 0,
    )
    return {
        "headline": headline,
        "highlights": highlights[:MAX_ITEMS],
        "risks": risks[:MAX_ITEMS],
        "actions": actions[:MAX_ITEMS],
    }
