---
title: "Guide d'apprentissage — metar-mcp-copilot"
subtitle: "Tout ce qu'il faut savoir pour itérer sur le projet"
author: "Louis Angleys"
date: "Mai 2026"
---

# Préambule

Ce guide est conçu pour vous donner toutes les bases nécessaires pour itérer sur le projet `metar-mcp-copilot` en autonomie. Il couvre **trois axes** :

1. **Le protocole MCP** — comment fonctionnent les serveurs et clients MCP, le SDK Python, et les patterns à connaître.
2. **L'aéronautique opérationnelle** — METAR, TAF, NOTAM, ADS-B, ICAO/IATA, planification de vol. Juste ce qu'il faut pour comprendre ce que vos outils renvoient et pourquoi les recruteurs vont apprécier.
3. **L'orchestration LLM** — comment Claude (ou GPT, ou Ollama) appelle vos outils MCP via du tool use, et comment LangGraph rend les agents prévisibles.

Lisez-le linéairement la première fois. Ensuite, revenez aux sections concernées quand vous bloquez sur un point précis.

\newpage

# Partie 1 — Model Context Protocol (MCP)

## 1.1. Pourquoi MCP existe

Avant MCP, chaque application LLM (Claude Desktop, ChatGPT plugins, Cursor, Cline, etc.) avait sa propre façon de connecter un modèle à des outils externes. Résultat : un développeur qui voulait exposer une base SQL à Claude **et** à GPT devait écrire deux intégrations différentes, chacune avec son propre protocole.

MCP est un protocole standardisé publié par Anthropic fin 2024, qui sépare clairement :

- **Le client MCP** — l'application hôte (Claude Desktop, votre orchestrateur, Cowork, Cursor...) qui veut donner des capacités au LLM
- **Le serveur MCP** — un processus que vous écrivez pour exposer **des outils, des données, ou des prompts** à n'importe quel client MCP

Le protocole est en JSON-RPC 2.0 sur n'importe quel transport (stdio, HTTP/SSE, WebSocket). En pratique, vous écrivez votre serveur une fois, et il fonctionne avec tous les clients MCP existants et futurs.

**Pour votre portfolio :** maîtriser MCP en mai 2026 est rare. La plupart des candidats juniors connaissent LangChain `Tool` ou OpenAI function calling, mais pas MCP. C'est un signal fort de veille technique.

## 1.2. Les trois primitives MCP

Un serveur MCP peut exposer trois types de capacités :

### Tools (outils)

Des fonctions que le LLM peut **appeler**, avec arguments typés. C'est l'équivalent du `function calling` d'OpenAI ou du `tool use` de Claude, mais standardisé.

Exemple dans `metar-mcp-copilot` :
- `get_metar(icao: str) -> str`
- `get_weather_brief(icao_codes: list[str]) -> dict`

C'est ce que vous utiliserez **dans 95 % des cas**.

### Resources (ressources)

Des données que le LLM peut **lire** (passivement, sans effet de bord). Identifiées par une URI.

Exemples typiques :
- `airport://LFBO` — la fiche de l'aéroport Toulouse-Blagnac
- `notam://LFPG/2026-05-22` — l'ensemble des NOTAMs sur Paris-CDG ce jour-là

L'idée : si la donnée est statique ou peu volatile, exposez-la comme ressource (le client peut alors la mettre en cache) plutôt qu'avec un tool. En pratique, beaucoup de serveurs MCP n'utilisent que des tools, c'est OK pour démarrer.

### Prompts

Des templates de prompts paramétrés que le serveur fournit au client. Utile pour standardiser des workflows (ex : `prompt://weather-brief?route=LFBO-LEMD`).

Pour notre projet, on en ajoutera 1 ou 2 dans la v0.3 pour montrer la maîtrise, mais ce n'est pas prioritaire.

## 1.3. Cycle de vie d'un serveur MCP

Quand un client MCP démarre un serveur (typiquement en stdio), il déroule cette séquence :

```
Client                              Serveur
  |                                    |
  |---- initialize(capabilities) ----> |
  |<--- initialize_result ------------ |
  |                                    |
  |---- tools/list ------------------> |
  |<--- list of {name, schema, desc} - |
  |                                    |
  |  (LLM réfléchit, choisit un tool)  |
  |                                    |
  |---- tools/call(name, args) ------> |
  |<--- result ----------------------- |
  |                                    |
  |  (boucle ReAct, autres tool calls) |
  |                                    |
```

