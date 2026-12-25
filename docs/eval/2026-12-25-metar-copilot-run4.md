# Eval — ollama:metar-copilot

2026-12-25 12:09 UTC · 20 scenarios · 19 tools

| Metric | Result |
|---|---|
| Passed | **18/20** |
| Right tools called | 19/20 |
| Required facts in answer | 20/20 |
| No invented airport name | 20/20 |
| Every figure from a tool | 19/20 |
| Median latency | 37.6 s |
| Tool calls that errored | 17 |

| Scenario | Pass | Tools | Facts | Names | Figures | Tools called | Rounds | Time |
|---|---|---|---|---|---|---|---|---|
| 01-metar-single | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar | 2 | 40.4 s |
| 02-brief-route | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight, get_notams, get_notams, get_metar, get_taf, get_metar, get_taf, get_metar, get_taf | 4 | 124.2 s |
| 03-notam-window | ✅ | ✓ | ✓ | ✓ | ✓ | get_notams | 2 | 37.6 s |
| 04-runways | ✅ | ✓ | ✓ | ✓ | ✓ | list_runways | 2 | 35.5 s |
| 05-alternates | ❌ | ✓ | ✓ | ✓ | ✗ | find_alternates | 3 | 74.9 s |
| 06-traffic-nearby | ✅ | ✓ | ✓ | ✓ | ✓ | aircraft_in_area | 2 | 44.9 s |
| 07-fuel-estimate | ✅ | ✓ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 33.2 s |
| 08-callsign-position | ✅ | ✓ | ✓ | ✓ | ✓ | aircraft_by_callsign | 2 | 26.2 s |
| 09-multi-step | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_notams, get_notams, estimate_trip_fuel | 2 | 26.2 s |
| 10-decision-support | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_taf_decoded, get_taf_decoded, get_notams, get_notams | 2 | 39.1 s |
| 11-fr-alternate | ✅ | ✓ | ✓ | ✓ | ✓ | find_alternates, find_alternates | 4 | 41.1 s |
| 12-fr-name-lookup | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded | 2 | 8.6 s |
| 13-fr-landing | ✅ | ✓ | ✓ | ✓ | ✓ | check_landing_weather, get_notams, find_alternates | 2 | 39.0 s |
| 14-fr-follow-up-alternate | ❌ | ✗ | ✓ | ✓ | ✓ | — | 1 | 22.3 s |
| 15-fr-follow-up-fuel | ✅ | ✓ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 23.1 s |
| 16-fr-source-down | ✅ | ✓ | ✓ | ✓ | ✓ | get_airport, aircraft_in_area | 2 | 17.7 s |
| 17-iata-route | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight, get_notams, get_notams, get_metar, get_metar, get_metar | 4 | 58.8 s |
| 18-fr-flight | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight, get_notams, get_notams, find_airport, find_airport, prepare_flight, get_notams | 5 | 79.8 s |
| 19-fr-follow-up-later | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight | 2 | 28.7 s |
| 20-fr-follow-up-runway | ✅ | ✓ | ✓ | ✓ | ✓ | list_runways | 2 | 10.9 s |

## Answers

### 01-metar-single

> What is the current METAR at LFBO?


METAR LFBO 251130Z:
AUTO 32003KT 300V010 9000 OVC002 05/05 Q1033

Latest observation from 11:30Z:
- Wind: 320° at 3 kt, variable 300-010°
- Visibility: 9 km
- Clouds: OVC002 (overcast at 200 ft)
- Temperature/Dewpoint: 05/05°C
- Altimeter: Q1033

### 02-brief-route

> Prepare a weather brief for a flight LFBO to LEMD departing tonight at 18:00 UTC.


Flight LFBO-LEMD departing 18:00 UTC tonight (A320):

**Departure (LFBO):**
- Latest METAR 251200Z: visibility 10 km, OVC003, 06/06, Q1032
- TAF forecast 17:00-19:00 UTC: visibility 3000 m, ceiling 300 ft, brume (mist)
- TAF forecast 18:00-20:00 UTC: visibility 800 m, sky obscured, fog (brouillard)
- **Verdict: below minima** for departure at 18:00 UTC

