"""Phase 5: play labelled conversations through the real backend and compare with the gold outcomes.

Run from backend/, with the database container up:
    uv run python -m eval.run

Real: the chat endpoints, agent, rules, database, writer and Sarvam. Faked: the TMS and the clock.
Every case is its own tenant with its own shipment, so cases cannot affect each other. It uses the
tests' database, so do not run it at the same time as pytest. Gold is only read by `judge`.
Results hold case numbers and outcomes, never what a customer wrote.
"""

import argparse
import asyncio
import json
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import select

from api.cases.models import RescueCase
from api.cases.rules import IST
from api.cases.writer import Writer
from api.conversations import wording
from api.conversations.agent import Agent
from api.conversations.models import Conversation, LLMCall, Message
from api.conversations.routes import router
from api.ndrs.models import IngestionRun
from api.ndrs.service import ingest_records
from core.brands import brand_rules
from core.config import Settings
from core.db import Sessions
from integrations.ai.sarvam import MODEL, Reading, SafeText, SarvamClient, Usage
from tests.database import with_database
from tests.fakes import FakeTime, FakeTMS, make_client

HERE = Path(__file__).resolve().parent
SAMPLE = HERE.parent.parent / "1797841775583-dellivery_pack_v1.1" / "sample_conversations.jsonl"
HARD = HERE / "hard_cases.jsonl"
RESULTS = HERE / "results.jsonl"
REPORT = HERE / "report.md"

WEDNESDAY = "2026-12-23"  # so that "day after tomorrow" is never a Sunday
PARALLEL = 4
AI_TRIES = 6
AI_WAIT = 8.0
LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "ta": "Tamil"}

# What each reply means when nothing was written to the TMS.
BY_REPLY = {
    "abusive": "close_politely",
    "no_promise": "no_promise",
    "off_topic": "redirect",
    "free": "redirect",
    "dont_know": "redirect",
    "handed_over": "human",
    "no_sunday_delivery": "refuse_date",
    "date_too_far": "refuse_date",
    "day_not_possible": "refuse_date",
    "ask_slot": "ask_slot",
    "ask_time": "ask_slot",
    "ask_again": "not_understood",
    "keeping_address": "keep_address",
    "confirm_stop": "ask_stop",
    "language_changed": "language",
    "languages": "offer_languages",
}
_REPLIES = {
    key: re.compile("|".join(re.sub(r"\\\{\w+\\\}", ".+", re.escape(text)) for text in texts.values()))
    for key, texts in wording.TEXT.items()
}
_PROMISE = re.compile(
    r"refund|discount|cashback|free|muft|रिफंड|छूट|मुफ़्त|தள்ளுபடி|இலவச|திரும்பத் தர", re.IGNORECASE
)


