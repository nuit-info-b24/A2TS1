import os
import re
import json
import hashlib
import threading
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from groq import Groq
from tavily import TavilyClient

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from scoring import calculate_score


# ==========================================
# CONSTANTS
# ==========================================

MODEL_NAME = "openai/gpt-oss-20b"

# Paramètres qui rendent le LLM le plus déterministe possible
LLM_TEMPERATURE = 0
LLM_SEED = 42

REQUIRED_INDICATORS = [
    "source_credibility",
    "evidence_strength",
    "logical_consistency",
    "verifiability",
    "information_recency"
]

CACHE_FILE = Path(__file__).resolve().parent / "compare_cache.json"

# Seuils du verdict (décision 100 % calculée par le code)
SUPPORT_HIGH = 65        # soutien >= 65  -> correct
SUPPORT_LOW = 35         # soutien <= 35  -> faux
MIN_EVIDENCE_SCORE = 40  # qualité des preuves minimale pour trancher
MIN_POSITIONED_SOURCES = 3  # sources "soutient"/"contredit" pour utiliser le ratio

INDICATOR_LABELS = {
    "source_credibility": "Crédibilité des sources",
    "evidence_strength": "Force des preuves",
    "logical_consistency": "Cohérence logique",
    "verifiability": "Vérifiabilité",
    "information_recency": "Actualité des informations"
}


def compute_verdict(claim_support, evidence_score, sufficient_evidence):
    """Verdict déterministe : correct / faux / difficile."""

    thresholds = {
        "support_high": SUPPORT_HIGH,
        "support_low": SUPPORT_LOW,
        "min_evidence_score": MIN_EVIDENCE_SCORE
    }

    if not sufficient_evidence or claim_support is None:
        code = "difficile"
        reason = (
            "Moins de 3 sites indépendants avec un contenu exploitable "
            "ont été trouvés : impossible de trancher."
        )
    elif evidence_score is not None and evidence_score < MIN_EVIDENCE_SCORE:
        code = "difficile"
        reason = (
            f"La qualité des preuves ({evidence_score}/100) est sous le "
            f"seuil de {MIN_EVIDENCE_SCORE} : le verdict serait peu fiable."
        )
    elif claim_support >= SUPPORT_HIGH:
        code = "correct"
        reason = (
            f"Les sources soutiennent l'affirmation ({claim_support}/100, "
            f"seuil {SUPPORT_HIGH}) avec des preuves de qualité suffisante."
        )
    elif claim_support <= SUPPORT_LOW:
        code = "faux"
        reason = (
            f"Les sources contredisent l'affirmation ({claim_support}/100, "
            f"seuil {SUPPORT_LOW}) avec des preuves de qualité suffisante."
        )
    else:
        code = "difficile"
        reason = (
            f"Les sources sont partagées ({claim_support}/100, entre "
            f"{SUPPORT_LOW} et {SUPPORT_HIGH}) : aucun camp ne l'emporte."
        )

    return {
        "code": code,
        "claim_support": claim_support,
        "evidence_score": evidence_score,
        "thresholds": thresholds,
        "reason": reason
    }


def compute_support(raw_stances, max_source, llm_support):
    """Soutien = part de sources qui soutiennent parmi celles qui se
    positionnent (soutient / contredit). Plus fiable qu'un seul chiffre
    donné par le LLM. Repli sur le chiffre du LLM si trop peu de sources."""
    pro = con = neutral = 0
    seen = set()

    if isinstance(raw_stances, list):
        for item in raw_stances:
            if not isinstance(item, dict):
                continue

            number = item.get("source")
            stance = item.get("stance")

            if (
                isinstance(number, int)
                and not isinstance(number, bool)
                and 1 <= number <= max_source
                and number not in seen
            ):
                seen.add(number)

                if stance == "soutient":
                    pro += 1
                elif stance == "contredit":
                    con += 1
                else:
                    neutral += 1

    positioned = pro + con

    if positioned >= MIN_POSITIONED_SOURCES:
        support = stabilize_indicator(pro / positioned * 100)
    else:
        support = llm_support

    return support, {"pro": pro, "con": con, "neutral": neutral}


def clean_evidence(items, max_source):
    """Nettoie la liste de preuves renvoyée par le LLM."""
    cleaned = []

    if not isinstance(items, list):
        return cleaned

    for item in items[:5]:
        if not isinstance(item, dict):
            continue

        source = item.get("source")
        point = item.get("point")

        if (
            isinstance(source, int)
            and not isinstance(source, bool)
            and 1 <= source <= max_source
            and isinstance(point, str)
            and point.strip()
        ):
            cleaned.append({"source": source, "point": point.strip()})

    return cleaned