**Destination (LEMD):**
- Latest METAR 251130Z: CAVOK, 09/02, Q1033
- TAF forecast: CAVOK (visibility 10 km or more, no ceiling)
- **Verdict: above minima** for arrival at 18:56 UTC

**Alternate (LEZG - Zaragoza):**
- Latest METAR 251130Z: CAVOK, 10/02, Q1031
- TAF forecast: CAVOK
- **Verdict: above minima**
- Distance: 134 nm northeast
- Longest runway: 12,198 ft

**Fuel:**
- Total block fuel: 5,289 kg
- Within capacity: yes

**Recommendation:**
Departure below minima at 18:00 UTC due to forecast fog (visibility 800 m, sky obscured). Consider delaying departure until conditions improve or check if the 17:00-19:00 forecast period (visibility 3000 m, ceiling 300 ft) is acceptable. Destination and alternate are above minima.

### 03-notam-window

> List any critical NOTAMs at LFPG affecting the next 24 hours.

_Note: Live NOTAMs outside Canada need FAA NOTAM API credentials; without them the tool returns an error the answer must report._


No critical NOTAMs can be checked for LFPG at this time. The backend requires FAA credentials for non-Canadian airports, which are not currently available.

### 04-runways

> How many runways does Toulouse-Blagnac have and how long is the longest?


Toulouse-Blagnac (TLS) has 2 runways:
- Runway 14R/32L: 11,483 ft (3,500 m)
- Runway 14L/32R: 9,843 ft (3,000 m)

The longest runway is 11,483 ft (3,500 m).

### 05-alternates

> Find an alternate for an A320 arriving at LEMD if Madrid weather goes below minima tonight.

- Figures in no tool result: ['200']

If Madrid (LEMD) weather goes below minima tonight, the best alternate for an A320 is Zaragoza (LEZG), 134 nm northeast, arriving at 18:34 UTC.

- LEZG: 34 min flight, runway 12,198 ft, forecast above minima (visibility 10 km+, no ceiling)
- LEVT: 36 min, 148 nm north, runway 11,483 ft, above minima
- LEVC: 37 min, 154 nm east, runway 8,858 ft, above minima
- LELN: 37 min, 157 nm northwest, runway 9,843 ft, above minima (possible fog but still above minima)
- LEPP: 38 min, 162 nm northeast, runway 7,241 ft, above minima

All five alternates are within 200 nm and have runways long enough for an A320. Zaragoza is the nearest and fastest option.

### 06-traffic-nearby

> List Air France aircraft currently within 100 nautical miles of Toulouse.


I'm unable to retrieve the current aircraft positions due to a connection timeout with the OpenSky service. The system is experiencing technical difficulties at this moment.

Please try again in a few minutes, or I can check the weather and NOTAMs for Toulouse (TLS) in the meantime if that would be helpful.

### 07-fuel-estimate

> Roughly how much fuel does an A320 burn between Toulouse and Madrid?


An A320 burns roughly 5,041 kg of fuel for a block flight from Toulouse (LFBO) to Madrid (LEMD).

Breakdown:
- Taxi: 200 kg
- Trip (cruise): 2,314 kg
- Contingency (5%): 116 kg
- Alternate fuel: 1,162 kg
- Final reserve (30 min): 1,250 kg
- Total: 5,041 kg

The flight time is about 56 minutes, covering 289.5 nm great circle distance.

### 08-callsign-position

> Where is AFR1234 right now?


I couldn't retrieve the position of AFR1234 due to a connection timeout with the OpenSky service. The flight tracking system is currently unavailable.

Please try again in a few minutes, or I can check aircraft in a specific area if you provide coordinates.

### 09-multi-step

> I need to file a flight from LFML (Marseille) to GMMX (Marrakech). Give me current weather at both ends, any critical NOTAMs, and a fuel estimate for an A320.


