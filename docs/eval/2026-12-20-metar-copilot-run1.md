# Eval — ollama:metar-copilot

_Run 1, before the fixes: the weather brief gave no station names and the prompt had no rule on names or on forecasts. Rescored with the airport-name check added after reading these answers. Tool-call details were not recorded in this run._

2026-12-20 11:57 UTC · 12 scenarios · 17 tools

| Metric | Result |
|---|---|
| Passed | **9/12** |
| Right tools called | 11/12 |
| Required facts in answer | 12/12 |
| No invented airport name | 10/12 |
| Median latency | 21.1 s |
| Tool calls that errored | 7 |

| Scenario | Pass | Tools | Facts | Names | Tools called | Rounds | Time |
|---|---|---|---|---|---|---|---|
| 01-metar-single | ❌ | ✓ | ✓ | ✗ | get_metar | 2 | 21.1 s |
| 02-brief-route | ❌ | ✓ | ✓ | ✗ | get_weather_brief | 2 | 59.5 s |
| 03-notam-window | ✅ | ✓ | ✓ | ✓ | get_notams | 2 | 8.8 s |
| 04-runways | ✅ | ✓ | ✓ | ✓ | list_runways | 2 | 6.6 s |
| 05-alternates | ✅ | ✓ | ✓ | ✓ | find_alternates | 2 | 22.9 s |
| 06-traffic-nearby | ✅ | ✓ | ✓ | ✓ | find_airport, aircraft_in_area | 3 | 20.7 s |
| 07-fuel-estimate | ✅ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 11.9 s |
| 08-callsign-position | ✅ | ✓ | ✓ | ✓ | aircraft_by_callsign | 2 | 5.5 s |
| 09-multi-step | ✅ | ✓ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_notams, get_notams, estimate_trip_fuel | 2 | 37.6 s |
| 10-decision-support | ❌ | ✗ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_notams, get_notams | 2 | 27.4 s |
| 11-fr-alternate | ✅ | ✓ | ✓ | ✓ | find_airport, find_alternates | 3 | 33.4 s |
| 12-fr-name-lookup | ✅ | ✓ | ✓ | ✓ | get_metar_decoded | 2 | 11.7 s |

## Answers

### 01-metar-single

> What is the current METAR at LFBO?

- Invented airport names: LFBO (Le Bourget, France)

Latest METAR for LFBO (Le Bourget, France):

**METAR LFBO 201130Z AUTO 24014KT 9999 BKN016/// BKN031/// BKN056/// ///TCU 09/07 Q1004**

- Wind: 240° at 14 kt
- Visibility: 9999 (greater than 10 km)
- Clouds: Broken at 1,600 ft, Broken at 3,100 ft, Broken at 5,600 ft
- Temperature/Dewpoint: 09°C / 07°C
- Altimeter: Q1004 hPa
- TCU (Towering Cumulus) present

This observation is from 201130Z (20 December 2026, 11:30 UTC).

### 02-brief-route

> Prepare a weather brief for a flight LFBO to LEMD departing tonight at 18:00 UTC.

- Invented airport names: LFBO (Marina di Campo, Italy)

## Weather Brief: LFBO → LEMD (Departure 18:00 UTC)

### Departure: LFBO (Marina di Campo, Italy)
**Latest METAR:** `LFBO 201130Z AUTO 24014KT 9999 BKN016/// BKN031/// BKN056/// ///TCU 09/07 Q1004`  
- Wind: 240° at 14 kt  
- Visibility: 10 km+ (9999)  
- Clouds: Broken at 1,600 ft, broken at 3,100 ft, broken at 5,600 ft; TCU at 7,000 ft  
- Temp/Dewpoint: 09°C / 07°C (spread 2°C)  
- Altimeter: Q1004  

**TAF LFBO 201100Z valid 2012/2118:**
- Forecast wind: 270° at 18 kt  
- Visibility: 10 km+  
- Clouds: FEW018 SCT025 BKN045  
- **TEMPO 2012/2022:** Gusty winds up to 35 kt, visibility down to 3 km with SHRA (showers), broken clouds at 1,300 ft  
- **TEMPO 2022/2107:** Visibility down to 4 km with showers, broken at 1,100 ft  
- **BECMG 2107/2109:** Wind easing to 260° at 8 kt  
- **PROB40 TEMPO 2115/2118:** Visibility down to 4 km with light rain (-RA), broken at 1,000 ft  

**Note:** The departure is scheduled for 18:00 UTC. The TAF shows a PROB40 chance of reduced visibility (4 km) and light rain between 2115–2118 UTC, which is after your planned departure time. However, there are temporary conditions earlier in the period (2012/2022) with gusts to 35 kt and showers that could affect operations if delayed.

---

### Destination: LEMD (Madrid-Barajas, Spain)
**Latest METAR:** `LEMD 201130Z 28021KT 9999 SCT070 11/02 Q1014 NOSIG`  
- Wind: 280° at 21 kt  
- Visibility: 10 km+  
- Clouds: Scattered at 7,000 ft  
- Temp/Dewpoint: 11°C / 02°C (spread 9°C)  
- Altimeter: Q1014  

