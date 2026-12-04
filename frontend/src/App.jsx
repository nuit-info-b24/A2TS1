import { useState, useEffect, useRef } from "react";
import axios from "axios";
import {
  Search,
  ChartNoAxesCombined,
  AlertTriangle,
  ArrowRight,
  Sparkles,
  Link2,
  Menu,
  X,
  Info,
  Check,
  ChevronDown,
  ExternalLink,
  RefreshCw,
  Lightbulb,
  ShieldCheck,
  Radar,
} from "lucide-react";
import "./App.css";

const API_URL = `${(import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "")}/compare`;

const LABELS = {
  source_credibility: "Crédibilité des sources",
  evidence_strength: "Force des preuves",
  logical_consistency: "Cohérence logique",
  verifiability: "Vérifiabilité",
  information_recency: "Actualité des informations",
};

const VERDICTS = {
  correct: {
    label: "Correct",
    tone: "ok",
    text: "Sources fiables concordantes.",
  },
  faux: {
    label: "Faux",
    tone: "bad",
    text: "Sources fiables contradictoires.",
  },
  difficile: {
    label: "Incertain",
    tone: "warn",
    text: "Preuves insuffisantes pour trancher.",
  },
};

const EXAMPLES = [
  "L'eau bout à 100 °C au niveau de la mer.",
  "Les vaccins provoquent l'autisme.",
  "Manger du chocolat le soir fait maigrir.",
];

const STEPS = [
  "Recherche des sources",
  "Lecture des preuves",
  "Calcul des indicateurs",
  "Décision du verdict",
];

const TIPS = [
  "Croisement de multiples sources indépendantes",
  "Détection automatique des démystifications",
  "Score basé sur la solidité des preuves",
  "Verdict déterminé par des seuils fixes",
];

const host = (url) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "";
  }
};

function FactisLogo({ size = 38 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 44 44"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="logo-img"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id="factisGrad" x1="4" y1="4" x2="40" y2="40" gradientUnits="userSpaceOnUse">
          <stop offset="0%" stopColor="#0d9488" />
          <stop offset="100%" stopColor="#06b6d4" />
        </linearGradient>
      </defs>
      <rect x="2" y="2" width="40" height="40" rx="12" fill="url(#factisGrad)" />
      <path
        d="M15 13H30V17.5H20V20.5H27.5V25H20V32H15V13Z"
        fill="#ffffff"
      />
      <circle cx="30.5" cy="29.5" r="3.2" fill="#5eead4" />
    </svg>
  );
}