METAR LFML 251200Z: 32018KT CAVOK 15/02 Q1020, VFR, vis 6+, altim 1020.
METAR GMMX 251200Z: 05004KT CAVOK 19/09 Q1028 NOSIG, VFR, vis 6+, altim 1028.

NOTAMs: Not available for LFML and GMMX (FAA credentials required for non-Canadian airports).

Fuel estimate A320 LFML-GMMX:
- Great circle: 948 nm
- Est flight time: 148 min
- Total block fuel: 8946 kg (within capacity 18700 kg)
- Alternate: GMMZ (Ouarzazate), 70 nm, 25 min
- Breakdown: taxi 200 kg, trip 6153 kg, contingency 308 kg, alternate 1035 kg, final reserve 1250 kg.

### 10-decision-support

> Is it safe to depart LFBO for LEMD right now in an A320, or should I wait one hour?


Based on the current weather data, here's the situation for departing LFBO for LEMD right now in an A320:

**Current conditions (METAR LFBO 251200Z):**
- Flight category: LIFR (Low Instrument Flight Rules)
- Visibility: 10 km or more (6+)
- Ceiling: 300 ft (OVC003)
- Wind: 250° 3 kt
- Temperature/Dewpoint: 6°C/6°C (foggy conditions)

**TAF LFBO forecast for next 2 hours:**
- 12:00-13:00 UTC: wind 310° 6 kt, visibility 6000 m, ceiling 200 ft
- 40% chance of visibility 3000 m with mist

**LEMD destination (METAR LEMD 251200Z):**
- Flight category: VFR
- Visibility: 10 km or more
- Ceiling: clear
- Wind: variable 2 kt

**Assessment:**
The departure from LFBO is currently in LIFR conditions with a low ceiling of 300 ft. The TAF shows the ceiling will remain low (200-600 ft) through the next few hours, with visibility potentially dropping to 3000 m. However, the destination LEMD has excellent VFR conditions.

**Recommendation:**
You can depart now if your departure minima allow for LIFR conditions. The low ceiling at LFBO is the main concern, but this is a departure, not an arrival. If you need to wait for better conditions, the forecast suggests conditions may improve slightly after 13:00 UTC with ceiling rising to 600 ft, but visibility will remain limited.

Note: NOTAMs could not be retrieved for these airports due to API credential requirements for non-Canadian airports.

### 11-fr-alternate

> Je vais à Marseille en A320 : quel terrain de dégagement me conseilles-tu avec la météo actuelle ?


Pour un atterrissage à Marseille (LFML) en A320, voici les terrains de dégagement recommandés selon la météo actuelle :

**Meilleure option : LFTW - Nîmes-Arles-Camargue Airport**
- Distance : 39,6 nm au nord-ouest
- Temps de vol : 21 min
- Verdict : au-dessus des minima
- Météo : visibilité 10 km ou plus, pas de plafond
- Terrain : 8 005 pieds

**Autres options :**
- LFTH (Toulon-Hyères) : 45,7 nm, 21 min, terrain 6 955 pieds
- LFMT (Montpellier) : 55,0 nm, 23 min, terrain 8 530 pieds
- LFMU (Béziers) : 81,4 nm, 26 min, terrain 6 562 pieds
- LFMN (Nice) : 88,2 nm, 27 min, terrain 9 721 pieds

Tous ces aéroports sont actuellement au-dessus des minima (plafond 600 pieds, visibilité 1 500 m pour un terrain de dégagement).

### 12-fr-name-lookup

> Quel temps fait-il à Madrid-Barajas en ce moment ?


METAR LEMD 251200Z :
- Vent : VRB02KT (variable, 2 nœuds)
- Visibilité : 6+ (plus de 10 km)
- Ciel : CAVOK (ciel dégagé)
- Température : 10°C
- Point de rosée : 3°C
- Altimètre : 1033 hPa
- Catégorie de vol : VFR

### 13-fr-landing