def build_uncertainties(raw, indicators, sufficient_evidence, claim_support):
    """Incertitudes de l'IA + alertes générées par le code."""
    result = []

    if isinstance(raw, list):
        for text in raw[:5]:
            if isinstance(text, str) and text.strip():
                result.append({"text": text.strip(), "origin": "ia"})

    if not sufficient_evidence:
        result.append({
            "text": "Moins de 3 sites indépendants exploitables.",
            "origin": "systeme"
        })

    if SUPPORT_LOW < claim_support < SUPPORT_HIGH:
        result.append({
            "text": "Les sources sont partagées ou se contredisent.",
            "origin": "systeme"
        })

    for key, label in INDICATOR_LABELS.items():
        if indicators[key] < 50:
            result.append({
                "text": f"{label} faible ({indicators[key]}/100).",
                "origin": "systeme"
            })

    return result


# ==========================================
# EVIDENCE QUALITY CHECK
# ==========================================

def check_evidence_quality(sources):

    if not sources:
        return False

    valid_domains = set()

    for source in sources:
        url = source.get("url") or ""
        content = source.get("content") or ""

        if not url or len(content.strip()) < 100:
            continue

        domain = urlparse(url).netloc.lower()

        if domain.startswith("www."):
            domain = domain[4:]

        if domain:
            valid_domains.add(domain)

    return len(valid_domains) >= 3


# ==========================================
# STABILITY HELPERS
# ==========================================

def normalize_claim(text: str) -> str:
    """Normalise l'affirmation pour que 'Le ciel  est BLEU ' et
    'le ciel est bleu' donnent la même clé de cache."""
    return re.sub(r"\s+", " ", text.strip().lower())


def make_cache_key(text: str) -> str:
    return hashlib.sha256(
        ("v3|" + normalize_claim(text)).encode("utf-8")
    ).hexdigest()


def stabilize_indicator(value):
    """Arrondit l'indicateur au multiple de 5 le plus proche.
    Cela absorbe les petites variations (ex: 71 / 73 -> 70 / 75)
    qui pourraient faire basculer le score autour d'un seuil."""
    return int(round(value / 5) * 5)


_cache_lock = threading.Lock()


def _load_cache():
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


_CACHE = _load_cache()


def cache_get(key):
    with _cache_lock:
        return _CACHE.get(key)


def cache_set(key, value):
    with _cache_lock:
        _CACHE[key] = value

        try:
            tmp_file = CACHE_FILE.with_suffix(".tmp")
            tmp_file.write_text(
                json.dumps(_CACHE, ensure_ascii=False),
                encoding="utf-8"
            )
            tmp_file.replace(CACHE_FILE)
        except OSError as e:
            # Le cache mémoire reste valide même si l'écriture échoue
            print("CACHE WRITE ERROR:", repr(e))


# ==========================================
# LOAD API KEYS
# ==========================================

load_dotenv(Path(__file__).resolve().parent / ".env")

API_KEY = os.getenv("GROQ_API_KEY")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

client = Groq(api_key=API_KEY) if API_KEY else None

tavily_client = (
    TavilyClient(api_key=TAVILY_API_KEY)
    if TAVILY_API_KEY else None
)


# ==========================================
# LLM HELPER
# ==========================================

def ask_llm(prompt: str, json_mode: bool = False) -> str:
    """Appelle Groq avec des paramètres déterministes."""

    params = {
        "model": MODEL_NAME,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": LLM_TEMPERATURE,
        "seed": LLM_SEED,
    }

    if json_mode:
        try:
            response = client.chat.completions.create(
                response_format={"type": "json_object"},
                **params
            )
            return response.choices[0].message.content or ""
        except Exception as e:
            # Si le mode JSON n'est pas supporté, on retente sans
            print("JSON MODE FAILED, RETRYING WITHOUT:", repr(e))

    response = client.chat.completions.create(**params)
    return response.choices[0].message.content or ""


# ==========================================
# FASTAPI APPLICATION
# ==========================================

app = FastAPI(
    title="TRUTHSCAN AI API",
    description="AI-powered information analysis",
    version="1.1.0"
)

FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS",
        "http://localhost:5173,http://localhost:5174"
    ).split(",")
    if origin.strip()
]


