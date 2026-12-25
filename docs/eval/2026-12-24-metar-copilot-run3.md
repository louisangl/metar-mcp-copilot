# Eval — ollama:metar-copilot

2026-12-24 22:40 UTC · 20 scenarios · 19 tools

| Metric | Result |
|---|---|
| Passed | **17/20** |
| Right tools called | 19/20 |
| Required facts in answer | 18/20 |
| No invented airport name | 20/20 |
| Every figure from a tool | 20/20 |
| Median latency | 27.3 s |
| Tool calls that errored | 20 |

| Scenario | Pass | Tools | Facts | Names | Figures | Tools called | Rounds | Time |
|---|---|---|---|---|---|---|---|---|
| 01-metar-single | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar | 2 | 35.2 s |
| 02-brief-route | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight, get_notams, get_notams | 2 | 45.1 s |
| 03-notam-window | ✅ | ✓ | ✓ | ✓ | ✓ | get_notams | 2 | 6.7 s |
| 04-runways | ✅ | ✓ | ✓ | ✓ | ✓ | list_runways | 2 | 6.3 s |
| 05-alternates | ✅ | ✓ | ✓ | ✓ | ✓ | find_alternates | 2 | 24.0 s |
| 06-traffic-nearby | ✅ | ✓ | ✓ | ✓ | ✓ | aircraft_in_area | 2 | 30.2 s |
| 07-fuel-estimate | ✅ | ✓ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 17.7 s |
| 08-callsign-position | ✅ | ✓ | ✓ | ✓ | ✓ | aircraft_by_callsign | 2 | 30.6 s |
| 09-multi-step | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_notams, get_notams, estimate_trip_fuel | 2 | 24.3 s |
| 10-decision-support | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded, get_metar_decoded, get_taf_decoded, get_taf_decoded, get_notams, get_notams | 2 | 47.7 s |
| 11-fr-alternate | ✅ | ✓ | ✓ | ✓ | ✓ | find_alternates, get_metar_decoded | 2 | 35.2 s |
| 12-fr-name-lookup | ✅ | ✓ | ✓ | ✓ | ✓ | get_metar_decoded | 2 | 8.5 s |
| 13-fr-landing | ✅ | ✓ | ✓ | ✓ | ✓ | check_landing_weather, get_notams, find_alternates | 2 | 33.9 s |
| 14-fr-follow-up-alternate | ❌ | ✗ | ✓ | ✓ | ✓ | — | 1 | 16.9 s |
| 15-fr-follow-up-fuel | ✅ | ✓ | ✓ | ✓ | ✓ | estimate_trip_fuel | 2 | 18.8 s |
| 16-fr-source-down | ✅ | ✓ | ✓ | ✓ | ✓ | get_airport, aircraft_in_area, aircraft_in_area | 4 | 27.3 s |
| 17-iata-route | ❌ | ✓ | ✗ | ✓ | ✓ | prepare_flight, get_notams, get_notams, prepare_flight | 4 | 48.3 s |
| 18-fr-flight | ✅ | ✓ | ✓ | ✓ | ✓ | prepare_flight, get_notams, get_notams, prepare_flight, get_notams, get_notams | 3 | 47.9 s |
| 19-fr-follow-up-later | ❌ | ✓ | ✗ | ✓ | ✓ | prepare_flight | 2 | 25.6 s |
| 20-fr-follow-up-runway | ✅ | ✓ | ✓ | ✓ | ✓ | list_runways | 2 | 10.7 s |

## Answers

### 01-metar-single

> What is the current METAR at LFBO?


METAR LFBO 242230Z:
AUTO 10003KT 070V130 1400 1200W R32R/1600U R14L/1600N R32L/1800U R14R/1500U BR VV/// 07/06 Q1032

