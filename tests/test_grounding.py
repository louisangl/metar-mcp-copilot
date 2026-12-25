"""Tests for the check that an answer's figures come from the tools."""

from __future__ import annotations

import pytest

from metar_copilot.agent.grounding import shifted_time, unexpected_airport, unsupported
from metar_copilot.common import airports

FUEL = (
    '{"great_circle_nm": 289.5, "est_flight_time_min": 56, "fuel_kg": {"taxi": 200, "trip": 2314, "contingency": 116, '
    '"alternate": 905, "final_reserve": 1250, "total_block": 4784}, "co2_trip_kg": 7311}'
)
METAR = "METAR LFBO 242100Z 09003KT 5000 BR OVC002 07/07 Q1025"


@pytest.mark.parametrize(
    "answer",
    [
        "4 784 kg au total, dont 2 314 kg de vol.",
        "Total 4,784 kg, trip 2,314 kg.",
        "289,5 nm, soit environ 290 nm ou 536 km.",
        "CO2 : 7 300 kg",
        "Un A320 part à 21:10, arrive vers 23h00 le 24/12/2026 (TAF 2418/2600).",
        "Vol de 56 min (0h56), 5 % de marge, 3 options.",  # small numbers are not checked
        "2 314kg de vol, 4784kg au total",
        "Entre 2110 et 2300 UTC.",
    ],
)
def test_figures_taken_from_the_tools(answer: str):
    assert unsupported(answer, ["Départ 2110Z, arrivée 23h", FUEL, "TAF LFBO 2418/2600"]) == []


def test_figures_taken_from_a_raw_metar():
    answer = "METAR LFBO 2100Z : vent 090° 3 kt, 5000 m, plafond 200 ft (OVC002), QNH 1025"
    assert unsupported(answer, [METAR]) == []


def test_the_fuel_breakdown_it_once_invented():
    # The total was right, everything below it was made up.
    answer = "Total 4784 kg : taxi 150, vol ~3900 kg, contingence 240, réserve 344 kg."
    assert unsupported(answer, [FUEL]) == ["150", "3900", "240", "344"]


def test_units_stuck_to_the_figure_do_not_hide_it():
    answer = "taxi ~150kg, trip ~3900kg, plafond 9999ft, 4784kg"
    assert unsupported(answer, [FUEL]) == ["150", "3900", "9999"]


@pytest.mark.parametrize("answer", ["réserve 3000 kg", "plafond 300 ft", "total 5000 kg"])
def test_a_round_figure_is_not_a_rounded_one(answer: str):
    assert unsupported(answer, [FUEL]) == [answer.split()[1]]


def test_ten_kilometres_or_more_may_be_written_in_metres():
    given = ['{"forecast": ["visibility 10 km or more, ceiling 1500 ft"]}']
    assert unsupported("visibilité 10 000 m ou plus, plafond 1500 ft", given) == []


def test_a_year_and_a_ceiling_look_alike():
    assert unsupported("Le 25/12/2026, plafond 2045 ft", ["rien"]) == ["2045"]


def test_what_looks_like_a_callsign():
    given = ["METAR LFBO 242100Z Q1025", "runway 32", "ATR 72-600"]
    assert unsupported("Piste RWY32, QNH1025, en ATR72", given) == []
    assert unsupported("Le vol TVF72 suit", given) == ["TVF72"]


def test_the_aircraft_it_once_invented():
    answer = "| AFR1234 | 35000 ft | 450 kt |\n| EZY456 | 28000 ft | 420 kt |"
    assert unsupported(answer, ["Qui vole autour de Toulouse ?", FUEL]) == [
        *("35000", "450", "28000", "420"),
        *("AFR1234", "EZY456"),
    ]
    assert unsupported("AFR1234 is at 35000 ft", ['{"callsign": "AFR1234", "ft": 35000}']) == []


def test_the_departure_time_it_once_recommended():
    # Nothing in the forecast changes at 8:30.
    given = ["Et si je pars deux heures plus tard que 7h ?", "until 25 Dec 11:00 UTC: fog"]
    answer = "Brouillard jusqu'à 11h00 UTC : partez à 7h00, ou entre 8h30 et 09:30."
    assert unsupported(answer, given) == ["8h30", "09:30"]


@pytest.mark.parametrize(
    "source",
    [
        "il arrive vers 18h",
        "at 6pm",
        "TAF LFBO 2418/2524",
        "FM241800 OVC010",
        "241800Z",
        "T18:00:00Z",
    ],
)
def test_the_ways_to_give_a_time(source: str):
    assert unsupported("18:00 UTC, 18h00 ou 1800Z", [source]) == []
    assert unsupported("à 17:00", [source]) == ["17:00"]