Toute la complexité (JSON-RPC, framing, gestion d'erreur) est masquée par le SDK Python `mcp`. Vous écrivez du code Python normal avec des décorateurs.

## 1.4. Le SDK Python `mcp` — FastMCP

Anthropic publie le package PyPI `mcp` qui contient :

- `mcp.server.fastmcp.FastMCP` — un helper haut niveau, à la FastAPI, pour écrire des serveurs.
- `mcp.client.*` — pour écrire des clients ou des orchestrateurs.
- Des types Pydantic pour valider les inputs/outputs.

### Anatomie d'un serveur

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mon-serveur", instructions="Description visible par le LLM.")

@mcp.tool()
async def ma_fonction(arg1: str, arg2: int = 10) -> dict[str, str]:
    """Cette docstring sera lue par le LLM pour décider quand appeler ce tool.
    
    Soyez explicite ici — c'est votre interface avec le modèle.
    
    Args:
        arg1: Description de arg1.
        arg2: Description de arg2.
    
    Returns:
        Description du retour.
    """
    # Votre logique métier
    return {"answer": f"got {arg1}"}

if __name__ == "__main__":
    mcp.run()  # mode stdio par défaut
```

Trois choses à retenir :

1. **Les type hints sont obligatoires** — FastMCP les inspecte pour générer le JSON Schema que verra le LLM.
2. **La docstring est lue par le LLM** — écrivez-la comme si vous parliez à un collègue qui lit la doc en diagonale. Évitez le jargon, donnez des exemples concrets.
3. **`async` est optionnel mais recommandé** — la plupart des outils font des appels HTTP, donc autant être async-natif.

### Anatomie d'un client (votre orchestrateur)

```python
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

params = StdioServerParameters(
    command="python",
    args=["-m", "src.mcp_servers.metar_taf.server"],
)

async with stdio_client(params) as (read, write):
    async with ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        result = await session.call_tool(
            "get_metar",
            arguments={"icao": "LFBO"},
        )
        print(result.content)
```

C'est exactement ce que fait votre `orchestrator.py` — sauf qu'il connecte 5 serveurs en parallèle et passe la liste de tools à Claude.

## 1.5. Tester un serveur MCP

Trois méthodes, du plus rapide au plus complet :

### 1. Tests unitaires (le plus rapide, à privilégier)

Vous appelez vos fonctions outils directement, en mockant les API externes avec `pytest-httpx`. Voir `tests/test_metar_taf.py`. C'est ce qui tourne en CI.

### 2. MCP Inspector (visuel)

Anthropic fournit un outil de debug interactif :

```bash
npx @modelcontextprotocol/inspector python -m src.mcp_servers.metar_taf.server
```

Une UI web s'ouvre dans le navigateur, vous voyez la liste des tools, vous pouvez les appeler manuellement, et vous voyez le JSON-RPC qui passe.

### 3. Connecter Claude Desktop (test bout-en-bout)

Éditez `~/Library/Application Support/Claude/claude_desktop_config.json` :

```json
{
  "mcpServers": {
    "metar-taf": {
      "command": "python",
      "args": ["-m", "src.mcp_servers.metar_taf.server"],
      "cwd": "/chemin/absolu/vers/metar-mcp-copilot"
    }
  }
}
```

Redémarrez Claude Desktop, puis demandez : *"Quel est le METAR actuel à LFBO ?"* Vous devriez voir Claude appeler votre tool.

## 1.6. Pièges classiques MCP

1. **Oublier les type hints** — FastMCP refuse silencieusement les tools sans annotations. Mettez `from __future__ import annotations` en haut pour autoriser la syntaxe `list[str]` même en 3.10.
2. **Imprimer sur stdout** — en stdio mode, **stdout est réservé au JSON-RPC**. Tout `print()` cassera la connexion. Utilisez `logging` (qui écrit sur stderr par défaut).
3. **Ne pas gérer les exceptions** — si votre tool lève une exception, le client reçoit une erreur générique. Préférez retourner un dict `{"error": "..."}` avec un message clair, ou attrapez les exceptions HTTP et reformulez.
4. **Tools trop fins ou trop gros** — un bon tool fait *une* chose claire. Trop fin : `get_metar_raw` + `parse_metar` + `format_metar` (le LLM doit chaîner 3 appels). Trop gros : `prepare_flight` qui prend 30 paramètres. Cherchez la granularité d'un endpoint REST.
5. **Documentation lacunaire** — la docstring est votre seul canal de communication avec le LLM. Indiquez les unités, les formats acceptés, les bornes.

\newpage

# Partie 2 — L'aéronautique opérationnelle

## 2.1. Codes ICAO et IATA

Toute communication aéronautique repose sur les **identifiants d'aéroports** :

- **ICAO** — 4 lettres, alphanumérique. Couvre tous les aérodromes du monde. Utilisé par l'aviation civile internationale, le contrôle aérien, les compagnies pour la communication technique. **Notre projet utilise ICAO partout.**
- **IATA** — 3 lettres, principalement les aéroports commerciaux. Utilisé pour les billets, les bagages, le public.

Exemples :

| Ville | ICAO | IATA |
|-------|------|------|
| Toulouse-Blagnac | LFBO | TLS |
| Paris CDG | LFPG | CDG |
| Madrid Barajas | LEMD | MAD |
| Londres Heathrow | EGLL | LHR |
| New York JFK | KJFK | JFK |

Convention ICAO : la première lettre indique la **région du monde**, la deuxième le **pays**.

- `L` = Europe du Sud + Afrique du Nord. `LF` = France. `LE` = Espagne. `LP` = Portugal. `LI` = Italie.
- `E` = Europe du Nord + UK. `EG` = UK. `ED` = Allemagne. `EH` = Pays-Bas.
- `K` = continental US. `KJ` = New York region.
- `C` = Canada. `Y` = Australie.
- `G` = Afrique de l'Ouest. `GM` = Maroc. `GMMX` = Marrakech.

Référence officielle : **ICAO Doc 7910** (Location Indicators), mise à jour trimestrielle.

## 2.2. METAR — la photographie météo

Un **METAR** (Meteorological Aerodrome Report) est une observation météo codée publiée typiquement toutes les 30 minutes par un aéroport. Format normalisé par l'OACI dans l'**Annexe 3** et l'**OMM** (Organisation Météorologique Mondiale).

### Exemple commenté

```
LFBO 221200Z 32008KT 9999 FEW046 BKN200 18/06 Q1023 NOSIG
```

Décortiquons groupe par groupe :

| Groupe | Sens |
|--------|------|
| `LFBO` | Aéroport de Toulouse-Blagnac (ICAO) |
| `221200Z` | Émis le 22 du mois à 12:00 UTC (Z = Zulu = UTC) |
| `32008KT` | Vent du 320° (NW), 8 nœuds |
| `9999` | Visibilité 10 km ou plus (4 chiffres = mètres ; `CAVOK` si parfait) |
| `FEW046` | Few clouds (1-2/8) à 4 600 ft |
| `BKN200` | Broken (5-7/8) à 20 000 ft |
| `18/06` | Température 18°C, point de rosée 6°C |
| `Q1023` | QNH (calage altimétrique) 1023 hPa |
| `NOSIG` | Pas de changement significatif prévu dans les 2h |

### Champs additionnels possibles

- **Vent variable** : `VRB05KT` (vent calme et variable à 5 kt) ou `27015G25KT 240V300` (vent ouest variable entre 240 et 300, 15 nœuds avec rafales à 25).
- **Visibilité directionnelle** : `4000NE 8000` (4 km au NE, 8 km ailleurs).
- **Phénomènes** :
  - `RA` pluie, `SN` neige, `FG` brouillard, `BR` brume, `TS` orage, `GR` grêle, `DZ` bruine
  - Préfixes : `-` léger, `+` fort, `VC` à proximité
  - Exemples : `+TSRA` orage fort avec pluie, `-SN` neige légère, `VCFG` brouillard à proximité
- **Couverture nuageuse** : `SKC` (clear), `FEW` (1-2/8), `SCT` (3-4/8), `BKN` (5-7/8), `OVC` (8/8). Suivi de l'altitude en centaines de pieds (`BKN015` = base broken à 1500 ft).
- **Types nuages** : `CB` cumulonimbus (orage), `TCU` towering cumulus (instabilité).
- **CAVOK** : raccourci pour "ceiling and visibility OK" — visibilité ≥ 10 km, pas de nuages bas, pas de phénomène significatif. Plus court qu'à écrire `9999 NSC NSW`.
- **Trend** : prévision courte derrière le METAR. `NOSIG`, ou `BECMG`/`TEMPO` suivi d'une variation.

### Pourquoi c'est important pour un dispatcher

- Le **vent** détermine la piste en service (face au vent dans la mesure du possible).
- La **visibilité + plafond** détermine si l'aéroport est utilisable selon les minima.
- Le **QNH** est nécessaire pour le calage des altimètres.
- Les **phénomènes** (orage, neige, givrage) déterminent les actions du sol (dégivrage, déroutement, retard).

### Sources de données

- **aviationweather.gov** (NOAA) — couverture mondiale, gratuit, sans clé. C'est ce que `metar-taf` utilise.
- **AVWX API** — service tiers, joli format JSON, free tier limité.
- **METAR-TAF.com** — bonne interface web pour vérification manuelle.

## 2.3. TAF — la prévision météo

Un **TAF** (Terminal Aerodrome Forecast) est une prévision codée pour un aérodrome, valable typiquement 24-30h, publiée 4 fois par jour (00, 06, 12, 18 UTC).

### Exemple

```
TAF LFBO 221100Z 2212/2318 32010KT 9999 FEW040 
   BECMG 2218/2220 28005KT 
   TEMPO 2300/2306 BKN015 -RA 
   PROB30 TEMPO 2303/2306 BKN008 +TSRA
```

Lecture :

- `TAF LFBO 221100Z` — émis le 22 à 11:00 UTC
- `2212/2318` — valable du 22 à 12:00 UTC au 23 à 18:00 UTC (30h)
- Conditions principales : vent 320°/10kt, visibilité 10 km+, peu de nuages à 4 000 ft
- `BECMG 2218/2220` — *becoming* : transition entre 18 et 20 UTC le 22 vers vent 280°/5kt
- `TEMPO 2300/2306` — *temporary* : occurrence temporaire entre 00 et 06 UTC le 23 : broken à 1500ft avec pluie légère
- `PROB30 TEMPO 2303/2306` — 30% de probabilité d'orage fort avec broken à 800ft entre 03 et 06 UTC

### Indicateurs de variation

| Code | Sens |
|------|------|
| `BECMG` | Changement progressif et durable (entre les 2 heures indiquées) |
| `TEMPO` | Variation temporaire (< 1h, et < 50% du temps) |
| `PROB30` / `PROB40` | Probabilité (30% ou 40%) de la variation qui suit |
| `FM` | *From* — changement brutal à l'heure indiquée |

### Utilité

Le TAF est la base de la **décision d'emport carburant** (fuel) : on choisit son alternate en fonction de la météo prévue à l'arrivée. Si le TAF montre des conditions instables, on prend un alternate plus loin (donc plus de fuel).

## 2.4. NOTAM — les notices opérationnelles

Un **NOTAM** (Notice to Airmen) est une notice publiée par les autorités d'aviation pour signaler un changement temporaire affectant les opérations : piste fermée, balise inopérante, restriction d'espace aérien, présence d'un drone, etc.

### Format d'un NOTAM

NOTAM ICAO standard, format Q-code :

```
A1234/26 NOTAMN
Q) LFRR/QMRLC/IV/NBO/A/000/999/4338N00126E005
A) LFBO B) 2605221200 C) 2605221800
E) RWY 14R/32L CLOSED DUE WIP
F) GND G) UNL
```

Décodage :

- `A1234/26` — identifiant unique (série A, numéro 1234, année 2026)
- `NOTAMN` — *New*, *Replace* (`NOTAMR`), ou *Cancel* (`NOTAMC`)
- `Q)` — ligne Q codée :
  - `LFRR` — FIR (Flight Information Region) concernée
  - `QMRLC` — Q-code de 4 lettres décrivant la **nature** du NOTAM
- `A)` — aérodrome(s) concernés (`LFBO`)
- `B)` — début de validité (`AAMMJJHHMM`)
- `C)` — fin de validité (`AAMMJJHHMM` ou `PERM`)
- `E)` — description en clair
- `F)/G)` — limites verticales (sol à illimité ici)

### Le Q-code

Les 4 lettres du Q-code sont structurées :

- **Lettres 1-2** : sujet (objet concerné). `MR` = Movement and Landing area: Runway. `OB` = Obstacle. `FA` = Facilities and Services: Aerodrome.
- **Lettres 3-4** : condition. `LC` = Limitations: Closed. `AS` = Activity: Serviceable. `MT` = Maintenance.

Quelques Q-codes utiles :

| Q-code | Sens |
|--------|------|
| `QMRLC` | Runway closed |
| `QMRLT` | Runway threshold displaced |
| `QFALC` | Aerodrome closed |
| `QOBCE` | Obstacle erected (e.g., new crane) |
| `QICAS` | Approach lighting system serviceable |
| `QPILC` | Aeronautical information / NOTAM List Cancel |

Référence complète : **ICAO Doc 8126** (Aeronautical Information Services Manual), Appendix 2.

### Sources

- **FAA NOTAM Search** : https://notams.aim.faa.gov/notamSearch/ — US et international, sans clé.
- **EUROCONTROL NM B2B** : Europe, free tier, registration requise.
- **DGAC SIA France** : https://www.sia.aviation-civile.gouv.fr/ — interface web France.

## 2.5. ADS-B / Mode-S et OpenSky

**Mode-S** est un protocole de transpondeur radar embarqué dans les avions civils depuis les années 90. Il permet d'identifier l'avion par son adresse ICAO 24-bit unique.

**ADS-B** (*Automatic Dependent Surveillance—Broadcast*) ajoute la position GPS, l'altitude barométrique, la vitesse, et le cap, diffusés en continu sur 1090 MHz. Tout avion de transport en moderne en émet, obligatoirement depuis 2020 dans la plupart des espaces.

**OpenSky Network** est un projet académique qui agrège les données ADS-B reçues par des dizaines de milliers de récepteurs amateurs partout dans le monde. L'API est gratuite, légère (REST + JSON), et idéale pour le portfolio.

### Endpoints clés

| Endpoint | Usage |
|----------|-------|
| `GET /api/states/all` | Tous les avions actuellement en l'air |
| `GET /api/states/all?lamin=...&lomin=...&lamax=...&lomax=...` | Avions dans une bbox |
| `GET /api/states/all?icao24=...` | Un avion par son ICAO24 |
| `GET /api/flights/aircraft?icao24=...&begin=...&end=...` | Historique des vols d'un avion |

### Format d'un *state vector*

Un état renvoyé par OpenSky :

```python
[
  "icao24",            # adresse ICAO 24-bit hex (ex: "39c1f4")
  "callsign",          # callsign 8 chars (ex: "AFR1234 ")
  "origin_country",    # pays d'enregistrement
  "time_position",     # epoch de la dernière position
  "last_contact",      # epoch du dernier message reçu
  "longitude",         # WGS84 deg
  "latitude",          # WGS84 deg
  "baro_altitude",     # mètres (barométrique, attention pas QNH)
  "on_ground",         # bool
  "velocity",          # m/s (à convertir en kt: × 1.94384)
  "true_track",        # cap vrai en deg
  "vertical_rate",     # m/s (positif = monte)
  "sensors",           # liste capteurs ayant capté
  "geo_altitude",      # mètres (GPS)
  "squawk",            # code transpondeur ATC 4 chiffres octal
  "spi",               # bool (special purpose indicator)
  "position_source",   # 0=ADS-B, 1=ASTERIX, 2=MLAT, 3=FLARM
]
```

### Conversions utiles

- 1 nm = 1852 m
- 1 kt (knot) = 1 nm/h = 0,5144 m/s
- 1 ft = 0,3048 m
- Mètres → pieds : multiplier par 3,281
- m/s → kt : multiplier par 1,94384

## 2.6. Phases de vol et planification

Pour comprendre les questions qu'un dispatcher se pose :

1. **Avant départ (preflight)** — météo, NOTAMs, fuel, alternate, MEL (Minimum Equipment List)
2. **Départ (departure)** — clearance, taxi, takeoff briefing
3. **Montée (climb)** — atteindre le niveau de croisière
4. **Croisière (cruise)** — efficacité fuel, route optimization, suivi météo
5. **Descente / approche (descent/approach)** — choix de la procédure d'approche
6. **Atterrissage (landing)** — piste en service, conditions
7. **Roulage (taxi-in)** — porte d'arrivée

### Alternate

Aérodrome de **déroutement** prévu si on ne peut pas atterrir à destination. Critères pour qu'un alternate soit utilisable :

- Météo prévue (TAF) compatible avec les minima de catégorie
- Piste suffisamment longue pour le type d'avion
- Ouvert aux heures d'arrivée envisagées
- À une distance compatible avec le fuel d'alternate emporté

Pour un A320 typique en Europe, on prend souvent un alternate à 100-300 nm. Pour de l'ETOPS (long courrier biréacteur), c'est bien plus complexe.

### Fuel

Un calcul de fuel ICAO basique :

```
Trip fuel       = grand cercle × cruise burn × (1 + facteur vent)
Contingency     = 5% du trip fuel
Alternate fuel  = vol de destination → alternate
Final reserve   = 30 minutes à holding speed (généralement 1500-2000 kg pour A320)
Taxi fuel       = ~150-300 kg
─────────────────────────────────────────────────────────────
Total minimum fuel = somme
```

`fuel-altn` MCP server implémente ça en simplifié — pas de niveau opérationnel, juste pédagogique.

\newpage

# Partie 3 — Orchestration LLM (agent ReAct + Claude)

## 3.1. Tool use chez Claude

L'API Anthropic Messages supporte le **tool use** : vous passez une liste de tools dans la requête, Claude décide d'en appeler un ou plusieurs, vous exécutez, vous rendez le résultat, Claude continue.

Schéma simplifié d'un appel :

```python
from anthropic import Anthropic