function useCountUp(target, ms = 1100) {
  const [value, setValue] = useState(0);

  useEffect(() => {
    let raf;
    let start;
    const tick = (t) => {
      if (start === undefined) start = t;
      const p = Math.min((t - start) / ms, 1);
      setValue(Math.round(target * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target, ms]);

  return value;
}

function Ring({ value }) {
  const shown = useCountUp(value);
  const circ = 2 * Math.PI * 52;

  return (
    <div className="ring">
      <svg viewBox="0 0 120 120">
        <circle cx="60" cy="60" r="52" className="ring-bg" />
        <circle
          cx="60"
          cy="60"
          r="52"
          className="ring-fg"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - shown / 100)}
        />
      </svg>
      <div>
        <strong>{shown}</strong>
        <span>/ 100</span>
      </div>
    </div>
  );
}

function Result({ data, claim, onRefresh, onReset }) {
  const [why, setWhy] = useState(false);
  const [tab, setTab] = useState("proofs");
  const [flash, setFlash] = useState(null);

  const verdict = data.verdict || { code: "difficile", reason: "" };
  const info = VERDICTS[verdict.code] || VERDICTS.difficile;
  const sources = data.sources || [];
  const evFor = data.evidence_for || [];
  const evAgainst = data.evidence_against || [];
  const forSet = new Set(evFor.map((e) => e.source));
  const againstSet = new Set(evAgainst.map((e) => e.source));
  const domains = new Set(sources.map((s) => host(s.url)).filter(Boolean)).size;
  const hasSupport = verdict.claim_support !== null && verdict.claim_support !== undefined;
  const support = useCountUp(hasSupport ? verdict.claim_support : 0);
  const t = verdict.thresholds || { support_high: 65, support_low: 35, min_evidence_score: 50 };

  const goTo = (n) => {
    setTab("sources");
    setFlash(n);
    setTimeout(() => {
      document.getElementById(`src-${n}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 80);
    setTimeout(() => setFlash(null), 2200);
  };

  const Evidence = ({ items, empty }) =>
    items.length ? (
      <ul className="ev-list">
        {items.map((e, i) => (
          <li key={i} style={{ animationDelay: `${i * 80}ms` }}>
            <p>{e.point}</p>
            <button onClick={() => goTo(e.source)}>
              Source {e.source}
              {sources[e.source - 1] ? ` · ${host(sources[e.source - 1].url)}` : ""}
            </button>
          </li>
        ))}
      </ul>
    ) : (
      <p className="muted">{empty}</p>
    );

  return (
    <div className="result">
      <div className={`verdict tone-${info.tone}`}>
        <div className="verdict-icon">
          {info.tone === "ok" ? <Check size={38} /> : info.tone === "bad" ? <X size={38} /> : "?"}
        </div>
        <div className="verdict-text">
          <span className="section-tag">VERDICT</span>
          <h3>{info.label}</h3>
          <p>{info.text}</p>
        </div>
        {data.score && <Ring value={data.score.score} />}
      </div>

      <blockquote className="claim">« {claim} »</blockquote>

      {hasSupport && (
        <div className="spectrum">
          <div className="spectrum-head">
            <span>Soutien des sources</span>
            <strong>{support}/100</strong>
          </div>
          {verdict.stance_counts && (
            <p className="muted" style={{ margin: "0 0 10px" }}>
              {verdict.stance_counts.pro} pour · {verdict.stance_counts.con} contre ·{" "}
              {verdict.stance_counts.neutral} neutres
            </p>
          )}
          <div className="spectrum-track">
            <i style={{ left: `${support}%` }} />
          </div>
          <div className="spectrum-legend">
            <span>Faux</span>
            <span>Incertain</span>
            <span>Correct</span>
          </div>
        </div>
      )}

      <div className="actions">
        <button className="primary-button" aria-expanded={why} onClick={() => setWhy(!why)}>
          <Lightbulb size={16} /> Détails du calcul
          <ChevronDown size={16} className={why ? "flip" : ""} />
        </button>
        <button className="ghost-button" onClick={onRefresh}>
          <RefreshCw size={15} /> Réanalyser
        </button>
        <button className="ghost-button" onClick={onReset}>
          Nouvelle recherche
        </button>
      </div>

      {why && (
        <div className="why">
          <ol className="timeline">
            <li>
              <h5>1. Sources analysées</h5>
              <p>
                {data.sources_analyzed} / {data.total_sources_found} sources retenues sur {domains}{" "}
                domaines.{" "}
                {data.sufficient_evidence
                  ? "Seuil de 3 domaines atteint."
                  : "Seuil de 3 domaines non atteint."}
              </p>
            </li>

            <li>
              <h5>2. Indicateurs</h5>
              {data.score ? (
                <>
                  {Object.entries(LABELS).map(([key, label]) => {
                    const value = data.indicators?.[key] ?? 0;
                    const weight = data.score.weights?.[key] ?? 0;
                    return (
                      <div className="ind" key={key}>
                        <div className="ind-top">
                          <span>{label}</span>
                          <strong>
                            {value} × {weight} = {(value * weight).toFixed(1)} pts
                          </strong>
                        </div>
                        <div className="bar">
                          <i style={{ "--w": `${value}%` }} />
                        </div>
                        <p className="muted">{data.explanations?.[key]}</p>
                      </div>
                    );
                  })}
                  <p className="total">Score preuves : {data.score.score} / 100</p>
                </>
              ) : (
                <p>Preuves insuffisantes pour calculer un score.</p>
              )}
            </li>

            <li>
              <h5>3. Règle appliquée</h5>
              <p>
                ≥ {t.support_high} : <b>Correct</b> · ≤ {t.support_low} : <b>Faux</b> · sinon ou
                score &lt; {t.min_evidence_score} : <b>Incertain</b>.
              </p>
              <p className={`reason tone-${info.tone}`}>{verdict.reason}</p>
            </li>

            <li>
              <h5>4. Synthèse IA</h5>
              <p className="analysis">{data.message}</p>
            </li>
          </ol>
          <div className="note">
            <Info size={17} />
            <p>
              Le score évalue la qualité des preuves disponibles, non la vérité absolue.
            </p>
          </div>
        </div>
      )}

      <div className="uncertain">
        <h4>
          <AlertTriangle size={18} /> Zones d'incertitude
        </h4>
        {data.uncertainties?.length ? (
          <ul>
            {data.uncertainties.map((u, i) => (
              <li key={i} style={{ animationDelay: `${i * 90}ms` }}>
                <span className={`tag ${u.origin}`}>{u.origin === "ia" ? "IA" : "Système"}</span>
                {u.text}
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">Aucune incertitude majeure relevée.</p>
        )}
      </div>

      <div className="tabs" role="tablist">
        <button className={tab === "proofs" ? "on" : ""} onClick={() => setTab("proofs")}>
          Preuves ({evFor.length + evAgainst.length})
        </button>
        <button className={tab === "sources" ? "on" : ""} onClick={() => setTab("sources")}>
          Sources ({sources.length})
        </button>
      </div>

      {tab === "proofs" ? (
        <div className="proofs">
          <div className="proof-col pro">
            <h4>Arguments pour</h4>
            <Evidence items={evFor} empty="Aucun élément de soutien." />
          </div>
          <div className="proof-col con">
            <h4>Arguments contre</h4>
            <Evidence items={evAgainst} empty="Aucun élément contradictoire." />
          </div>
        </div>
      ) : sources.length ? (
        <div className="sources-grid">
          {sources.map((s, i) => {
            const n = i + 1;
            const stance = forSet.has(n) ? "pro" : againstSet.has(n) ? "con" : "neutral";
            return (
              <article
                id={`src-${n}`}
                key={n}
                className={`source ${flash === n ? "flash" : ""}`}
              >
                <div className="source-top">
                  <span>SOURCE {String(n).padStart(2, "0")}</span>
                  <em className={`stance ${stance}`}>
                    {stance === "pro" ? "Pour" : stance === "con" ? "Contre" : "Neutre"}
                  </em>
                </div>
                <h5>{s.title || "Source sans titre"}</h5>
                <p>{s.content || "Aucun extrait disponible."}</p>
                {s.url && (
                  <a href={s.url} target="_blank" rel="noopener noreferrer">
                    {host(s.url)} <ExternalLink size={14} />
                  </a>
                )}
              </article>
            );
          })}
        </div>
      ) : (
        <p className="muted">Aucune source trouvée.</p>
      )}
    </div>
  );
}

function App() {
  const [page, setPage] = useState("home");
  const [introDone, setIntroDone] = useState(false);
  const [claim, setClaim] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [step, setStep] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [menuOpen, setMenuOpen] = useState(false);
  const [heroIdx, setHeroIdx] = useState(0);
  const resultRef = useRef(null);

  const heroKeys = Object.keys(VERDICTS);

  useEffect(() => {
    const timer = setTimeout(() => setIntroDone(true), 1400);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    const id = setInterval(() => setHeroIdx((i) => (i + 1) % 3), 2500);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (!loading) return;
    setStep(0);
    setElapsed(0);
    const id = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 2800);
    const timer = setInterval(() => setElapsed((e) => e + 1), 1000);
    return () => {
      clearInterval(id);
      clearInterval(timer);
    };
  }, [loading]);

  useEffect(() => {
    if (data) resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [data]);

  const navigate = (target) => {
    setPage(target);
    setMenuOpen(false);
  };

  const analyze = async (refresh = false) => {
    if (!claim.trim() || loading) return;

    setLoading(true);
    setData(null);
    setError("");

    try {
      const response = await axios.post(API_URL, { query: claim, refresh });
      setData(response.data);
    } catch (err) {
      console.error("COMPARISON ERROR:", err);
      setError(
        err.response?.data?.detail ||
          "Serveur inaccessible. Vérifiez que le backend est actif."
      );
    } finally {
      setLoading(false);
    }
  };

  const reset = () => {
    setData(null);
    setClaim("");
  };

  const hero = VERDICTS[heroKeys[heroIdx]];

  return (
    <div className={`app ${page === "home" ? "locked-viewport" : ""}`}>
      {!introDone && (
        <div className="intro-splash" aria-hidden="true">
          <div className="intro-pulse" />
          <div className="intro-core">
            <Radar size={42} />
            <span>FACTIS</span>
          </div>
        </div>
      )}

      <header className="navbar">
        <button onClick={() => navigate("home")} className="logo">
          <FactisLogo size={38} />
          <span>
            Fact<span className="logo-ai">is</span>
          </span>
        </button>

        <nav className={menuOpen ? "nav-links open" : "nav-links"}>
          <button
            className={page === "home" ? "active" : ""}
            onClick={() => navigate("home")}
          >
            Accueil
          </button>
          <button
            className={page === "analyzer" ? "active" : ""}
            onClick={() => navigate("analyzer")}
          >
            Analyse
          </button>
          <button
            className={page === "method" ? "active" : ""}
            onClick={() => navigate("method")}
          >
            Méthodologie
          </button>
        </nav>

        <button className="menu-button" onClick={() => setMenuOpen(!menuOpen)} aria-label="Menu">
          {menuOpen ? <X /> : <Menu />}
        </button>

        <button onClick={() => navigate("analyzer")} className="nav-button">
          Analyser <ArrowRight size={16} />
        </button>
      </header>

      <main className="main-stage">
        {page === "home" && (
          <section className="hero page-enter">
            <div className="hero-content">
              <div className="eyebrow">
                <Sparkles size={14} /> Vérification IA en temps réel
              </div>
              <h1>
                Démêlez le vrai
                <br />
                <span>du faux.</span>
              </h1>
              <p className="hero-description">
                Analysez instantanément n'importe quelle affirmation grâce au croisement de sources fiables.
              </p>

              <div className="hero-buttons">
                <button onClick={() => navigate("analyzer")} className="primary-button">
                  Lancer une analyse <ArrowRight size={18} />
                </button>
                <button onClick={() => navigate("method")} className="secondary-button">
                  Notre méthode
                </button>
              </div>
            </div>

            <div className="hero-visual" aria-hidden="true">
              <div className="radar-ring r1" />
              <div className="radar-ring r2" />
              <div className="radar-ring r3" />
              <div className="radar-sweep" />

              <div className="scan-hud">
                <div className="hud-header">
                  <ShieldCheck size={20} />
                  <span>ANALYSE EN DIRECT</span>
                </div>
                <div className="hud-bars">
                  <div className="hud-bar"><i /></div>
                  <div className="hud-bar"><i /></div>
                  <div className="hud-bar"><i /></div>
                </div>
                <div key={heroIdx} className={`hud-verdict tone-${hero.tone}`}>
                  <span className="dot" />
                  <strong>{hero.label}</strong>
                </div>
              </div>
            </div>
          </section>
        )}

        {page === "analyzer" && (
          <section className="page-view page-enter">
            <div className="section-heading">
              <span className="section-tag">ANALYSE</span>
              <h2>Vérifier une affirmation</h2>
            </div>

            <div className="analyzer-card">
              <div className="chips">
                {EXAMPLES.map((ex) => (
                  <button key={ex} onClick={() => setClaim(ex)}>
                    {ex}
                  </button>
                ))}
              </div>

              <textarea
                value={claim}
                maxLength={1000}
                onChange={(e) => setClaim(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) analyze();
                }}
                placeholder="Saisissez une affirmation à vérifier..."
              />

              <div className="input-bottom">
                <span>{claim.length}/1000 · Ctrl + Entrée</span>
                <button
                  className="analyze-button"
                  onClick={() => analyze()}
                  disabled={loading || !claim.trim()}
                >
                  {loading ? "Analyse..." : "Vérifier"}
                  {!loading && <Search size={17} />}
                </button>
              </div>
            </div>

            {error && (
              <div className="error-box">
                <AlertTriangle size={19} />
                <p>{error}</p>
              </div>
            )}

            {loading && (
              <div className="loading-box">
                <div className="scanner" aria-hidden="true">
                  <div className="orbit">
                    <i /><i /><i />
                  </div>
                  <div className="globe" />
                  <div className="doc">
                    <b /><b /><b /><b />
                    <em />
                  </div>
                  <div className="lens" />
                </div>
                <p className="scan-status" key={step}>{STEPS[step]}…</p>
                <p className="scan-tip">{TIPS[step]} · {elapsed}s</p>
                <div className="progress">
                  <i style={{ width: `${((step + 1) / STEPS.length) * 100}%` }} />
                </div>
                <ul>
                  {STEPS.map((label, i) => (
                    <li key={label} className={i < step ? "done" : i === step ? "active" : ""}>
                      <span>{i < step ? <Check size={13} /> : i + 1}</span>
                      {label}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div ref={resultRef}>
              {data && (
                <Result
                  data={data}
                  claim={claim}
                  onRefresh={() => analyze(true)}
                  onReset={reset}
                />
              )}
            </div>
          </section>
        )}

        {page === "method" && (
          <section className="page-view page-enter">
            <div className="section-heading">
              <span className="section-tag">MÉTHODOLOGIE</span>
              <h2>3 étapes clés</h2>
            </div>

            <div className="method-grid">
              {[
                [Search, "01 · Recherche", "Croisement automatique de sources web pertinentes."],
                [Link2, "02 · Extraction", "Identification des preuves pour, contre et incertitudes."],
                [ChartNoAxesCombined, "03 · Verdict", "Calcul pondéré déterminant un verdict objectif."],
              ].map(([Icon, title, text], i) => (
                <article
                  key={title}
                  className="method-card"
                  style={{ animationDelay: `${i * 100}ms` }}
                >
                  <div className="method-icon"><Icon /></div>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </article>
              ))}
            </div>

            <div className="method-cta">
              <button onClick={() => navigate("analyzer")} className="primary-button">
                Tester maintenant <ArrowRight size={18} />
              </button>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}

export default App;