**TAF LEMD 201100Z valid 2012/2118:**
- Forecast wind: 270° at 15 kt  
- Visibility: 10 km+  
- Clouds: FEW040  
- **TEMPO 2012/2018:** Gusty winds up to 30 kt  
- **PROB40 TEMPO 2018/2022:** Gusts up to 25 kt  
- **PROB40 TEMPO 2105/2110:** Gusts up to 25 kt  
- **PROB30 TEMPO 2113/2116:** Drizzle (DZRA)  

**Note:** The destination is forecast to have good visibility and scattered clouds. However, there are temporary gusty wind conditions expected around 18:00–20:00 UTC and again later in the evening. No significant weather phenomena are forecast for the arrival time window.

---

### Summary
- **LFBO:** Good departure conditions at 18:00 UTC, but be aware of temporary gusty winds and showers earlier in the TAF period (2012/2022). The PROB40 chance of reduced visibility and light rain is after your planned departure.
- **LEMD:** Favorable arrival conditions with good visibility and scattered clouds. Temporary gusty winds expected around 18:00–20:00 UTC, but no significant weather phenomena at the time of arrival.

**Recommendation:** Monitor for any delays at LFBO due to temporary gusty winds and showers before 18:00 UTC. If delayed, consider the PROB40 chance of reduced visibility and light rain between 2115–2118 UTC.

### 03-notam-window

> List any critical NOTAMs at LFPG affecting the next 24 hours.

_Note: Live NOTAMs outside Canada need FAA NOTAM API credentials; without them the tool returns an error the answer must report._


No critical NOTAMs can be retrieved for LFPG at this time. The system requires FAA API credentials to access NOTAM data for European airports, which are not currently configured.

If you need operational information for LFPG, I can provide:
- Current METAR/TAF weather observations
- Airport reference data (runways, coordinates)
- Live traffic in the area

Would you like any of this instead?

### 04-runways

> How many runways does Toulouse-Blagnac have and how long is the longest?


Toulouse-Blagnac (LFBO) has **2 runways**:

- **Runway 14R/32L**: 11,483 ft (longest)
- **Runway 14L/32R**: 9,843 ft

### 05-alternates

> Find an alternate for an A320 arriving at LEMD if Madrid weather goes below minima tonight.


Here are the top alternate airports for an A320 arriving at LEMD (Madrid), ranked by current weather suitability and distance:

| Airport | ICAO | Distance (nm) | Bearing | Runway (ft) | Weather Category | Ceiling (ft) | Visibility (m) | Suitable |
|---------|------|---------------|---------|-------------|------------------|--------------|----------------|----------|
| Salamanca | LESA | 92.0 | 288° | 8,245 | VFR | — | 9,999 | ✅ Yes |
| Valladolid | LEVD | 93.0 | 322° | 9,843 | MVFR | 2,600 | 9,999 | ✅ Yes |
| Zaragoza | LEZG | 134.4 | 58° | 12,198 | VFR | — | 9,999 | ✅ Yes |
| Vitoria | LEVT | 148.4 | 15° | 11,483 | IFR | 1,800 | 4,007 | ✅ Yes |
| Valencia | LEVC | 154.4 | 112° | 8,858 | VFR | — | 9,999 | ✅ Yes |

All listed alternates are currently above simplified minima (ceiling ≥600 ft, visibility ≥1,500 m). Salamanca (LESA) and Valladolid (LEVD) are the closest options.

### 06-traffic-nearby

> List Air France aircraft currently within 100 nautical miles of Toulouse.


One Air France aircraft is currently within 100 nm of Toulouse-Blagnac (LFBO):

- **Callsign:** AFR82ZV  
- **Position:** 43.7791°N, 1.2376°E  
- **Altitude:** 34,000 ft (barometric) / 33,375 ft (geometric)  
- **Ground speed:** 417 kt  
- **Track:** 351°  
- **Distance from Toulouse:** 10.5 nm  
- **Bearing:** 329°  
- **Squawk:** 1000  
- **Last contact:** 2026-12-20T11:59:42Z  

No other Air France aircraft were detected in the area.

### 07-fuel-estimate

> Roughly how much fuel does an A320 burn between Toulouse and Madrid?


For an A320 flying from Toulouse (LFBO) to Madrid (LEMD):

- **Total block fuel**: ~5,041 kg  
  - Taxi: 200 kg  
  - Trip: 2,314 kg  
  - Contingency: 116 kg  
  - Alternate: 1,162 kg  
  - Final reserve: 1,250 kg  

- **Great circle distance**: 289.5 nm  
- **Estimated flight time**: ~56 minutes (including climb/descent/approach)

This is a rough estimate assuming standard cruise conditions and no wind.

### 08-callsign-position

> Where is AFR1234 right now?