client = Anthropic()

tools = [
    {
        "name": "get_metar",
        "description": "Get current METAR for an ICAO airport.",
        "input_schema": {
            "type": "object",
            "properties": {
                "icao": {"type": "string", "description": "4-letter ICAO code"},
            },
            "required": ["icao"],
        },
    },
]

response = client.messages.create(
    model="claude-sonnet-4-5",
    max_tokens=1024,
    tools=tools,
    messages=[{"role": "user", "content": "Quel est le METAR à LFBO?"}],
)

if response.stop_reason == "tool_use":
    for block in response.content:
        if block.type == "tool_use":
            result = call_my_tool(block.name, block.input)
            # rendre le résultat à Claude...
```

Dans `metar-mcp-copilot`, votre orchestrateur fait ça mais à partir du **schema dérivé automatiquement** des serveurs MCP — pas besoin d'écrire les schémas à la main.

## 3.2. Pattern ReAct

**ReAct** = *Reasoning + Acting*. Pattern publié en 2022 (Yao et al.) qui combine :

- Une étape de **raisonnement** : le LLM écrit ce qu'il pense de la question, et ce qu'il décide de faire.
- Une étape d'**action** : il appelle un outil.
- Une étape d'**observation** : il reçoit le résultat.
- Loop jusqu'à réponse finale.

En tool use moderne (Claude, GPT-4o), le raisonnement et l'action sont fusionnés : le modèle "pense" dans son scratchpad interne, puis émet un `tool_use` block. Vous n'avez pas besoin d'imposer le pattern explicitement.

**Quand le pattern aide :**

- **Décomposition** : "Compare A et B" → le modèle appelle d'abord les outils pour A, puis pour B, puis synthétise.
- **Récupération d'erreur** : si un tool renvoie une erreur, le modèle peut décider de réessayer avec d'autres arguments.
- **Confiance ajustée** : le modèle annonce ses incertitudes dans le raisonnement, ce qui aide à debug.

## 3.3. LangGraph en 5 minutes

LangGraph est une lib (Anthropic n'a pas le sien officiel, donc on prend LangChain) pour construire des **graphes de raisonnement** avec des nœuds = fonctions Python et des arêtes conditionnelles.

L'intérêt vs un simple `while True:` :

- **Persistance** : un état de session peut être sauvegardé entre appels (pratique pour les conversations multi-tour).
- **Streaming** : on peut streamer chaque étape à l'UI au lieu d'attendre la fin.
- **Visualisation** : on peut rendre le graphe en image pour debug ou pour le README.
- **Checkpointing** : redémarrer un agent au milieu après crash.

Squelette typique d'un graphe ReAct :

```python
from langgraph.graph import StateGraph, END
from typing import TypedDict