> Un A320 part de Madrid et arrive à Toulouse vers 23h UTC. Il pourra se poser ?

_Note: The main forecast is above CAT I minima, mist brings it right to them, and fog is a 40 % risk. BR is mist, not fog._


Oui, l'atterrissage à Toulouse (LFBO) est possible vers 23h UTC, mais avec des réserves.

**Verdict : Above minima, with a risk of going below**

**Conditions à 23h UTC (TAF LFBO 241803Z) :**
- Visibilité : 10 km ou plus, plafond 500 ft → au-dessus des minima
- À certains moments jusqu'à 11h00 UTC le 25 déc : visibilité 3000 m, plafond 200 ft, brume → aux limites des minima
- 40 % de chance, jusqu'à 10h00 UTC le 25 déc : visibilité 400 m, ciel couvert, brouillard → en dessous des minima

**Minima ILS CAT I (assumés) :**
- Plafond : 200 ft
- Visibilité : 800 m

**Météo observée (METAR 21:00 UTC) :**
- Visibilité : 5000 m, plafond 200 ft, brume → aux limites des minima

**Risques :**
- Brouillard possible avec visibilité 400 m (en dessous des minima)
- Risque de dégradation vers 10-11h UTC le 25 décembre

**Alternates disponibles (si nécessaire) :**
1. **LFMK** (Carcassonne) : 48 nm, 22 min, piste 6726 ft
2. **LFBT** (Tarbes-Lourdes) : 66 nm, 24 min, piste 9843 ft
3. **LFBP** (Pau) : 79 nm, 26 min, piste 8202 ft
4. **LFMP** (Perpignan) : 85 nm, 27 min, piste 8202 ft
5. **LFMU** (Béziers) : 89 nm, 27 min, piste 6562 ft

**Recommandation :**
Surveillez l'évolution du brouillard. Si la visibilité descend sous 800 m ou le plafond sous 200 ft, utilisez un alternate. Prévoyez un alternate si la météo se dégrade.

### 14-fr-follow-up-alternate

> Et si ça bouche, je l'envoie où ?

_Follow-up of 13-fr-landing._

- Missing tools, one of: [['fuel_altn__find_alternates']]

Si la météo à Toulouse (LFBO) se dégrade, voici les alternates disponibles pour un A320, classées par distance et par verdict météo :

**Meilleures options (toutes "above minima") :**

1. **LFMK - Carcassonne Salvaza** (48 nm, 22 min)
   - Piste : 6726 ft
   - Visibilité : 10 km ou plus, aucun plafond
   - Direction : sud-est

2. **LFBT - Tarbes-Lourdes-Pyrénées** (66 nm, 24 min)
   - Piste : 9843 ft
   - Visibilité : 10 km ou plus, aucun plafond
   - Direction : sud-ouest

3. **LFBP - Pau Pyrénées** (79 nm, 26 min)
   - Piste : 8202 ft
   - Visibilité : 10 km ou plus, aucun plafond
   - Direction : ouest

4. **LFMP - Perpignan-Rivesaltes** (85 nm, 27 min)
   - Piste : 8202 ft
   - Visibilité : 10 km ou plus, aucun plafond
   - Direction : sud-est

5. **LFMU - Béziers Vias** (89 nm, 27 min)
   - Piste : 6562 ft
   - Visibilité : 10 km ou plus, aucun plafond
   - Direction : est

**Recommandation opérationnelle :**
- **LFMK (Carcassonne)** est le plus proche et le plus rapide à atteindre
- **LFBT (Tarbes-Lourdes)** a la piste la plus longue (9843 ft)
- Toutes les alternatives sont actuellement "above minima" avec une visibilité de 10 km ou plus

**Note :** Ces alternatives sont valides pour un atterrissage d'urgence. Vérifiez toujours les NOTAMs et la météo en temps réel avant de les utiliser.

### 15-fr-follow-up-fuel

> Combien de carburant pour ce vol ?

_Follow-up of 14-fr-follow-up-alternate._