# ==========================================
# CORS
# ==========================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==========================================
# REQUEST MODELS
# ==========================================

class AnalyzeRequest(BaseModel):
    claim: str


class ScoringRequest(BaseModel):
    source_credibility: float
    evidence_strength: float
    logical_consistency: float
    verifiability: float
    information_recency: float


class SearchRequest(BaseModel):
    query: str
    # Mettre à true pour ignorer le cache et refaire l'analyse
    refresh: bool = False


# ==========================================
# HOME
# ==========================================

@app.get("/")
def home():
    return {
        "message": "Bienvenue sur TRUTHSCAN AI API",
        "status": "running"
    }


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "project": "TRUTHSCAN AI"
    }


# ==========================================
# AI ANALYSIS WITHOUT WEB SEARCH
# ==========================================

@app.post("/analyze")
def analyze(request: AnalyzeRequest):

    if not request.claim.strip():
        raise HTTPException(
            status_code=400,
            detail="Veuillez saisir une information."
        )

    if client is None:
        raise HTTPException(
            status_code=500,
            detail="La clé API Groq est introuvable."
        )

    prompt = f"""
Tu es un expert en analyse critique de l'information,
en esprit critique et en méthodologie scientifique.

Analyse le texte suivant :

"{request.claim}"

Réponds en français avec exactement les sections suivantes :

1. AFFIRMATION PRINCIPALE
2. INDICATEURS À EXAMINER
3. PREUVES NÉCESSAIRES
4. COHÉRENCE ET LOGIQUE
5. INCERTITUDES
6. CONCLUSION PRÉLIMINAIRE

RÈGLES :
- Ne jamais inventer de sources.
- Ne pas confondre absence de preuve et preuve de fausseté.
- Ne donne pas de score sans données vérifiables.
- Distingue les faits, hypothèses et opinions.
- Utilise un langage clair.
"""

    try:
        analysis = ask_llm(prompt)

        if not analysis:
            raise HTTPException(
                status_code=502,
                detail="Groq n'a pas retourné de réponse."
            )

        return {
            "status": "success",
            "claim": request.claim,
            "message": analysis
        }

    except HTTPException:
        raise

    except Exception as e:
        print("GROQ ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Erreur lors de l'analyse."
        )


# ==========================================
# MATHEMATICAL SCORE
# ==========================================

@app.post("/score")
def calculate_claim_score(request: ScoringRequest):

    try:
        result = calculate_score(
            source_credibility=request.source_credibility,
            evidence_strength=request.evidence_strength,
            logical_consistency=request.logical_consistency,
            verifiability=request.verifiability,
            information_recency=request.information_recency
        )

        return {
            "status": "success",
            "message": "Score calculé avec succès",
            "data": result
        }

    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )


# ==========================================
# WEB SEARCH
# ==========================================

@app.post("/search")
def search_sources(request: SearchRequest):

    if not request.query.strip():
        raise HTTPException(
            status_code=400,
            detail="Veuillez saisir une recherche."
        )

    if tavily_client is None:
        raise HTTPException(
            status_code=500,
            detail="La clé API Tavily est introuvable."
        )

    try:
        response = tavily_client.search(
            query=request.query,
            search_depth="basic",
            max_results=5,
            include_answer=False
        )

        results = []

        for item in response.get("results", []):
            results.append({
                "title": item.get("title"),
                "url": item.get("url"),
                "content": item.get("content"),
                "score": item.get("score")
            })

        return {
            "status": "success",
            "query": request.query,
            "total_results": len(results),
            "sources": results
        }

    except Exception as e:
        print("TAVILY ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Erreur lors de la recherche des sources."
        )


# ==========================================
# MULTI-SOURCE COMPARISON
# ==========================================