class AgentState(TypedDict):
    messages: list
    iteration: int

def llm_node(state: AgentState):
    # Appelle Claude avec state["messages"], retourne la réponse
    ...

def tool_node(state: AgentState):
    # Exécute les tool_use blocks de la dernière réponse
    ...

def should_continue(state: AgentState) -> str:
    last = state["messages"][-1]
    if last.stop_reason == "tool_use" and state["iteration"] < 10:
        return "tools"
    return END

g = StateGraph(AgentState)
g.add_node("llm", llm_node)
g.add_node("tools", tool_node)
g.set_entry_point("llm")
g.add_conditional_edges("llm", should_continue, {"tools": "tools", END: END})
g.add_edge("tools", "llm")

agent = g.compile()
```

Pour la v0.1 du portfolio, vous n'êtes pas obligé d'utiliser LangGraph — un simple `while` peut suffire. Pour la v0.2, LangGraph apporte une vraie valeur (et le badge "LangGraph" sur le README est apprécié).

## 3.4. Observabilité — Langfuse

Quand un agent fait 3-5 appels d'outils par requête, vous avez vite besoin de voir *qui a appelé quoi avec quels arguments et combien ça a coûté*. **Langfuse** est l'outil open source standard pour ça en 2026.

Free tier : illimité en self-hosted, ou 50k traces / mois en cloud.

Setup minimal :

```python
from langfuse import Langfuse
langfuse = Langfuse()

