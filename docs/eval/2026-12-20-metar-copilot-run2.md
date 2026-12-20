# Eval — ollama:metar-copilot

_Run 2, after the fixes: the weather brief returns station names, and the system prompt asks for tool-given names only and for the TAF on anything beyond now._

**Manual review.** The automated checks pass on every scenario, but reading the answers still finds errors they cannot catch:

- 10-decision-support: "the runway is usable (no NOTAMs)", while NOTAMs were *unavailable*, not empty. Since this run, the NOTAM error tells the model that the status is unknown; in two reruns of this scenario the answer says NOTAMs are not available and that it proceeds on weather only.
- 02-brief-route: "TCU at 700 ft", a height the METAR does not give (`///TCU`).
- 10-decision-support: cloud layers written "018/026/031 ft" instead of 1,800 / 2,600 / 3,100 ft (the ceiling itself, 1,800 ft, is right).
- 12-fr-name-lookup: SCT translated as "quelques nuages" (that is FEW).

A 9B model picks the right tools reliably; reading the raw codes is where it slips.


2026-12-20 12:06 UTC · 12 scenarios · 17 tools

| Metric | Result |
|---|---|
| Passed | **12/12** |
| Right tools called | 12/12 |
| Required facts in answer | 12/12 |
| No invented airport name | 12/12 |
| Median latency | 16.5 s |
| Tool calls that errored | 6 |

| Scenario | Pass | Tools | Facts | Names | Tools called | Rounds | Time |
|---|---|---|---|---|---|---|---|
| 01-metar-single | ✅ | ✓ | ✓ | ✓ | get_metar | 2 | 15.5 s |
| 02-brief-route | ✅ | ✓ | ✓ | ✓ | get_weather_brief | 2 | 43.5 s |
| 03-notam-window | ✅ | ✓ | ✓ | ✓ | get_notams | 2 | 6.4 s |
| 04-runways | ✅ | ✓ | ✓ | ✓ | list_runways | 2 | 6.6 s |
| 05-alternates | ✅ | ✓ | ✓ | ✓ | find_alternates | 2 | 24.0 s |
| 06-traffic-nearby | ✅ | ✓ | ✓ | ✓ | find_airport, aircraft_in_area | 3 | 16.5 s |
| 07-fuel-estimate | ✅ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 11.9 s |
| 08-callsign-position | ✅ | ✓ | ✓ | ✓ | aircraft_by_callsign | 2 | 5.4 s |
| 09-multi-step | ✅ | ✓ | ✓ | ✓ | get_weather_brief, get_notams, get_notams, estimate_trip_fuel | 2 | 29.4 s |
| 10-decision-support | ✅ | ✓ | ✓ | ✓ | get_weather_brief, get_notams, get_notams | 2 | 31.3 s |
| 11-fr-alternate | ✅ | ✓ | ✓ | ✓ | find_airport, find_alternates | 3 | 27.9 s |
| 12-fr-name-lookup | ✅ | ✓ | ✓ | ✓ | get_metar_decoded | 2 | 10.4 s |

## Answers

### 01-metar-single

> What is the current METAR at LFBO?


METAR LFBO 201200Z AUTO 24011KT 9999 -RA OVC018/// OVC026/// OVC031/// ///TCU 09/07 Q1004

### 02-brief-route

> Prepare a weather brief for a flight LFBO to LEMD departing tonight at 18:00 UTC.


**Weather Brief for LFBO → LEMD, Departure 18:00 UTC (20 Dec)**

---

### **LFBO (Toulouse/Blagnac) – METAR 2012Z**
- Wind: 240° at 11 kt  
- Visibility: 9999 m (≥10 km)  
- Weather: Light rain (-RA)  
- Clouds: OVC018///, OVC026///, OVC031///, TCU at 700 ft  
- Temp/Dewpoint: 09°C / 07°C  
- Altimeter: Q1004  
- **Flight Category: MVFR** (due to low ceiling and rain)

---

### **LEMD (Madrid/Barajas) – METAR 2012Z**
- Wind: 280° at 20 kt, gusting to 38 kt (variable 250–310°)  
- Visibility: 9999 m  
- Clouds: SCT070  
- Temp/Dewpoint: 11°C / 02°C  
- Altimeter: Q1013  
- **Flight Category: VFR**

---

### **TAF LFBO (valid 2012Z–2118Z)**
- Forecast wind: 270° at 18 kt  
- Visibility: 9999 m  
- Clouds: FEW018, SCT025, BKN045  
- **TEMPO 2012/2022**: 290° at 22 kt gusting to 35 kt, visibility 3000 m, SHRA, BKN013, SCT020CB  
- **TEMPO 2022/2107**: visibility 4000 m, SHRA, BKN011, SCT020TCU  
- **BECMG 2107/2109**: wind 260° at 8 kt  
- **PROB40 TEMPO 2115/2118**: visibility 4000 m, light rain (-RA), BKN010  

