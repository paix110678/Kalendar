from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo


Result = Literal["korrekt", "fast", "falsch", "nicht_beurteilbar"]
FAMILY_TIMEZONE = ZoneInfo("Europe/Berlin")


def family_today(now: datetime | None = None) -> date:
    now = now if now is not None else datetime.now(timezone.utc)
    if now.utcoffset() is None:
        raise ValueError("Ein Zeitpunkt mit Zeitzone ist erforderlich.")
    return now.astimezone(FAMILY_TIMEZONE).date()


def next_box(level: int, result: Result, completed_date: date, due_date: date) -> tuple[int, date]:
    if level not in (1, 2, 3):
        raise ValueError("Ungültige Vokabelkasten-Ebene.")
    if result == "nicht_beurteilbar":
        return level, due_date
    if result == "korrekt":
        level = min(level + 1, 3)
    elif result == "falsch":
        level = 1
    elif result != "fast":
        raise ValueError("Ungültiges Bewertungsergebnis.")
    return level, completed_date + timedelta(days={1: 1, 2: 3, 3: 7}[level])


def next_weakness(score: int, active: bool, resolved: bool, result: Result) -> tuple[int, bool, bool]:
    if not 0 <= score <= 10 or (active and score == 0):
        raise ValueError("Ungültiger Schwerpunktstand.")
    if result == "falsch":
        score = min(10, score + 2)
    elif result == "fast":
        score = min(10, score + 1)
    elif result == "korrekt":
        score = max(0, score - 1)
    elif result != "nicht_beurteilbar":
        raise ValueError("Ungültiges Bewertungsergebnis.")
    if active and score == 0:
        return score, False, True
    if not active and score >= 4:
        return score, True, False
    return score, active, resolved


def next_level(level: int, rounds: list[list[Result]]) -> int:
    if not 1 <= level <= 10 or len(rounds) > 3:
        raise ValueError("Ungültiger Niveaustand.")
    weights = {"korrekt": 2, "fast": 1, "falsch": 0}
    for results in rounds:
        if any(result not in (*weights, "nicht_beurteilbar") for result in results):
            raise ValueError("Ungültiges Bewertungsergebnis.")
    if len(rounds) < 3 or any(not any(result != "nicht_beurteilbar" for result in results) for results in rounds):
        return level
    graded = [result for results in rounds for result in results if result != "nicht_beurteilbar"]
    score = sum(weights[result] for result in graded)
    if score * 100 >= len(graded) * 180:
        return min(level + 1, 10)
    if score * 100 < len(graded) * 100:
        return max(level - 1, 1)
    return level