with langfuse.trace(name="dispatch-query", user_id="louis") as trace:
    answer = await agent.ask("Get METAR LFBO")
    trace.update(output=answer)
```

Vous publiez une démo sur Langfuse Cloud avec un compte gratuit, vous mettez le lien dans le README, **les recruteurs cliquent**. C'est un signal de maturité ops.

\newpage

# Partie 4 — Stack et bonnes pratiques

## 4.1. Pourquoi `httpx` plutôt que `requests`

`httpx` est l'équivalent moderne de `requests`, avec en plus :

- **Async natif** (`AsyncClient`). Indispensable pour les serveurs MCP qui doivent traiter des requêtes en parallèle.
- **HTTP/2** par défaut.
- **API identique** à `requests` pour le mode synchrone — pas de re-formation.
- **Testabilité** : `pytest-httpx` permet de mocker les appels sans changer le code de prod.

Pattern recommandé pour un client async :

```python
import httpx

async with httpx.AsyncClient(timeout=10.0) as client:
    r = await client.get(url, params=params)
    r.raise_for_status()
    data = r.json()
```

L'`async with` ferme proprement le pool de connexions à la sortie.

## 4.2. Pydantic pour la validation

Quand un outil renvoie un dict complexe (METAR décodé, NOTAM parsé...), il est tentant de manipuler des `dict[str, Any]`. Mais ça devient vite illisible.

Avec Pydantic v2, vous définissez :

```python
from pydantic import BaseModel
from datetime import datetime