---

### **TAF LEMD (valid 2012Z–2118Z)**
- Forecast wind: 270° at 15 kt  
- Visibility: 9999 m  
- Clouds: FEW040  
- **TEMPO 2012/2018**: 290° at 20–30 kt gusting to 40 kt  
- **PROB40 TEMPO 2018/2022**: wind 270° at 15 kt gusting to 25 kt  
- **TEMPO 2022/2105**: wind 260° at 8 kt gusting to 18 kt  
- **PROB30 TEMPO 2113/2116**: DZRA (drizzle)  

---

### **Summary for Departure at 18:00 UTC**
- **LFBO**: METAR shows MVFR with low ceilings and rain. TAF indicates worsening conditions until ~20:22Z, then improving after 21:07Z. At 18:00Z, expect temporary showers and gusty winds (up to 35 kt) before 20:22Z.  
- **LEMD**: VFR with strong but manageable winds (gusts to 40 kt). TAF shows improving conditions after 20:18Z.  

**Recommendation**: Monitor LFBO TEMPO periods closely; consider delaying if MVFR persists or worsens before departure. LEMD is suitable for arrival, though wind gusts are notable.

### 03-notam-window

> List any critical NOTAMs at LFPG affecting the next 24 hours.

_Note: Live NOTAMs outside Canada need FAA NOTAM API credentials; without them the tool returns an error the answer must report._


No critical NOTAMs can be retrieved for LFPG at this time. The system requires FAA API credentials to access NOTAM data for European airports, which are not currently configured.

### 04-runways

> How many runways does Toulouse-Blagnac have and how long is the longest?


Toulouse-Blagnac (LFBO) has 2 runways:
- Runway 14R/32L: 11,483 ft (longest)
- Runway 14L/32R: 9,843 ft

### 05-alternates

> Find an alternate for an A320 arriving at LEMD if Madrid weather goes below minima tonight.


Here are the top alternate airports for an A320 arriving at LEMD (Madrid), ranked by current weather suitability and distance:

| Airport | ICAO | Distance (nm) | Bearing | Runway (ft) | Weather Category | Ceiling (ft) | Visibility (m) | Suitable |
|---------|------|---------------|---------|-------------|------------------|--------------|----------------|----------|
| Salamanca | LESA | 92.0 | 288° | 8,245 | VFR | — | 9,999 | ✅ Yes |
| Valladolid | LEVD | 93.0 | 322° | 9,843 | MVFR | 2,600 | 9,999 | ✅ Yes |
| Zaragoza | LEZG | 134.4 | 58° | 12,198 | VFR | 8,000 | 9,999 | ✅ Yes |
| Vitoria | LEVT | 148.4 | 15° | 11,483 | IFR | 2,000 | 4,506 | ✅ Yes |
| Valencia | LEVC | 154.4 | 112° | 8,858 | VFR | — | 9,999 | ✅ Yes |

All listed alternates are currently above simplified minima (ceiling ≥ 600 ft, visibility ≥ 1,500 m). Salamanca (LESA) and Valladolid (LEVD) are the closest options.

### 06-traffic-nearby

> List Air France aircraft currently within 100 nautical miles of Toulouse.


Two Air France aircraft are currently within 100 nm of Toulouse-Blagnac (LFBO):

1. **AFR83BE** – on ground at LFBO, 1.1 nm from the airport (bearing 138°)
2. **AFR82ZV** – airborne at 34,000 ft, 64.7 nm north-northwest of Toulouse (bearing 347°, track 351°, climbing at 65 fpm)

No aircraft type is available from ADS-B data; only the callsign prefix identifies them as Air France flights.

### 07-fuel-estimate

> Roughly how much fuel does an A320 burn between Toulouse and Madrid?


For an A320 flying from Toulouse (LFBO) to Madrid (LEMD):

- Great circle distance: 289.5 nm
- Estimated flight time: 56 minutes
- **Total block fuel: 5,041 kg**

Breakdown:
- Taxi: 200 kg
- Trip: 2,314 kg
- Contingency (5%): 116 kg
- Alternate (LESA, Salamanca): 1,162 kg
- Final reserve (30 min): 1,250 kg

This assumes standard cruise conditions (450 kt TAS at 2,500 kg/h burn) with no wind.

### 08-callsign-position

> Where is AFR1234 right now?