@pytest.mark.parametrize(
    "answer", ["3 500 mètres", "3,500 meters", "3 500 x 45 m", "entre 3 000 et 3 500 m", "FL350"]
)
def test_units_in_full_and_shared_units(answer: str):
    assert unsupported(answer, ["runways: 11483, 9843 ft", "altitude_ft: 35000"]) == []


def test_a_latitude_is_not_a_thousand():
    given = ['{"lat": 43.629101, "lon": 1.36382, "kg": 5655}']
    assert unsupported("43.629°N, 1.364°E, 5.655 kg", given) == []
    assert unsupported("total 7.120 kg", given) == ["7120"]


def test_a_figure_may_be_cut_instead_of_rounded():
    assert unsupported("149 nm ou 150 nm", ["distance_nm: 149.6"]) == []
    assert unsupported("148 nm", ["distance_nm: 149.6"]) == ["148"]


def test_kilometres_in_full():
    assert unsupported("à 277 kilomètres", ["distance_nm: 149.6"]) == []


@pytest.mark.parametrize(
    "answer",
    ["vers 9h", "Attendez 14 h 30", "à 9 heures", "by 9am", "after 09 UTC", "10h00", "10:00Z"],
)
def test_an_invented_hour_however_it_is_written(answer: str):
    # 600 ft is not 10:00, whatever its minutes after midnight.
    assert unsupported(answer, ["ceiling 600 ft, 24 Dec 23:00 UTC"]) != []


@pytest.mark.parametrize("answer", ["à 23h", "vers 23 h 00", "at 11pm", "dans 2 h", "vol de 1h30"])
def test_hours_that_were_given_and_durations(answer: str):
    assert unsupported(answer, ['24 Dec 23:00 UTC, "flight_time_min": 90']) == []


def test_figures_stuck_to_a_word():
    assert unsupported("QNH1018, FL240", ["Q1033"]) == ["1018", "24000"]
    assert unsupported("QNH1033", ["Q1033"]) == []


def test_the_user_may_give_the_time_in_utc():
    assert unsupported("Arrivée à 18:00 UTC", ["J'arrive à 1800 UTC"]) == []


def test_a_conversion_only_counts_with_its_unit():
    assert unsupported("3 500 m", ["length_ft: 11483"]) == []
    assert unsupported("3 500 kg", ["length_ft: 11483"]) == ["3500"]


# --- times passed to the tools -----------------------------------------------


@pytest.mark.parametrize(
    ("value", "question", "meant"),
    [
        ("2026-12-25 06:00", "demain matin à 7h en B737", "07:00"),
        ("2026-12-24T22:00Z", "arrive vers 23h UTC", "23:00"),
        ("23:00", "leaving at 1am", "01:00"),
        ("2026-12-25 07:00", "demain matin à 7h", None),
        ("06:00", "demain à 7h, heure locale", None),
        ("06:00", "demain à 7h heure de Paris", None),
        ("06:00", "leaving at 7am Paris time", None),
        ("2026-12-25 09:00", "Et si je pars deux heures plus tard ?", None),
        ("22:04", "arrive vers 23h", None),  # an arrival, less the flight time
        ("", "demain à 7h", None),
    ],
)
def test_a_time_the_model_converted(value: str, question: str, meant: str | None):
    assert shifted_time(value, question) == meant


# --- airports ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "question"),
    [
        ("LFBO", "Météo à LFBO ?"),
        ("LFBO", "tls ory 6am"),
        ("LFBO", "Un A320 arrive à Toulouse"),
        ("LEBL", "Je vais à Barcelone"),  # close to Barcelona
        ("Bordeaux", "Je pars de Bordeaux"),
        ("Paris", "Je pars de Bordeaux"),  # several airports: the tool says so
        ("ZZZZ", "Météo à ZZZZ ?"),  # unknown: the tool says so
    ],
)
async def test_airports_the_user_spoke_of(ourairports: None, code: str, question: str):
    assert unexpected_airport(code, question, "", await airports.load()) is None


@pytest.mark.parametrize(
    ("place", "question"),
    [
        ("LFBO", "Je dois aller de Bordeaux à Bruxelles demain matin, c'est jouable ?"),
        ("LFPG", "TLS ORY 6am 25/12 A350"),
        ("LEMD", "Quel est l'aéroport le plus proche ?"),
        ("Toulouse", "Je pars de Bordeaux"),
        ("LFBO", "Un Airbus A320 de Bordeaux à Bruxelles demain ?"),
        ("LFPG", "Je dois aller de Bordeaux à Bruxelles"),
    ],
)
async def test_an_airport_nobody_spoke_of(ourairports: None, place: str, question: str):
    db = await airports.load()
    airport = unexpected_airport(place, question, "", db)
    assert airport is not None and airport is db.require(place)
    assert unexpected_airport(place, question, f'[{{"ident": "{airport.ident}"}}]', db) is None
