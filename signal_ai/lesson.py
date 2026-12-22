"""Разбор хода 12 с новым запросом к локальной Qwen и двумя проверенными записями."""

from __future__ import annotations

import argparse
import json

from .engine import Game
from .llm import Json, ModelError, offer, resolve
from .local_qwen import local_qwen
from .portable import handle
from .replay import DEMO, analyze

# Только подписи для этого примера. Коды и буквы берутся из реальных данных.
NAMES = {14: "подсказать синий цвет", 12: "подсказать зелёный цвет", 4: "сбросить карту № 5"}


def before_turn(game: Json) -> Game:
    state = Game(int(game["seed"]))
    for event in game["events"][:11]:
        state.step(event["uid"])
    return state


def read_examples() -> tuple[Json, Json]:
    one = json.loads(DEMO.read_text(encoding="utf-8"))
    two = json.loads(DEMO.with_name("example.json").read_text(encoding="utf-8"))
    for data in (one, two):
        analyze(data, audit_policy=True)
    if (
        one["seed"] != two["seed"]
        or one["policy"] != two["policy"]
        or [a["uid"] for a in one["events"][:11]] != [b["uid"] for b in two["events"][:11]]
        or before_turn(one).view(1) != before_turn(two).view(1)
    ):
        raise ValueError("В журналах разные позиции")
    return one, two


def describe(game: Json, uid: int) -> str:
    # Работает отдельная копия позиции. Сохранения приложения не открываются.
    state = before_turn(game)
    before = state.view(1)
    state.step(uid)
    after = state.view(0)
    return (
        f"{NAMES[uid]}. Жетоны {before.clues} → {after.clues}, "
        f"колода {before.deck} → {after.deck}, счёт {state.score}."
    )


def check_error(game: Json, label: str) -> None:
    """Пропустим повреждённый ответ через ту же границу Python, что в приложении."""
    history = []
    for event in game["events"][:10]:
        if event["actor"] == 0:
            history.append([event["uid"], "human", None])
        else:
            history.append([event["uid"], event["reason"], event["confidence"], event["llm"]])
    saved = json.dumps([game["seed"], game["policy"], history])
    move = json.dumps({"uid": game["events"][10]["uid"], "revision": 10})
    broken = label + " вариант"
    path = "games/" + "a" * 32
    rejected = json.loads(handle(path + "/move", move, saved, json.dumps({"text": broken})))
    if rejected.get("status") != 503 or "save" in rejected or "data" in rejected:
        raise RuntimeError("Проверка ошибочного ответа не сработала")
    print(f"Строка «{broken}» отклонена. Ошибка 503. {rejected['error']}")
    print("Ответ не содержит save. В сохранении остаётся 10 действий.")
    print("Ход человека № 11 и ответ напарника № 12 записались бы только вместе.")


def lesson(steps: bool) -> None:
    first, second = read_examples()
    state = before_turn(first)
    plan = offer(state.view(1), first["policy"])
    print("АСТРА   /   Один запрос к Qwen на ходу 12")
    print("В двух записях совпали первые 11 действий и наблюдение напарника.")
    print("\n1. Python подготовил два сообщения. Вот что увидит модель.")
    print("\nsystem\n" + plan.prompt["system"])
    print("\nuser\n" + plan.prompt["user"])
    print("\nСопоставление букв и кодов остаётся в Python.")
    for label, action in zip(plan.prompt["labels"], plan.options, strict=True):
        print(f"   {label} → {action.uid} → {NAMES[action.uid]}")
    if steps:
        input("\nКакой ход ты выбрал бы сам? Нажми Enter для запуска Qwen. ")

    print("\n2. Загружаем локальную модель и делаем один новый запрос…", flush=True)
    with local_qwen() as model:
        answer = model(plan.prompt)
    choice = resolve(plan, answer)
    print(
        f"Ответ {choice.trace['label']}. Код {choice.uid}. Время запроса {choice.trace['ms']} мс."
    )
    print("Результат по правилам OpenSpiel —", describe(first, choice.uid))
    if steps:
        input("\nСравни с двумя прежними ответами. Нажми Enter. ")

    print("\n3. Ранее записанные ответы на такой же запрос")
    for title, game in (("Учебный пример", first), ("Основной опыт", second)):
        turn = game["events"][11]
        label = turn["llm"]["label"]
        print(f"   {title} • {label} → {turn['uid']} → {describe(game, turn['uid'])}")
    print("Оба хода разрешены. Одинаковый запрос не гарантирует совпадения выбора.")

    print("\n4. Проверка ошибки. Для теста добавим к ответу лишнее слово.")
    check_error(first, choice.trace["label"])
    print("\nНайди offer и resolve в signal_ai/llm.py, вызов модели — в signal_ai/provider.py.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", action="store_true", help="Паузы между этапами")
    try:
        lesson(parser.parse_args().steps)
    except (OSError, ModelError, RuntimeError, ValueError, EOFError) as error:
        parser.exit(1, f"Упражнение прервано. {error}\n")