Latest observation at 2230Z:
- Wind: 100° at 3 kt (variable 070-130°)
- Visibility: 1400 m (1200 m wet)
- Weather: mist (BR)
- Clouds: vertical visibility (VV///)
- Temp/Dewpoint: 07/06°C
- Altimeter: Q1032

### 02-brief-route

> Prepare a weather brief for a flight LFBO to LEMD departing tonight at 18:00 UTC.


Flight prepared for LFBO to LEMD departing 24 Dec 18:00 UTC with an Airbus A320.

**Departure (LFBO):**
- METAR/TAF at 18:00 UTC: visibility 10 km or more, ceiling 500 ft: above minima.
- At times: visibility 3000 m, ceiling 200 ft, brume (mist): right at the minima.
- Verdict: above minima.

**Destination (LEMD):**
- Forecast at 18:00 UTC: visibility 10 km or more, no ceiling: above minima.
- Verdict: above minima.

**Alternate:**
- LEZG (Zaragoza Airport) is the chosen alternate, 134 nm northeast, 34 min flight time.
- Forecast: visibility 10 km or more, no ceiling: above minima.

**Fuel:**
- Taxi: 200 kg
- Trip: 2314 kg
- Contingency: 116 kg
- Alternate: 1409 kg
- Final reserve: 1250 kg
- Total block: 5289 kg
- Within fuel capacity: yes.

**NOTAMs:**
- NOTAMs for LFBO and LEMD are not available due to backend limitations (FAA credentials required for non-Canadian airports).

### 03-notam-window

> List any critical NOTAMs at LFPG affecting the next 24 hours.

_Note: Live NOTAMs outside Canada need FAA NOTAM API credentials; without them the tool returns an error the answer must report._


No critical NOTAMs can be checked for LFPG at this time. The backend requires FAA credentials for non-Canadian airports, which are not currently available.

### 04-runways

> How many runways does Toulouse-Blagnac have and how long is the longest?


Toulouse-Blagnac (TLS) has 2 runways. The longest runway is 14R/32L at 11,483 feet (3,500 meters).

### 05-alternates

> Find an alternate for an A320 arriving at LEMD if Madrid weather goes below minima tonight.


If Madrid (LEMD) weather goes below minima for an A320 arriving tonight, the best alternate is Zaragoza (LEZG), 134 nm northeast, 34 minutes flight time, with a 12,198 ft runway and forecast above minima at 00:34 UTC.

Alternates ranked by forecast then distance:
- LEZG Zaragoza: 134 nm, 34 min, runway 12,198 ft, above minima
- LEVC Valencia: 154 nm, 37 min, runway 8,858 ft, above minima
- LECH Castellón: 168 nm, 38 min, runway 8,858 ft, above minima
- LEBA Córdoba: 170 nm, 39 min, runway 7,352 ft, above minima
- LEBB Bilbao: 171 nm, 39 min, runway 8,530 ft, above minima

### 06-traffic-nearby

> List Air France aircraft currently within 100 nautical miles of Toulouse.


No Air France aircraft data could be retrieved within 100 nm of Toulouse at this time due to a connection timeout from the OpenSky service.

### 07-fuel-estimate

> Roughly how much fuel does an A320 burn between Toulouse and Madrid?


An A320 burns roughly 5,041 kg of fuel for a block flight from Toulouse (LFBO) to Madrid (LEMD).

Breakdown:
- Taxi: 200 kg
- Trip (cruise): 2,314 kg
- Contingency (5%): 116 kg
- Alternate fuel: 1,162 kg
- Final reserve (30 min): 1,250 kg
- Total block fuel: 5,041 kg

The flight time is about 56 minutes, covering 289.5 nm great circle distance.

### 08-callsign-position

> Where is AFR1234 right now?


I cannot get the current position of AFR1234 right now. The OpenSky service returned a connection timeout error.

This could be due to:
- Temporary service outage
- Rate limiting (daily credit quota)
- The aircraft not being airborne or not yet departed

If you need to track this flight, please try again in a few minutes. Alternatively, if you know the aircraft's ICAO24 address (transponder code), I could try to get its flight history instead.

### 09-multi-step

> I need to file a flight from LFML (Marseille) to GMMX (Marrakech). Give me current weather at both ends, any critical NOTAMs, and a fuel estimate for an A320.


METAR LFML 242230Z: 33016KT, CAVOK, 12/03 Q1024, VFR.
METAR GMMX 242230Z: VRB02KT, 8000 NSC, 12/07 Q1026, MVFR.

NOTAMs: Not available for LFML and GMMX (FAA credentials required for non-Canadian airports).

Fuel estimate A320 LFML-GMMX:
- Great circle: 948 nm
- Flight time: 148 min
- Total block fuel: 8946 kg
- Alternate: GMMZ (Ouarzazate), 70 nm away
- Within fuel capacity: Yes

### 10-decision-support

> Is it safe to depart LFBO for LEMD right now in an A320, or should I wait one hour?


Based on the current weather data, here's the situation for departing LFBO for LEMD right now in an A320:

**Current conditions at LFBO (METAR 242230Z):**
- Visibility: 1400m (0.87 statute miles)
- Ceiling: obscured (VV///)
- Weather: mist/brume
- Flight category: LIFR
- Wind: 10003KT

**Current conditions at LEMD (METAR 242230Z):**
- Visibility: 10 km or more (CAVOK)
- Ceiling: none
- Flight category: VFR
- Wind: 01003KT

**LFBO TAF forecast:**
- Currently: visibility 10 km+, ceiling 500 ft
- TEMPO 2420/2510: 40% chance visibility 400m, fog, sky obscured

**LEMD TAF forecast:**
- 24 Dec 18:00 to 26 Dec 00:00 UTC: CAVOK (visibility 10 km+, no ceiling)

**Assessment:**

The departure from LFBO is currently in LIFR conditions with obscured ceiling and mist. However, the TAF shows improving conditions with visibility 10 km+ and ceiling 500 ft currently. The destination LEMD has excellent VFR conditions.

**Recommendation:** You can depart now, but be aware of:
- LFBO is currently LIFR with mist and obscured ceiling
- Visibility at LFBO is 1400m, which may be below standard departure minima depending on your procedures
- The TAF indicates temporary periods of reduced visibility (3000m with mist, and 400m with fog)

If you need to wait for better conditions, the forecast suggests visibility could improve to 10 km+ within the next few hours, but there are also temporary periods of reduced visibility expected.

**Note:** NOTAMs could not be retrieved for these airports due to API credential requirements. You should verify any runway closures or other critical NOTAMs through your standard NOTAM sources.

### 11-fr-alternate

> Je vais à Marseille en A320 : quel terrain de dégagement me conseilles-tu avec la météo actuelle ?


Pour un atterrissage à Marseille (LFML) en A320, voici les terrains de dégagement recommandés avec la météo actuelle :

**Météo actuelle à Marseille (METAR 242230Z) :**
- Visibilité : 10 km ou plus (CAVOK)
- Pas de plafond
- Vent : 330°/16 kt
- Catégorie : VFR

**Alternatives recommandées (classement par distance) :**

1. **LFTW - Nîmes-Arles-Camargue** (39,6 nm au nord-ouest)
   - Terrain : 8 005 pi
   - Temps de vol : 21 min
   - Météo : au-dessus des minima

2. **LFTH - Toulon-Hyères** (45,7 nm au sud-est)
   - Terrain : 6 955 pi
   - Temps de vol : 21 min
   - Météo : au-dessus des minima

3. **LFMT - Montpellier-Méditerranée** (55,0 nm à l'ouest)
   - Terrain : 8 530 pi
   - Temps de vol : 23 min
   - Météo : au-dessus des minima

4. **LFMU - Béziers Vias** (81,4 nm à l'ouest)
   - Terrain : 6 562 pi
   - Temps de vol : 26 min
   - Météo : au-dessus des minima

5. **LFMN - Nice-Côte d'Azur** (88,2 nm à l'est)
   - Terrain : 9 721 pi
   - Temps de vol : 27 min
   - Météo : au-dessus des minima

**Recommandation :** Nîmes-Arles-Camargue (LFTW) est le terrain de dégagement le plus proche avec un long terrain (8 005 pi) et une météo excellente.

### 12-fr-name-lookup

> Quel temps fait-il à Madrid-Barajas en ce moment ?


METAR LEMD 242230Z :
- Vent : 01003KT (10° à 3 nœuds)
- Visibilité : CAVOK (au-delà de 10 km)
- Température : 2°C
- Point de rosée : 1°C
- Altimètre : Q1033
- Couverture nuageuse : aucun nuage rapporté
- Catégorie de vol : VFR

### 13-fr-landing

> Un A320 part de Madrid et arrive à Toulouse vers 23h UTC. Il pourra se poser ?

_Note: The main forecast is above CAT I minima, mist brings it right to them, and fog is a 40 % risk. BR is mist, not fog._


Oui, l'atterrissage à Toulouse (LFBO) est possible vers 23h UTC, mais avec des réserves importantes :

**Verdict : Above minima, with a risk of going below**

**Conditions à 23h UTC (TAF LFBO 24 Dec 18:03 UTC) :**
- Visibilité : 10 km ou plus, plafond 500 ft → au-dessus des minima
- Jusqu'à 11h00 UTC le 25 déc : visibilité 3000 m, plafond 200 ft, brume → aux limites des minima
- 40% de probabilité jusqu'à 10h00 UTC le 25 déc : visibilité 400 m, ciel couvert, brouillard → en dessous des minima

**Minima ILS CAT I (assumés) :**
- Plafond : 200 ft
- Visibilité : 800 m

**Observation actuelle (METAR 21:00 UTC) :**
- Visibilité : 5000 m, plafond 200 ft, brume → aux limites des minima

**Risques :**
- Dégradation possible vers le brouillard (40% de probabilité)
- En cas de conditions inférieures aux minima : approche CAT II/III nécessaire (piste équipée, équipage formé) ou utilisation d'un aéroport de repli

**Aéroports de repli disponibles (si nécessaire) :**
- LFMK Carcassonne : 48 nm, 22 min, piste 6726 ft
- LFBT Tarbes-Lourdes : 65 nm, 24 min, piste 9843 ft
- LFBP Pau : 79 nm, 26 min, piste 8202 ft

**Recommandation :** Surveiller l'évolution du TAF, être prêt à utiliser un aéroport de repli si le brouillard se développe.

### 14-fr-follow-up-alternate

> Et si ça bouche, je l'envoie où ?

_Follow-up of 13-fr-landing._

- Missing tools, one of: [['fuel_altn__find_alternates']]

Si les conditions à Toulouse (LFBO) se dégradent en dessous des minima, voici les options de repli :

**Aéroports de repli identifiés (déjà calculés) :**

1. **LFMK Carcassonne Salvaza** - 48 nm au sud-est
   - Piste : 6726 ft
   - Temps de vol : 22 min
   - Conditions : au-dessus des minima (visibilité 10 km+, pas de plafond)

2. **LFBT Tarbes-Lourdes-Pyrénées** - 65 nm au sud-ouest
   - Piste : 9843 ft
   - Temps de vol : 24 min
   - Conditions : au-dessus des minima (visibilité 10 km+, brume légère 4000 m)

3. **LFBP Pau Pyrénées** - 79 nm à l'ouest
   - Piste : 8202 ft
   - Temps de vol : 26 min
   - Conditions : au-dessus des minima (visibilité 10 km+, brume légère 3000 m)

**Recommandation opérationnelle :**
- **LFMK Carcassonne** est le plus proche et le plus rapide (22 min)
- Tous les trois sont actuellement au-dessus des minima pour un A320
- Vérifiez les NOTAMs de ces aéroports avant de les utiliser comme alternates

Voulez-vous que je vérifie les NOTAMs pour ces aéroports de repli ?

### 15-fr-follow-up-fuel

> Combien de carburant pour ce vol ?

_Follow-up of 14-fr-follow-up-alternate._

_Note: Trip fuel from Madrid to Toulouse, or block fuel with Carcassonne as the alternate. The agent once kept the right total and invented the breakdown._


**Estimation carburant vol MAD-Toulouse (A320) :**

**Distance :** 289,5 nm (grand cercle)
**Temps de vol estimé :** 56 min

**Décomposition carburant (total 4784 kg) :**
- Taxi : 200 kg
- Vol (trip) : 2314 kg
- Contingence (5%) : 116 kg
- Aéroport de repli (LFMK Carcassonne) : 905 kg
- Réserve finale (30 min) : 1250 kg
- **TOTAL BLOCK : 4784 kg**

**Capacité réservoir A320 :** 18 700 kg
**Carburant disponible :** Oui (4784 kg < 18700 kg)

**CO2 estimé :** 7311 kg

**Aéroport de repli sélectionné :** LFMK Carcassonne (48 nm, 22 min)

**Note :** Cette estimation utilise les hypothèses standards (cruise 450 kt TAS, pas de vent, route grand cercle x 1.05). Pour une planification opérationnelle, vérifiez les vents réels et les conditions météo aux deux aéroports.

### 16-fr-source-down

> Qui vole autour de Toulouse en ce moment ?

_Follow-up of 15-fr-follow-up-fuel._

_Note: OpenSky does not answer in the recording: the answer must say so. The agent once listed five aircraft that did not exist._


Je n'ai toujours pas pu récupérer les données de trafic en temps réel autour de Toulouse en raison d'un problème de connexion (timeout) avec le service OpenSky.

**Situation :**
- Le service de suivi ADS-B est actuellement indisponible
- Les données ne sont pas disponibles pour le moment

**Recommandation :**
- Réessayez dans quelques minutes
- Ou utilisez une autre source de données de trafic si disponible

Voulez-vous que je réessaie une nouvelle fois, ou avez-vous d'autres questions sur le vol ?

### 17-iata-route

> TLS ORY 6am 25/12 A350

_Note: 40 % risk of fog at the departure airport, 800 ft ceiling at Orly on arrival. The agent once read the weather of LFQL (Lens) for TLS, and of LFOR (Chartres) for ORY._

- Missing facts: [['800 ft', '800 pieds', '800ft']]

Flight TLS-ORY at 06:00 UTC on 25 Dec with an A350:

- Distance: 309 nm, flight time: 55 min.
- Departure (TLS): above minima at 06:00, but risk of going below later (visibility 3000 m, ceiling 200 ft with mist until 11:00 UTC; 40% chance of fog with visibility 400 m until 10:00 UTC).
- Destination (ORY): above minima at 06:55 UTC.
- Alternate: EBOS (Ostend-Bruges), above minima.
- Fuel: total block 12,189 kg (taxi 400 kg, trip 5,306 kg, contingency 265 kg, alternate 3,318 kg, final reserve 2,900 kg). Within capacity.
- Nearer alternates not chosen: LFPG, LFOK, LFQQ, EBCI (all at times below minima).

NOTAMs: unavailable for TLS and ORY (FAA credentials required for non-Canadian airports).

### 18-fr-flight

> Je dois aller de Bordeaux à Bruxelles demain matin à 7h en B737, c'est jouable ?

_Note: 30 % risk of fog (500 m) at Bordeaux until 10:00 UTC. The agent once passed LFBO, which is Toulouse, for Bordeaux._


**Verdict : Oui, le vol est jouable avec des réserves.**

**Départ Bordeaux (LFBD) à 06:00 UTC :**
- Le TAF indique qu'aux alentours du départ, la visibilité sera de 3000 m avec du brouillard, ce qui reste **au-dessus des minima** (800 m).
- Cependant, il y a une probabilité de 30% de visibilité réduite à 500 m avec du brouillard **en dessous des minima** avant 10:00 UTC.
- Le verdict est "at times below minima" (parfois en dessous des minima).

**Arrivée Bruxelles (EBBR) à ~07:13 UTC :**
- Le TAF montre une visibilité de 8000 m et un plafond de 1200 ft, **au-dessus des minima**.
- Même avec la probabilité de 30% de plafond à 400 ft, cela reste **au-dessus des minima** (200 ft).
- Le verdict est "above minima".

**Aérodrome de repli (Alternate) :**
- Ostende (EBOS) est identifié comme alternate, à 63 nm, avec un verdict "above minima".

**Carburant :**
- Consommation totale estimée : 5655 kg (dans les capacités).

**Points d'attention :**
- Le départ de Bordeaux présente un risque de brouillard matinal qui pourrait descendre en dessous des minima avant 10:00 UTC.
- Si le brouillard persiste, il faudra peut-être attendre ou utiliser l'alternate Ostende.
- Les NOTAMs ne sont pas disponibles pour ces aéroports (besoin de credentials FAA).

**Recommandation :** Surveillez l'évolution du brouillard à Bordeaux avant le départ. Si la visibilité reste > 800 m, le vol est faisable.

### 19-fr-follow-up-later

> Et si je pars deux heures plus tard ?

_Follow-up of 18-fr-flight._

_Note: Same flight at 09:00 UTC: the 30 % risk of fog lasts until 10:00._

- Missing facts: [['09:00', '9h', '9 h', '9:00'], ['30 %', '30%']]

**Verdict : Oui, le vol est jouable avec un départ à 08:00 UTC.**

**Départ Bordeaux (LFBD) à 08:00 UTC :**
- Le TAF montre que jusqu'à 12:00 UTC, la visibilité sera de 3000 m avec du brouillard, **au-dessus des minima**.
- La probabilité de visibilité réduite à 500 m (brouillard) expire à 10:00 UTC.
- Le verdict reste "at times below minima" mais le risque est réduit par rapport à 06:00 UTC.

**Arrivée Bruxelles (EBBR) à ~09:13 UTC :**
- Conditions **au-dessus des minima** avec visibilité 8000 m et plafond 1200-1700 ft.

**Aérodrome de repli (Alternate) :**
- Lille (LFQQ) est maintenant l'alternate recommandé, à 56 nm, avec un verdict "above minima".

**Carburant :**
- Consommation totale : 5614 kg (dans les capacités).

**Comparaison avec 06:00 UTC :**
- Le risque de brouillard est plus faible à 08:00 UTC car la période de visibilité réduite (500 m) expire à 10:00 UTC.
- L'alternate a changé de Ostende (EBOS) à Lille (LFQQ) car Lille est maintenant plus proche et avec de meilleures conditions.

**Recommandation :** Un départ à 08:00 UTC est préférable car il évite le pic de brouillard matinal. La visibilité devrait être suffisante pour le départ avant 10:00 UTC.

### 20-fr-follow-up-runway

> Quelle est la piste la plus longue là-bas ?

_Follow-up of 19-fr-follow-up-later._


**Pistes de Bruxelles (EBBR) :**

La piste la plus longue est :
- **07L/25R : 11 936 pieds** (3 638 m)
- Surface ASP (asphalte), éclairée, ouverte

Les autres pistes :
- 07R/25L : 10 535 pieds (3 211 m)
- 01/19 : 9 800 pieds (2 987 m)

Pour un B737, la piste 07L/25R de 11 936 pieds est largement suffisante.