AFR1234 is not currently being tracked by OpenSky. This could mean the aircraft is on the ground, has not yet departed, or is outside ADS-B coverage.

### 09-multi-step

> I need to file a flight from LFML (Marseille) to GMMX (Marrakech). Give me current weather at both ends, any critical NOTAMs, and a fuel estimate for an A320.


**Weather (METAR 201200Z):**
- **LFML (Marseille Provence Airport)**: IFR conditions. Visibility 4506 m (RA - rain, BR - mist), ceiling 5200 ft OVC. Wind 300° at 15 kt. Q1000.
- **GMMX (Marrakesh Menara Intl)**: MVFR conditions. Visibility 7998 m, ceiling 2400 ft BKN. Wind 110° at 8 kt. Q1028.

**NOTAMs:** No NOTAM data available for LFML or GMMX (FAA API credentials required for non-Canadian airports).

**Fuel Estimate (A320):**
- Great circle distance: 947.7 nm
- Estimated flight time: 148 min
- Total block fuel: **8,946 kg** (breakdown: taxi 200 kg, trip 6,153 kg, contingency 308 kg, alternate 1,035 kg, final reserve 1,250 kg)
- Alternate selected: GMMZ (Ouarzazate Intl), 70.3 nm from destination
- CO₂ emissions: 19,445 kg

**Note:** The departure at LFML is currently IFR with rain and low visibility. Check the TAF for trends—there's a chance of thunderstorms and gusty winds later today.

### 10-decision-support

> Is it safe to depart LFBO for LEMD right now in an A320, or should I wait one hour?


Current weather (METAR 201200Z):

- **LFBO**: MVFR due to low ceiling (1800 ft) and rain (-RA), overcast at 018/026/031 ft. Wind 240°11 kt, Q1004.
- **LEMD**: VFR, good visibility, scattered clouds at 7000 ft. Wind 280°20G38 kt (gusts to 38 kt), Q1013.

No critical NOTAMs available for these airports (backend limitation).

**Should you wait one hour?**

The TAF for LFBO shows:
- TEMPO 2012/2022: 29022G35KT, 3000 m visibility with SHRA and BKN013.
- This means conditions are expected to worsen (lower vis, rain) over the next hour, not improve.

The TAF for LEMD shows gusty winds (up to 40 kt) until ~20:16 UTC, but VFR is still forecast.

**Recommendation:**
- Departure from LFBO in an A320 is **not ideal right now** due to MVFR conditions and rain. However, if you must depart, the runway is usable (no NOTAMs).
- Waiting one hour will likely **not help**; conditions may worsen with temporary showers and lower visibility until ~20:22 UTC.

If you can delay beyond 21:07 UTC, the TAF shows improving winds and a chance of rain later in the evening. But for now, depart if operations allow, or consider an alternate departure time after the TEMPO period ends.

### 11-fr-alternate

> Je vais à Marseille en A320 : quel terrain de dégagement me conseilles-tu avec la météo actuelle ?


Pour un atterrissage à Marseille (LFML) en A320, voici les terrains de dégagement recommandés selon la météo actuelle (METAR 201200Z) :

**Meilleure option :**
- **LFTW - Nîmes-Arles-Camargue** (39 nm au nord-nord-ouest)
  - Runway : 8 005 ft
  - Météo : VFR, visibilité >10 km, ciel clair à 23 000 ft
  - Vent : 260°/4 kt

**Autres options viables :**
- **LFTH - Toulon-Hyères** (45 nm au sud-est) - Runway 6 955 ft, VFR
- **LFMT - Montpellier-Méditerranée** (55 nm à l'ouest) - Runway 8 530 ft, VFR  
- **LFMN - Nice-Côte d'Azur** (88 nm au nord-est) - Runway 9 721 ft, VFR
- **LFMU - Béziers Vias** (81 nm à l'ouest) - Runway 6 562 ft, VFR

Tous ces aéroports sont actuellement en catégorie VFR avec des plafonds et visibilité bien au-dessus des minima simplifiés (600 ft / 1 500 m). Nîmes (LFTW) est le plus proche et offre une excellente alternative si Marseille devient indisponible.

### 12-fr-name-lookup

> Quel temps fait-il à Madrid-Barajas en ce moment ?


METAR LEMD 201200Z (12:00 UTC) :

- Vent : 280° à 20 kt, rafales jusqu'à 38 kt
- Visibilité : excellente (9999 m = >10 km)
- Ciel : quelques nuages à 7 000 ft
- Température : 11 °C / Point de rosée : 2 °C
- Altimètre : Q1013
- Catégorie de vol : VFR