class MetarObservation(BaseModel):
    icao_id: str
    obs_time: datetime
    temp_c: float
    dewpoint_c: float
    wind_dir_deg: int | None
    wind_speed_kt: int
    altim_hpa: int
    raw: str
```

Et FastMCP serialise automatiquement le modèle en JSON pour le retour vers le client. Vous gagnez en autocomplétion IDE, en lisibilité, et en validation.

## 4.3. Tests async avec pytest

Trois additions à connaître :

```bash
pip install pytest pytest-asyncio pytest-httpx
```

Dans `pyproject.toml`, sous `[tool.pytest.ini_options]`, ajoutez :

```toml
asyncio_mode = "auto"
```

→ vos fonctions `async def test_...` deviennent automatiquement awaitable. Pas besoin du décorateur `@pytest.mark.asyncio`.

`pytest-httpx` intercepte les requêtes httpx :

```python
async def test_get_metar(httpx_mock):
    httpx_mock.add_response(
        url="https://aviationweather.gov/api/data/metar?ids=LFBO&format=raw&hours=2",
        text="LFBO 221200Z 32008KT...",
    )
    result = await get_metar("LFBO")
    assert "LFBO" in result
```

Aucun appel réseau réel, déterministe, rapide.

## 4.4. Logging vs print

En MCP stdio, `print()` casse le protocole. Utilisez `logging` qui écrit sur **stderr** par défaut :

```python
import logging
logger = logging.getLogger("mcp.metar-taf")