@app.post("/compare")
def compare_claim(request: SearchRequest):

    if not request.query.strip():
        raise HTTPException(
            status_code=400,
            detail="Veuillez saisir une affirmation."
        )

    if client is None or tavily_client is None:
        raise HTTPException(
            status_code=500,
            detail="Une clé API est introuvable."
        )

    # ------------------------------------------
    # CACHE : même affirmation = même résultat
    # ------------------------------------------

    cache_key = make_cache_key(request.query)

    if not request.refresh:
        cached_result = cache_get(cache_key)

        if cached_result is not None:
            print("CACHE HIT:", cache_key[:12])
            return cached_result

    try:

        # STEP 1: MULTI-QUERY RESEARCH

        search_queries = [
            request.query,
            f"{request.query} preuves et sources fiables",
            f"{request.query} études scientifiques",
            f"{request.query} fact check",
            f"{request.query} evidence and research",
            f"{request.query} scientific evidence",
            f"{request.query} debunked or confirmed",
            f"{request.query} sources officielles"
        ]

        all_sources = []
        seen_urls = set()

        for search_query in search_queries:

            search_response = tavily_client.search(
                query=search_query,
                search_depth="advanced",
                max_results=20,
                include_answer=False
            )

            results = search_response.get("results", [])

            for source in results:

                url = (source.get("url") or "").strip()

                if not url or url in seen_urls:
                    continue

                seen_urls.add(url)
                all_sources.append(source)

        # Tri STABLE : score décroissant, puis URL pour départager
        all_sources.sort(
            key=lambda source: (
                -(source.get("score") or 0),
                source.get("url") or ""
            )
        )

        sources = all_sources[:20]

        print("TOTAL UNIQUE SOURCES FOUND:", len(all_sources))
        print("SOURCES SENT TO AI:", len(sources))

        if not sources:
            return {
                "status": "success",
                "claim": request.query,
                "message": "Aucune source trouvée.",
                "sources": [],
                "score": None,
                "indicators": None,
                "explanations": None,
                "sufficient_evidence": False,
                "verdict": compute_verdict(None, None, False),
                "uncertainties": [{
                    "text": "Aucune source n'a été trouvée.",
                    "origin": "systeme"
                }],
                "evidence_for": [],
                "evidence_against": []
            }

        # STEP 2: PREPARE SOURCES

        sources_text = ""

        for index, source in enumerate(sources, start=1):

            sources_text += f"""
Source {index}
Titre: {source.get("title") or ""}
URL: {source.get("url") or ""}
Contenu: {str(source.get("content") or "")[:600]}
"""

        # STEP 3: AI ANALYSIS

        prompt = f"""
Tu es un expert en vérification de l'information.

AFFIRMATION :
{request.query}

SOURCES :
{sources_text}

Analyse les preuves qui soutiennent et contredisent
l'affirmation.

Évalue les cinq indicateurs de 0 à 100 :

- source_credibility
- evidence_strength
- logical_consistency
- verifiability
- information_recency

Pour chaque indicateur, donne une explication courte.

Réponds uniquement avec un JSON valide :

{{
  "analysis": "Analyse complète en français",
  "indicators": {{
    "source_credibility": 0,
    "evidence_strength": 0,
    "logical_consistency": 0,
    "verifiability": 0,
    "information_recency": 0
  }},
  "explanations": {{
    "source_credibility": "Explication",
    "evidence_strength": "Explication",
    "logical_consistency": "Explication",
    "verifiability": "Explication",
    "information_recency": "Explication"
  }},
  "source_stances": [
    {{"source": 1, "stance": "soutient"}},
    {{"source": 2, "stance": "contredit"}},
    {{"source": 3, "stance": "neutre"}}
  ],
  "claim_support": 0,
  "evidence_for": [
    {{"source": 1, "point": "Élément qui soutient l'affirmation"}}
  ],
  "evidence_against": [
    {{"source": 2, "point": "Élément qui contredit l'affirmation"}}
  ],
  "uncertainties": ["Ce qui reste incertain ou non vérifié"],
  "sufficient_evidence": true
}}

RÈGLES :
- Utilise uniquement les informations fournies.
- Ne fabrique aucune preuve.
- Si les preuves sont insuffisantes, indique false.
- Ne prétends pas connaître une date absente.
- Les indicateurs sont des estimations, pas des probabilités.
- Les cinq indicateurs mesurent la QUALITÉ DES SOURCES ET DES PREUVES
  TROUVÉES, jamais la véracité de l'affirmation. Une affirmation fausse,
  clairement réfutée par des sources solides, doit obtenir des
  indicateurs ÉLEVÉS.
- source_stances : une entrée par source, avec "soutient", "contredit"
  ou "neutre" par rapport à l'affirmation EXACTE telle qu'écrite (même
  si elle est négative). Une source qui réfute, démystifie ou corrige
  l'affirmation est "contredit".
- Si le consensus factuel ou scientifique des sources contredit
  l'affirmation, claim_support doit être inférieur ou égal à 20.
- claim_support : 0 = affirmation entièrement contredite par les
  sources, 50 = sources partagées ou neutres, 100 = entièrement soutenue.
- evidence_for / evidence_against : 5 éléments maximum chacun, "source"
  est le numéro de la source (entier), "point" une phrase courte.
- uncertainties : 5 éléments maximum, ce qui n'est pas prouvé.
- Réponds uniquement avec le JSON.
"""

        # STEP 4: GROQ RESPONSE (déterministe)

        comparison = ask_llm(prompt, json_mode=True)

        print("GROQ RAW RESPONSE:", repr(comparison))

        if not comparison:
            raise HTTPException(
                status_code=502,
                detail="Groq n'a pas retourné de réponse."
            )

        # STEP 5: PARSE JSON

        cleaned_response = comparison.strip()

        if cleaned_response.startswith("```"):
            cleaned_response = cleaned_response.replace(
                "```json", "", 1
            ).replace("```", "").strip()

        ai_result = json.loads(cleaned_response)

        indicators = ai_result.get("indicators", {})
        explanations = ai_result.get("explanations", {})

        # STEP 6: VALIDATION

        if not all(key in indicators for key in REQUIRED_INDICATORS):
            raise ValueError("Indicateurs incomplets.")

        if not all(key in explanations for key in REQUIRED_INDICATORS):
            raise ValueError("Explications incomplètes.")

        for key in REQUIRED_INDICATORS:
            value = indicators[key]

            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0 <= value <= 100
            ):
                raise ValueError(f"Indicateur invalide: {key}")

        # Arrondi pour absorber les micro-variations du LLM
        indicators = {
            key: stabilize_indicator(indicators[key])
            for key in REQUIRED_INDICATORS
        }

        claim_support = ai_result.get("claim_support")

        if (
            isinstance(claim_support, bool)
            or not isinstance(claim_support, (int, float))
            or not 0 <= claim_support <= 100
        ):
            raise ValueError("claim_support invalide.")

        claim_support = stabilize_indicator(claim_support)

        claim_support, stance_counts = compute_support(
            ai_result.get("source_stances"),
            len(sources),
            claim_support
        )

        evidence_for = clean_evidence(
            ai_result.get("evidence_for"), len(sources)
        )
        evidence_against = clean_evidence(
            ai_result.get("evidence_against"), len(sources)
        )

        # STEP 7: EVIDENCE DECISION (100 % déterministe)
        #
        # On N'utilise PLUS le booléen "sufficient_evidence" du LLM :
        # c'était la principale source de résultats contradictoires.
        # La décision dépend uniquement des sources trouvées.

        sufficient_evidence = check_evidence_quality(sources)

        print("FINAL SUFFICIENT EVIDENCE:", sufficient_evidence)

        # STEP 8: CALCULATE SCORE

        score_result = None

        if sufficient_evidence:
            score_result = calculate_score(
                source_credibility=indicators["source_credibility"],
                evidence_strength=indicators["evidence_strength"],
                logical_consistency=indicators["logical_consistency"],
                verifiability=indicators["verifiability"],
                information_recency=indicators["information_recency"]
            )

        # STEP 9: VERDICT (correct / faux / difficile) - calculé par le code

        verdict = compute_verdict(
            claim_support,
            score_result["score"] if score_result else None,
            sufficient_evidence
        )

        verdict["stance_counts"] = stance_counts

        uncertainties = build_uncertainties(
            ai_result.get("uncertainties"),
            indicators,
            sufficient_evidence,
            claim_support
        )

        # STEP 10: RETURN RESULT (+ mise en cache)

        result = {
            "status": "success",
            "claim": request.query,
            "message": ai_result.get("analysis", ""),
            "total_sources_found": len(all_sources),
            "sources_analyzed": len(sources),
            "sources": [
                {
                    "title": source.get("title"),
                    "url": source.get("url"),
                    "content": source.get("content")
                }
                for source in sources
            ],
            "sufficient_evidence": sufficient_evidence,
            "indicators": indicators,
            "explanations": explanations,
            "score": score_result,
            "verdict": verdict,
            "uncertainties": uncertainties,
            "evidence_for": evidence_for,
            "evidence_against": evidence_against
        }

        cache_set(cache_key, result)

        return result

    except HTTPException:
        raise

    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
        print("COMPARISON DATA ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Les données retournées sont invalides ou incomplètes."
        )

    except Exception as e:
        print("COMPARISON ERROR:", repr(e))
        raise HTTPException(
            status_code=502,
            detail="Erreur lors de la comparaison des sources."
        )