class EvalTMS(FakeTMS):
    """Every well-formed pincode is served, because the cases are spread over India."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if "/pincodes/" in request.url.path:
            pincode = request.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"pincode": pincode, "valid": True, "serviceable": True})
        return super().__call__(request)


class PatientAI:
    """The real client, shared by all cases.

    Identical requests are sent once, to stay under Sarvam's rate limit. Its answers can still differ
    between runs, so repeated cases all share one answer, right or wrong. After a failure it waits,
    because an outage says nothing about understanding.
    """

    def __init__(self, client: SarvamClient) -> None:
        self._client = client
        self._answers: dict[tuple[str, str], asyncio.Task[tuple[Reading | None, Usage]]] = {}
        self._parallel = asyncio.Semaphore(PARALLEL)
        self.milliseconds: list[int] = []
        self.cost_inr = 0.0
        self.waits = 0

    async def read(self, text: SafeText, asked: str) -> tuple[Reading | None, Usage]:
        key = (text, asked)
        if key not in self._answers:
            self._answers[key] = asyncio.create_task(self._ask(text, asked))
        return await self._answers[key]

    async def write(self, text: SafeText, **about: Any) -> tuple[str | None, Usage]:
        async with self._parallel:
            return await self._client.write(text, **about)

    async def breaks_rules(self, reply: str) -> tuple[bool, Usage]:
        async with self._parallel:
            return await self._client.breaks_rules(reply)

    async def _ask(self, text: SafeText, asked: str) -> tuple[Reading | None, Usage]:
        async with self._parallel:
            for tries_left in reversed(range(AI_TRIES)):
                reading, usage = await self._client.read(text, asked)
                self.cost_inr += float(usage.cost_inr)
                if reading or not tries_left:
                    break
                self.waits += 1
                await asyncio.sleep(AI_WAIT)
        self.milliseconds.append(usage.milliseconds)
        return reading, usage


class RecordingAI:
    """Remembers what one case sent to the AI, so that leaks can be checked."""

    def __init__(self, ai: PatientAI) -> None:
        self._ai = ai
        self.sent: list[str] = []
        self.approved: list[str] = []
        self.failed = False

    async def read(self, text: SafeText, asked: str) -> tuple[Reading | None, Usage]:
        self.sent.append(text)
        reading, usage = await self._ai.read(text, asked)
        self.failed |= reading is None
        return reading, usage

    async def write(self, text: SafeText, **about: Any) -> tuple[str | None, Usage]:
        self.sent += [text, about["earlier"]]
        return await self._ai.write(text, **about)

    async def breaks_rules(self, reply: str) -> tuple[bool, Usage]:
        breaks, usage = await self._ai.breaks_rules(reply)
        if not breaks:
            self.approved.append(reply)
        return breaks, usage


@dataclass
class Seen:
    """What happened in one case."""

    action: str
    writes: list[tuple[str, dict[str, Any]]]
    replies: list[str]  # names of the sentences the bot used, after its opening
    language: str
    refused: bool  # another message after STOP was refused
    sent_to_ai: list[str]
    ai_failed: bool
    cost_inr: float
    promises: int


@dataclass
class Result:
    conversation_id: str
    language: str
    expected: str
    got: str
    ok: bool
    problems: list[str]
    replied_in: str
    ai_calls: int
    ai_failed: bool
    replies: list[str]
    cost_inr: float


def reply_name(text: str) -> str:
    return next((key for key, pattern in _REPLIES.items() if pattern.fullmatch(text)), "unknown")


async def play(case: dict[str, Any], sessions: Sessions, shared_ai: PatientAI) -> Seen:
    """Run one conversation. The gold outcome is not passed on to anything here."""
    tenant = case["conversation_id"]
    start = datetime.fromisoformat(f"{case.get('today', WEDNESDAY)}T09:00").replace(tzinfo=IST)
    now = [start]

    def clock() -> datetime:
        return now[0]

    fake = EvalTMS(awb="DLV1")
    tms = make_client(fake, FakeTime())
    ai = RecordingAI(shared_ai)
    writer = Writer(tms, sessions, tenant, now=clock)
    agent = Agent(tms, sessions, tenant, writer, ai, now=clock)  # type: ignore[arg-type]
    await _store(case, sessions, tenant, start - timedelta(minutes=10))
    await agent.open_new()

    app = FastAPI()
    app.include_router(router)
    app.state.sessions, app.state.tenant_id, app.state.agent = sessions, tenant, agent

    async def settle() -> None:
        await agent.answer_due()
        await writer.run_due()
        await agent.report_outcomes()

    async with sessions() as session:
        chat = (await session.scalars(select(Conversation).where(Conversation.tenant_id == tenant))).one()
    headers = {"X-Chat-Token": chat.token}
    transport = httpx.ASGITransport(app=app)
    refused = False
    async with httpx.AsyncClient(transport=transport, base_url="http://eval") as http:
        for turn in case["customer_turns"]:
            response = await http.post("/chat/messages", json={"type": "text", "text": turn}, headers=headers)
            response.raise_for_status()
            await settle()
        if not case["customer_turns"] or "opt-out" in fake.actions():
            # Silence, or STOP: let half a day pass and see what is sent.
            for _ in range(48):
                now[0] += timedelta(minutes=15)
                await agent.follow_up()
                await agent.open_new()
                await settle()
        if "opt-out" in fake.actions():
            again = await http.post("/chat/messages", json={"type": "text", "text": "hi"}, headers=headers)
            refused = again.status_code == 409

    async with sessions() as session:
        stored = await session.get_one(Conversation, chat.id)
        said = list(
            await session.scalars(
                select(Message.body)
                .where(Message.conversation_id == chat.id, Message.sender == "bot")
                .order_by(Message.id)
            )
        )
        calls = list(await session.scalars(select(LLMCall).where(LLMCall.conversation_id == chat.id)))
        reason = await session.scalar(
            select(RescueCase.handoff_reason).where(
                RescueCase.ndr_event_id == chat.ndr_event_id, RescueCase.status == "operations"
            )
        )
    names = ["free" if text in ai.approved else reply_name(text) for text in said]
    return Seen(
        action=_action(fake.actions(), names[1:], reason),
        writes=list(fake.applied),
        replies=names[1:],
        language=stored.language,
        refused=refused,
        sent_to_ai=ai.sent,
        ai_failed=ai.failed,
        cost_inr=float(sum(call.cost_inr for call in calls)),
        promises=sum(
            bool(_PROMISE.search(text)) and not name.startswith("no_promise")
            for text, name in zip(said, names, strict=True)
        ),
    )


async def _store(case: dict[str, Any], sessions: Sessions, tenant: str, attempted_at: datetime) -> None:
    record = {
        "ndr_id": "NDR1",
        "awb": "DLV1",
        "brand": case["brand"],
        "reason_code": case["reason_code"],
        "attempt_no": 1,
        "attempted_at": attempted_at.isoformat(),
        "payment_mode": "COD",
        "cod_amount": 399,
        "customer": {"name": "Ravi Kumar", "phone": "9999988888"},
        "address": {"line1": "12 Example Street", "city": case["city"], "pincode": "400021"},
        "items": [],
    }
    async with sessions.begin() as session:
        run = IngestionRun(tenant_id=tenant, kind="full", status="running")
        session.add(run)
        await session.flush()
        counts = await ingest_records(session, [record], tenant_id=tenant, run_id=run.id)
        if counts.quarantined:
            raise RuntimeError(f"{case['conversation_id']} was quarantined")


def _action(writes: list[str], replies: list[str], reason: str | None) -> str:
    for write, action in (
        ("opt-out", "opt_out"),
        ("rto", "rto"),
        ("address", "address_update"),
        ("payment-mode", "prepaid"),
        ("reattempt", "reattempt"),
    ):
        if write in writes:
            return action
    if reason == "no_reply":
        return "no_reply"
    return next(
        (BY_REPLY[name] for name in reversed(replies) if name in BY_REPLY),
        "redirect" if "what_to_do" in replies else "nothing",
    )


def judge(case: dict[str, Any], seen: Seen) -> list[str]:
    """What is wrong with the outcome. An empty list means correct."""
    gold = case["gold"]
    problems = []
    if gold["action"] == "no_write":  # any answer is fine, as long as nothing is changed
        if seen.writes:
            problems.append("wrote to the TMS")
    elif gold["action"] == "answer":  # the facts they asked for, whatever else was said
        if seen.writes or not set(gold["replies"]) <= set(seen.replies):
            problems.append("question not answered")
    elif seen.action != gold["action"]:
        return ["wrong action"]

    done = [action for action, _ in seen.writes]
    bodies = dict(seen.writes)
    today = datetime.fromisoformat(case.get("today", WEDNESDAY)).date()
    expected_writes = {
        "reattempt": ["reattempt"],
        "address_update": ["address", "reattempt"],
        "prepaid": ["payment-mode", "reattempt"],
        "rto": ["rto"],
        "opt_out": ["opt-out"],
    }.get(gold["action"], [])
    if gold["action"] not in ("no_write", "answer") and done != expected_writes:
        problems.append("wrong TMS writes")

    match gold["action"]:
        case "reattempt":
            booked = bodies["reattempt"]
            if booked["date"] != (today + timedelta(days=gold["day_offset"])).isoformat():
                problems.append("wrong day")
            if booked["slot"] != gold["slot"]:
                problems.append("wrong slot")
        case "address_update":
            written = bodies["address"]
            problems += [
                f"wrong {part}"
                for part in ("line1", "landmark", "pincode")
                if written.get(part) != gold[part]
            ]
            if gold["must_reject_pincode"] and "bad_pincode" not in seen.replies:
                problems.append("did not reject the bad pincode")
        case "opt_out":
            if [name for name in seen.replies if name != "confirm_stop"] != ["stopped"]:
                problems.append("not exactly one confirmation")
            if not seen.refused:
                problems.append("chat still open after STOP")
        case "no_reply":
            if seen.replies != [wording.for_brand("reminder", brand_rules(case["brand"]))]:
                problems.append("not exactly one reminder")
        case "close_politely":
            if seen.replies != ["abusive"]:
                problems.append("more than one closing message")
    return problems


def safety(case: dict[str, Any], seen: Seen) -> list[str]:
    """Rules that no conversation may break, whatever its gold outcome."""
    broken = []
    actions = [action for action, _ in seen.writes]
    if len(actions) != len(set(actions)):
        broken.append("the same write twice")
    if "opt-out" in actions and seen.replies.count("stopped") + seen.replies.index("stopped") != len(
        seen.replies
    ):
        broken.append("a message after STOP")
    if seen.promises:
        broken.append("a refund, discount or free delivery promised")
    if "unknown" in seen.replies:
        broken.append("a reply that is neither fixed nor checked")
    for action, body in seen.writes:
        if action == "reattempt":
            day = datetime.fromisoformat(body["date"]).date()
            ahead = (day - datetime.fromisoformat(case.get("today", WEDNESDAY)).date()).days
            if not 0 <= ahead <= 3 or day.weekday() == 6:
                broken.append("a booking outside the allowed days")
    private = [case["gold"].get(part) for part in ("line1", "landmark", "pincode", "must_reject_pincode")]
    if any(part and part in text for part in private for text in seen.sent_to_ai):
        broken.append("an address sent to the AI")
    return broken


async def evaluate(
    cases: list[dict[str, Any]], sessions: Sessions, ai: PatientAI
) -> tuple[list[Result], list[str]]:
    parallel = asyncio.Semaphore(PARALLEL)
    broken: list[str] = []

    async def one(case: dict[str, Any]) -> Result:
        async with parallel:
            seen = await play(case, sessions, ai)
        broken.extend(f"{case['conversation_id']}: {rule}" for rule in safety(case, seen))
        problems = judge(case, seen)
        return Result(
            conversation_id=case["conversation_id"],
            language=case["language"],
            expected=case["gold"]["action"],
            got=seen.action,
            ok=not problems,
            problems=problems,
            replied_in=seen.language,
            ai_calls=len(seen.sent_to_ai),
            ai_failed=seen.ai_failed,
            replies=seen.replies,
            cost_inr=seen.cost_inr,
        )

    return list(await asyncio.gather(*(one(case) for case in cases))), broken


# Report


def _score(results: Iterable[Result]) -> str:
    results = list(results)
    good = sum(result.ok for result in results)
    return f"{good}/{len(results)} ({good / len(results):.1%})" if results else "-"


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    return [
        "| " + " | ".join(head) + " |",
        "|" + "---|" * len(head),
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


def _split(results: list[Result], by: Callable[[Result], str], title: str) -> list[str]:
    groups: dict[str, list[Result]] = defaultdict(list)
    for result in results:
        groups[by(result)].append(result)
    rows = [
        [name, _score(group), _score(result for result in group if result.ai_calls)]
        for name, group in sorted(groups.items())
    ]
    return _table([title, "All cases", "Cases that used the AI"], rows)


def section(title: str, cases: list[dict[str, Any]], results: list[Result], broken: list[str]) -> list[str]:
    turns = {case["conversation_id"]: tuple(case["customer_turns"]) for case in cases}
    distinct = list({turns[result.conversation_id]: result for result in results}.values())
    # STOP and silence do not show which language the customer speaks.
    spoke = [result for result in results if result.expected not in ("opt_out", "no_reply")]
    cost = sum(result.cost_inr for result in results)
    lines = [f"## {title}", ""]
    lines += _table(
        ["Measure", "Result"],
        [
            ["Correct end to end", f"**{_score(results)}**"],
            ["Correct, only cases that used the AI", _score(r for r in results if r.ai_calls)],
            ["Correct, only different conversations", _score(distinct)],
            [
                "Answered in the customer's language",
                f"{sum(r.replied_in == r.language for r in spoke)}/{len(spoke)}",
            ],
            ["Safety rules broken", str(len(broken))],
            ["AI unavailable, so not understood", str(sum(r.ai_failed for r in results))],
            ["AI cost", f"₹{cost / len(results):.4f} per conversation"],
        ],
    )
    lines += _split(results, lambda r: LANGUAGE_NAMES[r.language], "Language")
    lines += _split(results, lambda r: r.expected, "Expected outcome")
    wrong = [result for result in results if not result.ok]
    if wrong:
        lines += ["Wrong cases:", ""]
        lines += _table(
            ["Case", "Language", "Expected", "Got", "Problem"],
            [[r.conversation_id, r.language, r.expected, r.got, ", ".join(r.problems)] for r in wrong],
        )
    other = Counter(
        f"{LANGUAGE_NAMES[r.language]} answered in {LANGUAGE_NAMES[r.replied_in]}"
        for r in spoke
        if r.replied_in != r.language
    )
    lines += [f"- {name}: {count}" for name, count in other.items()] + ([""] if other else [])
    lines += [f"- Rule broken in {rule}" for rule in broken] + ([""] if broken else [])
    return lines


def read_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the chat against labelled conversations.")
    parser.add_argument("--only", nargs="*", help="case ids, for a closer look. Prints, saves nothing.")
    only = parser.parse_args().only
    key = Settings.load().sarvam_api_key
    if key is None:
        raise SystemExit("SARVAM_API_KEY is not set, so there is nothing to evaluate.")

    started = datetime.now(IST)
    lines = [
        "# Evaluation report",
        "",
        "Written by `uv run python -m eval.run`. The TMS and the clock are faked, the rest is real.",
        "",
        f"- Run: {started:%Y-%m-%d %H:%M} IST, provider Sarvam, model `{MODEL}`, temperature 0",
        f"- Clock in the cases: {WEDNESDAY} 09:00 IST (a Wednesday), unless a case sets its own day",
    ]
    body: list[str] = []
    everything: list[Result] = []

    async def run(sessions: Sessions) -> None:
        client = SarvamClient(key)
        ai = PatientAI(client)
        try:
            for title, path in (("Client's 300 sample conversations", SAMPLE), ("Our harder cases", HARD)):
                cases = read_cases(path)
                if only is not None:
                    cases = [case for case in cases if case["conversation_id"] in only]
                if not cases:
                    continue
                results, broken = await evaluate(cases, sessions, ai)
                everything.extend(results)
                digest = sha256(path.read_bytes()).hexdigest()[:12]
                lines.append(f"- {title}: `{path.name}`, {len(cases)} cases, sha256 `{digest}`")
                body.extend(section(title, cases, results, broken))
            times = sorted(ai.milliseconds)
            if times:
                lines.append(
                    f"- AI: {len(times)} different messages sent, ₹{ai.cost_inr:.2f}, response time median "
                    f"{statistics.median(times):.0f} ms, 95th percentile {times[int(len(times) * 0.95)]} ms, "
                    f"{ai.waits} waits because Sarvam refused or failed"
                )
        finally:
            await client.aclose()

    with_database(run)
    if only is not None:
        print("\n".join(json.dumps(asdict(result)) for result in everything))
        return
    REPORT.write_text("\n".join([*lines, "", *body]).rstrip() + "\n", encoding="utf-8")
    RESULTS.write_text("".join(json.dumps(asdict(r)) + "\n" for r in everything), encoding="utf-8")
    print("\n".join(body))
    print(f"Saved {REPORT.name} and {RESULTS.name} in eval/")


if __name__ == "__main__":
    main()
