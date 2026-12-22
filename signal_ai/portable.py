"""JSON boundary used inside the isolated desktop/PWA worker.

Only the public response crosses into React. A private restoration record never leaves
the worker's IndexedDB path while playing. No user-provided code is evaluated.
"""

from __future__ import annotations

import json
import re
import secrets

from .engine import ROOT, Game
from .llm import ModelError, NeedAnswer, pack, unpack
from .replay import analyze, load_demo
from .sessions import Conflict, Json, Record, advance, advise, restore, snapshot, transcript


def _pack(record: Record) -> str:
    return json.dumps(
        [
            str(record.seed),
            record.policy,
            pack(record.actions),
        ],
        separators=(",", ":"),
    )


def study_data() -> Json:
    report = ROOT / "reports" / "llm/summary.json"
    values: Json = json.loads(report.read_text("utf-8"))
    return {k: v for k, v in values.items() if not k.startswith("reference_") and k != "paired"}


def dispatch(path: str, body: Json | None, saved: str | None, answer: Json | None = None) -> Json:
    if path == "example" and body is None:
        return {"data": load_demo()}
    if path == "study" and body is None:
        return {"data": study_data()}
    if path == "games" and body is not None:
        if set(body) != {"policy"} or body["policy"] not in ("planner", "rules", "manual"):
            raise ValueError("Недоступная стратегия")
        r = Record(secrets.token_hex(16), secrets.randbits(62), body["policy"])
        return {"data": snapshot(r, Game(r.seed), []), "save": _pack(r)}
    match = re.fullmatch(r"games/([a-f0-9]{32})(?:/(move|advice|analysis|export))?", path)
    if not match or not saved:
        return {"status": 404, "error": "Сохранение не найдено"}
    token, route = match.groups()
    seed, policy, actions = json.loads(saved)
    r = Record(token, int(seed), policy, unpack(actions))
    if route in ("move", "advice"):
        required = {"revision", "uid"} if route == "move" else {"revision"}
        if (
            not isinstance(body, dict)
            or set(body) != required
            or any(type(value) is not int for value in body.values())
        ):
            raise ValueError("Неверный формат хода")

        def inference(prompt: Json) -> Json:
            if answer is None:
                raise NeedAnswer(prompt)
            return answer

        if route == "advice":
            return {"data": advise(r, body["revision"], inference)}
        r, data = advance(r, body["revision"], body["uid"], inference)
        return {"data": data, "save": _pack(r)}
    if body is not None:
        raise ValueError("Неверный запрос")
    result = snapshot(r, *restore(r))
    if route == "analysis":
        result = analyze(transcript(result))
    if route == "export":
        result = transcript(result)
    return {"data": result}


def handle(path: str, payload: str, saved: str, reply: str = "") -> str:
    try:
        out = dispatch(
            path, json.loads(payload), saved or None, json.loads(reply) if reply else None
        )
    except NeedAnswer as request:
        # This intermediate message stays inside the Worker. Neither player has moved on disk.
        out = {"prompt": request.prompt}
    except ModelError as exc:
        out = {"status": 503, "error": str(exc)}
    except Conflict as exc:
        out = {"status": 409, "error": str(exc)}
    except (ValueError, TypeError, KeyError):
        out = {"status": 422, "error": "Некорректное сохранение или ход"}
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))