logger.info("get_metar icao=%s hours=%s", icao, hours)
logger.warning("fallback to cache: %s", reason)
logger.error("upstream %s failed: %s", url, exc)
```

Format conseillé en production :

```python
logging.basicConfig(
    level="INFO",
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
```

Pour de la prod réelle, passez à `structlog` ou à un setup JSON (ELK / Loki).

## 4.5. Docker — patterns MCP

Trois choix :

1. **Un container par serveur MCP** (notre `docker-compose.yml`). Avantage : isolation, restart indépendant. Inconvénient : 5-10x plus de RAM.
2. **Un container monolithique** qui lance tous les serveurs via un superviseur (e.g., `s6-overlay`). Avantage : léger. Inconvénient : moins propre.
3. **Pas de Docker en local, Docker uniquement en CI/prod**. C'est ce que la plupart des contributeurs MCP font.

Pour ce projet, on garde le `docker-compose.yml` car il est lisible et fait bonne impression dans le README. Mais en dev, lancez les serveurs directement avec `python -m`.

## 4.6. CI GitHub Actions

Le fichier `.github/workflows/ci.yml` est déjà créé. Il fait :

1. Checkout
2. Setup Python 3.11 et 3.12
3. `pip install -e ".[dev]"`
4. `ruff check` — linting
5. `mypy src` — type checking
6. `pytest -v` — tests

Une fois le repo poussé sur GitHub, vous verrez le badge vert/rouge directement sur la page d'accueil. Petit détail qui dit "ce repo n'est pas mort".

\newpage

# Partie 5 — Ce qu'il faut savoir avant un entretien

Si un recruteur vous parle de ce projet, voici les angles à anticiper :

## 5.1. Questions techniques probables

> **"Qu'est-ce que MCP exactement ? Pourquoi pas LangChain Tool ?"**

LangChain `Tool` est lié à LangChain. Pour exposer le même outil à 3 frameworks différents, vous écrivez 3 wrappers. MCP est un standard protocolaire (JSON-RPC) indépendant du framework. Votre serveur MCP fonctionne avec Claude Desktop, Cursor, Cline, Cowork, et même les agents que vous écrivez vous-même, sans modification.

> **"Pourquoi stdio plutôt que HTTP ?"**

Pour un serveur local (sur la machine du dev ou de l'utilisateur final), stdio est plus simple : pas de port à allouer, pas d'authentification, pas de TLS. C'est aussi plus rapide (pas de stack TCP). HTTP/SSE devient pertinent quand vous voulez exposer un serveur sur le réseau ou en mode multi-tenant.

> **"Comment vous testez un agent qui appelle un LLM ?"**

Trois niveaux :
- **Niveau outil** : mocking httpx, test unitaire de chaque fonction outil (déterministe).
- **Niveau intégration** : vrai LLM, mais sur un jeu fixe de questions (notre `scenarios.json`). On vérifie les *outils appelés*, pas le wording de la réponse.
- **Niveau eval** : un LLM-judge note la qualité de la réponse vs une référence. Plus cher mais utile pour détecter les régressions à grande échelle.

> **"Quel est le coût de tourner cet agent ?"**

Pour un Claude Sonnet 4.5 avec ~5 tools appelés par requête : ~$0.05-0.15 par dispatch query, en fonction de la complexité. Pour faire moins cher, on peut router les questions simples vers Haiku ($0.005 par requête).

## 5.2. Questions aéronautiques probables

> **"Que signifie CAVOK ?"**

*Ceiling And Visibility OK*. Visibilité ≥ 10 km, pas de nuages bas (< 5000 ft ou < MSA), pas de phénomène météo significatif. C'est un raccourci pour dire "tout va bien" sans énumérer.

> **"Comment choisit-on un alternate ?"**

Quatre critères principaux :
1. Météo prévue (TAF) à l'heure d'arrivée compatible avec les minima.
2. Piste suffisante (longueur, RWY/surface) pour le type d'avion.
3. Aéroport ouvert (heures d'ouverture, NOTAM).
4. Distance compatible avec le fuel alternate emporté.

> **"Différence METAR / METAR AUTO / SPECI ?"**

- **METAR** : observation régulière (toutes les 30 min ou 1h selon aérodrome).
- **METAR AUTO** : même que METAR mais généré automatiquement par un AWOS (station sans observateur humain). Moins de détails phénoménologiques.
- **SPECI** : observation spéciale émise hors cycle quand un changement significatif intervient (variation de vent, visibilité, plafond, phénomène nouveau).

> **"Qu'est-ce qu'un Q-code dans un NOTAM ?"**

Code de 4 lettres qui décrit la nature du NOTAM. Lettres 1-2 = sujet (`MR` = runway, `OB` = obstacle...), lettres 3-4 = condition (`LC` = closed, `MT` = maintenance...). Permet de filtrer / catégoriser un NOTAM sans lire le texte libre.

\newpage

# Partie 6 — Ressources pour aller plus loin

## 6.1. MCP

- **Documentation officielle MCP** : https://modelcontextprotocol.io/
- **SDK Python** : https://github.com/modelcontextprotocol/python-sdk
- **Serveurs officiels (référence)** : https://github.com/modelcontextprotocol/servers
- **Spec JSON-RPC** : https://www.jsonrpc.org/specification
- **MCP Inspector** : https://github.com/modelcontextprotocol/inspector

## 6.2. Anthropic & Claude

- **Doc Anthropic Messages API** : https://docs.claude.com/en/api/messages
- **Tool use guide** : https://docs.claude.com/en/docs/tool-use
- **Anthropic Cookbook** : https://github.com/anthropics/anthropic-cookbook

## 6.3. LangGraph & agents

- **LangGraph docs** : https://langchain-ai.github.io/langgraph/
- **ReAct paper** (Yao et al., 2022) : https://arxiv.org/abs/2210.03629
- **Reflexion paper** (Shinn et al., 2023) : https://arxiv.org/abs/2303.11366
- **Langfuse** : https://langfuse.com/docs

## 6.4. Aéronautique

- **WMO METAR/TAF reference** : OMM No. 306 (Manual on Codes)
- **ICAO Annex 3** (Meteorological Service for International Air Navigation)
- **ICAO Doc 7910** (Location Indicators — codes ICAO)
- **ICAO Doc 8126** (AIS Manual — NOTAMs et Q-codes)
- **EUROCONTROL Aeronautical Information Services**
- **FAA Aeronautical Information Manual (AIM)** — http://www.faa.gov/air_traffic/publications/atpubs/aim_html/
- **ENAC OpenCourseWare** — cours en ligne, plusieurs sur Operations
- **SkyVector** — planification VFR, lecture METAR en ligne

## 6.5. APIs

- **aviationweather.gov API** : https://aviationweather.gov/data/api/
- **OpenSky Network** : https://openskynetwork.github.io/opensky-api/rest.html
- **OurAirports data** : https://ourairports.com/data/
- **FAA NOTAM Search** : https://notams.aim.faa.gov/notamSearch/

## 6.6. Inspiration pour le portfolio

- **Repos exemples MCP** : `github.com/modelcontextprotocol/servers` (officiels)
- **Articles** :
  - "Building MCP servers in production" — blog Anthropic
  - "How to evaluate LLM agents" — Hamel Husain
- **Aviation + ML communautés** :
  - r/aviation
  - Aerospace AI Discord
  - Airbus Data Science blog
  - Lufthansa Industry Solutions tech blog

\newpage

# Partie 7 — Roadmap d'apprentissage suggérée

Sur 4 semaines avec 5-10h/semaine :

## Semaine 1 — MCP et premier serveur

- [ ] Lire la doc MCP (1h)
- [ ] Faire tourner l'exemple officiel `weather` du repo MCP servers (1h)
- [ ] Lire `src/mcp_servers/metar_taf/server.py` ligne par ligne (1h)
- [ ] Modifier : ajouter un paramètre `decode: bool = False` à `get_metar` (1h)
- [ ] Lancer MCP Inspector et tester vos tools manuellement (1h)
- [ ] Lancer la suite de tests `pytest tests/` et comprendre chaque test (1h)

## Semaine 2 — Aéronautique

- [ ] Lire la partie 2 de ce guide (1h)
- [ ] Décoder à la main 5 METARs réels trouvés sur aviationweather.gov (1h)
- [ ] Décoder à la main 3 TAFs (45min)
- [ ] Comprendre un Q-code de NOTAM et trouver 5 NOTAMs réels en cours (45min)
- [ ] Implémenter le serveur `notam` (FAA backend, version basique) (3-4h)

## Semaine 3 — Agent et orchestration

- [ ] Lire la doc Anthropic tool use (1h)
- [ ] Lire un tutorial LangGraph (1h)
- [ ] Implémenter `orchestrator.ask` avec une boucle simple (3h)
- [ ] Lancer 5 des 10 scénarios et voir où ça casse (2h)
- [ ] Intégrer Langfuse pour visualiser les traces (1h)

## Semaine 4 — Industrialisation et visibilité

- [ ] Implémenter le serveur `airport-data` (download CSV + parsing) (3h)
- [ ] Polish du README + GIF de démo (2h)
- [ ] Push sur GitHub, configurer les topics (30min)
- [ ] Post LinkedIn d'annonce (45min)
- [ ] Contacter 3-5 alumni ENAC en poste IA aéro (1h)

À ce stade vous avez :
- Un repo public visible
- Une compétence MCP démontrée
- Une compétence aéro démontrée
- Le matériel pour la prochaine candidature

Allez-y. Bon décollage.