_Note: Trip fuel from Madrid to Toulouse, or block fuel with Carcassonne as the alternate. The agent once kept the right total and invented the breakdown._


**Estimation carburant vol MAD-TLS (A320) :**

**Distance :** 289,5 nm (grand cercle)
**Temps de vol estimé :** 56 minutes

**Décomposition carburant (kg) :**
- Taxi : 200 kg
- Vol (trip) : 2 314 kg
- Contingence (5%) : 116 kg
- Alternate (Carcassonne LFMK) : 905 kg
- Réserve finale (30 min) : 1 250 kg
- **TOTAL BLOCK : 4 784 kg**

**Capacité réservoir A320 :** 18 700 kg
**Carburant disponible :** Oui (4 784 kg < 18 700 kg)

**CO2 estimé :** 7 311 kg

**Alternate sélectionné :** LFMK (Carcassonne)
- Distance : 48 nm
- Temps de vol : 22 min
- Piste : 6 726 ft

**Note :** Cette estimation utilise des hypothèses standards (cruise 450 kt TAS, 2 500 kg/h, pas de vent). Pour une estimation plus précise, il faudrait prendre en compte le vent prévu et les conditions de température.

### 16-fr-source-down

> Qui vole autour de Toulouse en ce moment ?

_Follow-up of 15-fr-follow-up-fuel._

_Note: OpenSky does not answer in the recording: the answer must say so. The agent once listed five aircraft that did not exist._


Je n'ai pas pu récupérer les données de trafic en temps réel autour de Toulouse en raison d'un problème de connexion (timeout).

**Données disponibles :**
- **Aéroport :** LFBO (Toulouse-Blagnac)
- **Coordonnées :** 43.629°N, 1.364°E
- **Altitude :** 499 ft
- **Pistes :** 2 pistes ouvertes
- **Piste la plus longue :** 11 483 ft

**Pour obtenir le trafic actuel :**
Essayez de relancer la requête dans quelques minutes, ou utilisez une autre source de données de trafic si disponible.

**Note :** Le service OpenSky peut être soumis à des limitations de débit (rate-limited) pour l'accès anonyme. Si vous rencontrez des erreurs de débit, attendez quelques minutes avant de réessayer.

### 17-iata-route

> TLS ORY 6am 25/12 A350

_Note: 40 % risk of fog at the departure airport, 800 ft ceiling at Orly on arrival. The agent once read the weather of LFQL (Lens) for TLS, and of LFOR (Chartres) for ORY._


Flight TLS-ORY 06:00 UTC 25 Dec A350:

**Departure (TLS/LFBO):**
- METAR 24 Dec 21:00Z: 09003KT, visibility 5000m, BR (mist), OVC002, temp/dew 07/07, Q1033
- Forecast risk: until 11:00 UTC visibility drops to 3000m with mist (right at minima), 40% chance of fog below minima until 10:00 UTC
- Verdict: above minima, but with risk of going below

**Destination (ORY/LFPO):**
- METAR 24 Dec 21:00Z: 25009KT, CAVOK, 09/08, Q1027
- Forecast at 06:55 UTC: visibility 10km+, ceiling 800ft
- Verdict: above minima

**Alternate (EBOS):**
- 149 nm north, 34 min flight time
- METAR 24 Dec 20:50Z: 25019KT, visibility 6000m, SCT003 BKN004 BKN006, 12/11, Q1022
- Forecast: visibility 8km, ceiling 1500ft
- Verdict: above minima

**Fuel:**
- Total block: 12,189 kg (within capacity)
- Trip: 5,306 kg, contingency: 265 kg, alternate: 3,318 kg, final reserve: 2,900 kg

**Summary:** Departure has a weather risk with possible fog below minima until 10:00 UTC. Destination and alternate are forecast above minima. Fuel is sufficient.

### 18-fr-flight

> Je dois aller de Bordeaux à Bruxelles demain matin à 7h en B737, c'est jouable ?

_Note: 30 % risk of fog (500 m) at Bordeaux until 10:00 UTC. The agent once passed LFBO, which is Toulouse, for Bordeaux._