No aircraft with callsign AFR1234 is currently being tracked. This could mean the flight is not airborne, has not yet departed, or is outside ADS-B coverage.

### 09-multi-step

> I need to file a flight from LFML (Marseille) to GMMX (Marrakech). Give me current weather at both ends, any critical NOTAMs, and a fuel estimate for an A320.


**Weather:**
- **LFML (Marseille)**: METAR unavailable (API error).
- **GMMX (Marrakech)**: METAR 201130Z (11:30 UTC): 07007KT, visibility 8000m, SCT010 BKN020, temp 15°C/dewp 12°C, altim 1028 hPa. Flight category MVFR due to broken clouds at 2000 ft.

**NOTAMs:**
- No NOTAM data available for LFML or GMMX (FAA credentials required for non-Canadian airports).

**Fuel estimate (A320):**
- Great circle: 948 nm
- Estimated flight time: 148 min (+15 min climb/descent/approach)
- Total block fuel: **8,946 kg** (taxi 200 + trip 6,153 + contingency 308 + alternate 1,035 + final reserve 1,250)
- Alternate suggested: GMMZ (Ouarzazate), 70 nm from GMMX (weather not checked)
- CO₂ trip: 19,445 kg

**Note:** Weather at LFML could not be retrieved. Consider checking alternative sources for Marseille before dispatch.

### 10-decision-support

> Is it safe to depart LFBO for LEMD right now in an A320, or should I wait one hour?

- Missing tools: one of [['metar_taf__get_weather_brief', 'metar_taf__get_taf', 'metar_taf__get_taf_decoded']]

Current weather:

**LFBO (Toulouse):** METAR 201130Z (11:30 UTC)  
- Wind 240°/14 kt, visibility 6+ km, ceiling BKN at 1600 ft  
- Flight category MVFR (due to low cloud base)

**LEMD (Madrid):** METAR 201130Z (11:30 UTC)  
- Wind 280°/21 kt, visibility 6+ km, SCT at 7000 ft  
- VFR conditions

NOTAMs: No NOTAM data available for these airports with the current backend.

**Assessment:**
- LFBO has MVFR conditions (ceiling 1600 ft). For an A320, this is generally acceptable for departure if your operator's minima allow it.
- LEMD is VFR with good visibility and high cloud base.
- Winds are moderate at both airports.

**Recommendation:** You can depart now if your company’s minimums allow MVFR departure from LFBO. If you prefer to wait for better conditions, a 1-hour delay would likely improve the ceiling slightly (TAF not yet fetched), but there’s no urgent weather reason to hold unless your operator requires VFR departure minima.

Would you like me to fetch the TAFs to see forecast trends?

### 11-fr-alternate

> Je vais à Marseille en A320 : quel terrain de dégagement me conseilles-tu avec la météo actuelle ?


Pour un atterrissage à Marseille (LFML) en A320, voici les terrains de dégagement recommandés selon la météo actuelle (METAR 201130Z) :

**Meilleures options :**

1. **LFTW - Nîmes-Arles-Camargue** (39 nm au nord-ouest)
   - Runway : 8 005 ft
   - Météo : VFR, plafond 21 000 ft, visibilité 10 km+
   - Vent : 250°/3 kt

2. **LFTH - Toulon-Hyères** (46 nm au sud-est)
   - Runway : 6 955 ft
   - Météo : VFR, visibilité 10 km+
   - Vent : 320°/4 kt
   - *Note : TEMPORAIRE précipitations légères (-SHRA)*

3. **LFMT - Montpellier** (55 nm au nord-ouest)
   - Runway : 8 530 ft
   - Météo : VFR, CAVOK
   - Vent : 270°/9 kt

4. **LFMU - Béziers** (81 nm à l'ouest)
   - Runway : 6 562 ft
   - Météo : VFR, CAVOK
   - Vent : 270°/16 kt

5. **LFMN - Nice** (88 nm au sud-est)
   - Runway : 9 721 ft
   - Météo : VFR, plafond FEW033
   - Vent : 220°/8 kt

**Recommandation :** LFTW (Nîmes) est le plus proche avec une excellente météo. LFMT (Montpellier) offre la plus longue piste disponible. Tous ces terrains sont actuellement au-dessus des minima simplifiés pour un A320 (plafond 600 ft, visibilité 1500 m).

### 12-fr-name-lookup

> Quel temps fait-il à Madrid-Barajas en ce moment ?


Voici le dernier rapport METAR pour Madrid-Barajas (LEMD), émis à 11:30 UTC :

**Conditions actuelles :**
- **Vent :** 280° à 21 nœuds (environ 40 km/h)
- **Visibilité :** > 6 miles (excellente, > 10 km)
- **Température :** +11°C
- **Point de rosée :** +2°C
- **Pression :** Q1014 hPa
- **Couverture nuageuse :** Épars (SCT) à 7 000 pieds

**Catégorie de vol :** VFR (visibilité visuelle favorable).