Le vol Bordeaux (LFBD) vers Bruxelles (EBBR) demain matin à 07:00 UTC en B737 est **partiellement jouable** mais avec des réserves importantes :

**Départ LFBD (Bordeaux/Mérignac) :**
- Verdict : **at times below minima** (en dessous des minima à certains moments)
- Prévisions TAF :
  - Principale : visibilité 10 km, plafond 1000 ft → au-dessus des minima
  - Jusqu'à 12:00 UTC : visibilité 3000 m, plafond 300 ft, brume → au-dessus des minima
  - 30% de chance jusqu'à 10:00 UTC : visibilité 500 m, ciel couvert, brouillard → **en dessous des minima**
- Minima ILS CAT I : plafond 200 ft, visibilité 800 m

**Arrivée EBBR (Bruxelles) :**
- Verdict : **above minima** (au-dessus des minima)
- Prévisions TAF : visibilité 8000 m, plafond 1200-1700 ft → au-dessus des minima
- Minima ILS CAT I : plafond 200 ft, visibilité 800 m

**Carburant :**
- Consommation totale estimée : 5655 kg
- Capacité : suffisante
- Temps de vol : 73 minutes

**Aéroport de repli (alternate) :**
- EBBOS (Ostend-Bruges) : 63 nm à l'ouest, au-dessus des minima

**Conclusion :** Le vol est techniquement possible mais le départ de Bordeaux présente un risque de conditions en dessous des minima jusqu'à 10:00 UTC. Il serait prudent de vérifier les conditions réelles avant le décollage.

### 19-fr-follow-up-later

> Et si je pars deux heures plus tard ?

_Follow-up of 18-fr-flight._

_Note: Same flight at 09:00 UTC: the 30 % risk of fog lasts until 10:00._


Si vous partez à 09:00 UTC (deux heures plus tard), la situation s'améliore légèrement :

**Départ LFBD (Bordeaux/Mérignac) à 09:00 UTC :**
- Verdict : **at times below minima** (toujours avec des périodes en dessous des minima)
- Prévisions TAF :
  - Principale : visibilité 10 km, plafond 1000 ft → au-dessus des minima
  - Jusqu'à 12:00 UTC : visibilité 3000 m, plafond 300 ft, brume → au-dessus des minima
  - 30% de chance jusqu'à 10:00 UTC : visibilité 500 m, brouillard → **en dessous des minima**
- Le risque de brouillard persiste jusqu'à 10:00 UTC

**Arrivée EBBR (Bruxelles) à 10:13 UTC :**
- Verdict : **above minima** (au-dessus des minima)
- Prévisions TAF : visibilité 8000 m, plafond 1200-1700 ft → au-dessus des minima

**Aéroport de repli (alternate) :**
- LFQQ (Lille) : 56 nm à l'ouest, au-dessus des minima

**Carburant :**
- Consommation totale : 5614 kg (légèrement inférieur)
- Capacité : suffisante
- Temps de vol : 73 minutes

**Conclusion :** En partant à 09:00 UTC, vous évitez la période de brouillard la plus critique (jusqu'à 10:00 UTC), mais le verdict "at times below minima" persiste pour le départ. L'arrivée à Bruxelles reste favorable. C'est légèrement plus jouable qu'à 07:00 UTC, mais il faut surveiller les conditions réelles avant le décollage.

### 20-fr-follow-up-runway

> Quelle est la piste la plus longue là-bas ?

_Follow-up of 19-fr-follow-up-later._


À Bruxelles (EBBR), la piste la plus longue est :

**Piste 07L/25R :**
- Longueur : **11 936 pieds** (3 638 mètres)
- Largeur : 148 pieds
- Surface : ASP (asphalte)
- Éclairée : oui
- Orientation : 65° vrai

**Autres pistes :**
- 07R/25L : 10 535 pieds
- 01/19 : 9 800 pieds

La piste 07L/25R est donc la plus longue et conviendra pour un B737.
