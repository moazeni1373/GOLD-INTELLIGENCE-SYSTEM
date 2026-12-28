import { useCallback, useEffect, useState } from "react";

type ApiState = {
  api: string;
  database: string;
  instruments: any[];
  observations: any[];
  sources: any[];
  alerts: any[];
  monitored: any[];
  errors: string[];
  updatedAt: string | null;
};

const initialState: ApiState = {
  api: "Checking",
  database: "Checking",
  instruments: [],
  observations: [],
  sources: [],
  alerts: [],
  monitored: [],
  errors: [],
  updatedAt: null,
};

const agents = [
  ["AC", "Amelia Carter", "Candle Analyst", "candle_analyst"],
  ["LM", "Lucas Moretti", "Market Structure", "market_structure"],
  ["EV", "Elena Voss", "Liquidity & Order Flow", "liquidity_order_flow"],
  ["DB", "Daniel Brooks", "Institutional Positioning", "institutional_positioning"],
  ["ES", "Ebi Shahin", "Chief Intelligence Officer", "ebi_shahin"],
  ["SL", "Sophia Laurent", "Global Capital Intelligence", "global_capital_intelligence"],
  ["EC", "Dr. Ethan Cole", "Macro & Geopolitical", "macro_geopolitical"],
  ["MS", "Maya Sinclair", "Market Psychology", "market_psychology"],
];

async function getData(path: string) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  return response.json();
}

function items(data: any) {
  return Array.isArray(data?.items) ? data.items : [];
}

function date(value: any) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toLocaleString();
}

function App() {
  const [data, setData] = useState<ApiState>(initialState);
  const [loading, setLoading] = useState(true);
  const [ameliaResult, setAmeliaResult] = useState<any>(null);
  const [ameliaLoading, setAmeliaLoading] = useState(false);
  const [ameliaError, setAmeliaError] = useState<string | null>(null);
  const [historicalQuality, setHistoricalQuality] = useState<any>(null);
  const [historicalError, setHistoricalError] = useState<string | null>(null);


  const refresh = useCallback(async () => {
    const errors: string[] = [];
    const next = { ...initialState, errors };

    try {
      const result = await getData("/health");
      next.api = result.status === "ok" ? "Online" : "Unavailable";
    } catch {
      next.api = "Offline";
      errors.push("FastAPI is not reachable");
    }

    try {
      const result = await getData("/health/database");
      next.database = result.status || "Connected";
    } catch {
      next.database = "Unavailable";
      errors.push("Database health check failed");
    }

    const requests = [
      ["/api/v1/market/instruments", "instruments"],
      ["/api/v1/market/price-observations?instrument_symbol=XAUUSD&limit=100", "observations"],
      ["/api/v1/evidence/sources?active_only=false&limit=100", "sources"],
      ["/api/v1/monitoring/alerts?active_only=true&limit=100", "alerts"],
      ["/api/v1/monitoring/sources?active_only=false&limit=100", "monitored"],
    ] as const;

    await Promise.all(requests.map(async ([path, key]) => {
      try {
        const result = await getData(path);
        next[key] = items(result);
      } catch {
        errors.push(`Could not load ${key}`);
      }
    }));

    try {
      const report = await getData("/api/v1/market-data/historical-quality");
      setHistoricalQuality(report);
      setHistoricalError(null);
    } catch (error) {
      setHistoricalError(
        error instanceof Error ? error.message : "Historical report unavailable"
      );
    }

    next.updatedAt = new Date().toISOString();
    setData(next);
    setLoading(false);
  }, []);

  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 30000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const runAmelia = useCallback(async () => {
    setAmeliaLoading(true);
    setAmeliaError(null);

    try {
      const response = await fetch(
        "/api/v1/agents/candle-analyst/run",
        { method: "POST" }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          result.detail || `HTTP ${response.status}`
        );
      }

      setAmeliaResult(result);
    } catch (error) {
      setAmeliaError(
        error instanceof Error ? error.message : "Unknown error"
      );
    } finally {
      setAmeliaLoading(false);
    }
  }, []);
  const latest = data.observations[0];
  const valid = data.observations.filter((x) => x.quality_status === "VALID").length;
  const warning = data.observations.filter((x) => x.quality_status === "WARNING").length;
  const pending = data.observations.filter((x) => x.quality_status === "PENDING").length;
  const activeAlerts = data.alerts.length;

  const agentStatus = (id: string) => {
    if (id === "candle_analyst") return "Readiness handler";
    if (id === "ebi_shahin") return "CIO identity registered";
    return "Identity registered";
  };

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">G</div>
          <div><strong>GOLD INTELLIGENCE</strong><small>SYSTEM / GIS</small></div>
        </div>

        <div className="nav-label">WORKSPACE</div>
        <div className="nav-item active"><span>◫</span> Intelligence Overview</div>
        <div className="nav-item"><span>◈</span> Market Operations</div>
        <div className="nav-item"><span>◎</span> Agent Network</div>
        <div className="nav-item"><span>▤</span> Evidence & Sources</div>
        <div className="nav-item"><span>◷</span> Data Acquisition</div>
        <div className="nav-item"><span>⚑</span> Alerts & Monitoring</div>

        <div className="sidebar-bottom">
          <div className="nav-label">SYSTEM</div>
          <div className="nav-item"><span>⚙</span> Configuration</div>
          <div className="system-card">
            <div className="live-dot" />
            <div><strong>GIS CORE</strong><small>Local environment</small></div>
          </div>
          <small className="version">INTELLIGENCE ENGINE · PHASE 02</small>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <div className="eyebrow">GOLD INTELLIGENCE SYSTEM / OVERVIEW</div>
            <h1>Intelligence Dashboard</h1>
          </div>
          <div className="top-actions">
            <div className="connection"><i className={data.api === "Online" ? "dot good" : "dot bad"} /> API {data.api}</div>
            <button className="refresh" onClick={refresh}>↻ <span>Refresh</span></button>
          </div>
        </header>

        <section className="welcome">
          <div>
            <div className="eyebrow gold">MARKET INTELLIGENCE OPERATIONS</div>
            <h2>Understand the market.<br /><em>Not just the price.</em></h2>
            <p>Unified intelligence infrastructure for gold market analysis, evidence and probabilistic research.</p>
          </div>
          <div className="welcome-orbit">
            <div className="orbit orbit-one" />
            <div className="orbit orbit-two" />
            <div className="gold-core">Au</div>
          </div>
          <div className="welcome-footer">LOCAL INTELLIGENCE ENVIRONMENT <span>● SYSTEM INITIALIZING</span></div>
        </section>

        <section className="section">
          <div className="section-heading">
            <div><div className="eyebrow">SYSTEM STATUS</div><h3>Infrastructure Overview</h3></div>
            <span className="muted">Live API data · Auto refresh 30 sec</span>
          </div>
          <div className="metric-grid">
            <Metric label="API SERVICE" value={data.api} detail="FastAPI · :8766" status={data.api === "Online"} />
            <Metric label="DATABASE" value={data.database} detail="PostgreSQL · GIS" status={data.database.toLowerCase().includes("ok") || data.database.toLowerCase().includes("connected")} />
            <Metric label="REGISTERED INSTRUMENTS" value={data.instruments.length} detail="Market instruments" />
            <Metric label="ACTIVE ALERTS" value={activeAlerts} detail="Source health alerts" warning={activeAlerts > 0} />
          </div>
        </section>

        <section className="market-grid">
          <div className="panel market-panel">
            <div className="panel-heading">
              <div><div className="eyebrow">MARKET REFERENCE</div><h3>XAUUSD · Gold Spot</h3></div>
              <span className="tag">OBSERVATION DATA</span>
            </div>
            <div className="price-label">LATEST RECORDED PRICE</div>
            <div className="price-value">{latest ? Number(latest.observed_price).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"} <small>{latest?.currency_code || "USD"}</small></div>
            <div className="price-note">Reference observation · Not an executable bid/ask quote</div>
            <div className="market-divider" />
            <div className="market-details">
              <div><span>Price basis</span><strong>{latest?.price_basis || "No data"}</strong></div>
              <div><span>Quality</span><strong>{latest?.quality_status || "—"}</strong></div>
              <div><span>Provider</span><strong>{latest?.provider_name || "—"}</strong></div>
              <div><span>Provider timestamp</span><strong>{date(latest?.provider_updated_at)}</strong></div>
            </div>
            <div className="notice">Historical candles are not yet available in the standardized market database. Technical analysis is therefore not active.</div>
          </div>

          <div className="panel">
            <div className="panel-heading"><div><div className="eyebrow">DATA QUALITY</div><h3>Observation Integrity</h3></div></div>
            <div className="quality-total">{data.observations.length}<small> observations loaded</small></div>
            <Quality label="Valid" value={valid} total={data.observations.length} color="green" />
            <Quality label="Warning" value={warning} total={data.observations.length} color="amber" />
            <Quality label="Pending review" value={pending} total={data.observations.length} color="blue" />
            <div className="quality-foot">Quality counts reflect the latest API response.</div>
          </div>
        </section>

        
        <section className="section historical-section">
          <div className="section-heading">
            <div>
              <div className="eyebrow">HISTORICAL MARKET DATA</div>
              <h3>XAUUSD ? M1 Archive Quality</h3>
            </div>
            <span className="historical-status">
              {historicalQuality ? historicalQuality.quality_status : "LOADING"}
            </span>
          </div>

          {historicalError ? (
            <div className="historical-warning">
              Historical report unavailable: {historicalError}
            </div>
          ) : !historicalQuality ? (
            <div className="historical-panel">Loading historical quality report...</div>
          ) : (
            <>
              <div className="historical-metrics">
                <div className="historical-card">
                  <span>RECORDS ANALYZED</span>
                  <strong>{historicalQuality.records_seen?.toLocaleString()}</strong>
                </div>
                <div className="historical-card">
                  <span>VALID RECORDS</span>
                  <strong>{historicalQuality.valid_records?.toLocaleString()}</strong>
                </div>
                <div className="historical-card">
                  <span>INVALID RECORDS</span>
                  <strong>{historicalQuality.invalid_records?.toLocaleString()}</strong>
                </div>
                <div className="historical-card">
                  <span>FILES READ</span>
                  <strong>{historicalQuality.files_read?.toLocaleString()}</strong>
                </div>
              </div>

              <div className="historical-panel">
                <div className="historical-subheading">ARCHIVE COVERAGE</div>
                <div className="historical-coverage">
                  <div>
                    <span>First timestamp</span>
                    <strong>{historicalQuality.first_timestamp_raw}</strong>
                  </div>
                  <div>
                    <span>Last timestamp</span>
                    <strong>{historicalQuality.last_timestamp_raw}</strong>
                  </div>
                  <div>
                    <span>Symbol / Timeframe</span>
                    <strong>{historicalQuality.symbol} / {historicalQuality.timeframe}</strong>
                  </div>
                  <div>
                    <span>Unreadable files</span>
                    <strong>{historicalQuality.unreadable_files}</strong>
                  </div>
                </div>
              </div>

              <div className="historical-panel">
                <div className="historical-subheading">DATA DISTRIBUTIONS</div>
                <div className="historical-table-wrap">
                  <table className="historical-table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        <th>Min</th>
                        <th>Median</th>
                        <th>Mean</th>
                        <th>P95</th>
                        <th>P99</th>
                        <th>Max</th>
                      </tr>
                    </thead>
                    <tbody>
                      {Object.entries(historicalQuality.distributions || {}).map(
                        ([key, stats]: [string, any]) => (
                          <tr key={key}>
                            <td>{key.replaceAll("_", " ")}</td>
                            <td>{stats.min?.toLocaleString()}</td>
                            <td>{stats.median?.toLocaleString()}</td>
                            <td>{stats.mean?.toLocaleString()}</td>
                            <td>{stats.p95?.toLocaleString()}</td>
                            <td>{stats.p99?.toLocaleString()}</td>
                            <td>{stats.max?.toLocaleString()}</td>
                          </tr>
                        )
                      )}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="historical-bottom-grid">
                <div className="historical-panel">
                  <div className="historical-subheading">QUALITY EVENTS</div>
                  <div className="historical-event">
                    <span>Time gaps</span>
                    <strong>{historicalQuality.gap_seconds?.count ?? 0}</strong>
                  </div>
                  <div className="historical-event">
                    <span>Flat candles</span>
                    <strong>{historicalQuality.issue_counts?.FLAT_CANDLE ?? 0}</strong>
                  </div>
                  <div className="historical-event">
                    <span>Unreadable files</span>
                    <strong>{historicalQuality.unreadable_files}</strong>
                  </div>
                </div>

                <div className="historical-panel">
                  <div className="historical-subheading">DATA LIMITATIONS</div>
                  <div className="historical-warning">
                    Timestamp basis: {historicalQuality.timestamp_basis}
                  </div>
                  <div className="historical-warning">
                    Price basis: {historicalQuality.price_basis}
                  </div>
                  <ul className="historical-limitations">
                    {(historicalQuality.limitations || []).map(
                      (item: string, index: number) => <li key={index}>{item}</li>
                    )}
                  </ul>
                </div>
              </div>
            </>
          )}
        </section>

<section className="section">
          <div className="section-heading">
            <div><div className="eyebrow">MULTI-AGENT INTELLIGENCE</div><h3>Specialist Network <span className="count">08</span></h3></div>
            <span className="muted">Registered identities · Runtime readiness varies</span>
          </div>
          <div className="agent-grid">
            {agents.map(([initials, name, role, id], index) => (
              <div className={`agent-card agent-${index}`} key={id}>
                <div className="agent-avatar">{initials}</div>
                <div className="agent-info"><strong>{name}</strong><span>{role}</span></div>
                <div className="agent-state"><i />{agentStatus(id)}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="section">
          <div className="section-heading">
            <div>
              <div className="eyebrow">CANDLE INTELLIGENCE</div>
              <h3>Amelia Carter · Candle Analyst</h3>
            </div>
            <button
              className="refresh"
              onClick={runAmelia}
              disabled={ameliaLoading}
            >
              {ameliaLoading ? "Analyzing..." : "Run Analysis"}
            </button>
          </div>

          <div className="panel">
            {!ameliaResult && !ameliaLoading && !ameliaError && (
              <Empty text="No Amelia analysis has been executed in this session." />
            )}

            {ameliaLoading && (
              <div className="empty">
                Amelia is retrieving market data and preparing her analysis...
              </div>
            )}

            {ameliaError && (
              <div className="notice">
                Amelia execution error: {ameliaError}
              </div>
            )}

            {ameliaResult && (
              <>
                <div className="market-details">
                  <div>
                    <span>Execution status</span>
                    <strong>{ameliaResult.status}</strong>
                  </div>
                  <div>
                    <span>Duration</span>
                    <strong>{ameliaResult.duration_ms} ms</strong>
                  </div>
                  <div>
                    <span>Run ID</span>
                    <strong>{ameliaResult.run_id}</strong>
                  </div>
                  <div>
                    <span>Execution time</span>
                    <strong>{date(ameliaResult.completed_at)}</strong>
                  </div>
                </div>

                {ameliaResult.output && (
                  <>
                    <div className="market-divider" />
                    <div className="eyebrow">ANALYST SUMMARY</div>
                    <p>{ameliaResult.output.summary}</p>

                    <div className="eyebrow" style={{ marginTop: 20 }}>
                      FINDINGS
                    </div>
                    {ameliaResult.output.findings.map(
                      (item: string, index: number) => (
                        <div className="alert-row" key={index}>
                          <span className="alert-icon">•</span>
                          <div><p>{item}</p></div>
                        </div>
                      )
                    )}

                    <div className="eyebrow" style={{ marginTop: 20 }}>
                      LIMITATIONS
                    </div>
                    {ameliaResult.output.limitations.map(
                      (item: string, index: number) => (
                        <div className="alert-row" key={index}>
                          <span className="alert-icon">!</span>
                          <div><p>{item}</p></div>
                        </div>
                      )
                    )}

                    <div className="eyebrow" style={{ marginTop: 20 }}>
                      EVIDENCE REFERENCES ({ameliaResult.output.evidence.length})
                    </div>
                    {ameliaResult.output.evidence.map(
                      (item: any, index: number) => (
                        <div className="alert-row" key={item.evidence_id || index}>
                          <span className="alert-icon">E</span>
                          <div>
                            <p>{item.description}</p>
                            <small>{date(item.observed_at)}</small>
                          </div>
                        </div>
                      )
                    )}
                  </>
                )}
              </>
            )}
          </div>
        </section>
        <section className="lower-grid">
          <div className="panel">
            <div className="panel-heading"><div><div className="eyebrow">DATA PROVIDERS</div><h3>Source Monitoring</h3></div><span className="count">{data.sources.length}</span></div>
            {data.sources.length === 0 ? <Empty text="No source records returned." /> :
              <div className="table-wrap"><table><thead><tr><th>PROVIDER</th><th>DATASET</th><th>LICENSE</th><th>STATUS</th></tr></thead><tbody>
                {data.sources.slice(0, 7).map((s, i) => <tr key={s.source_id || i}><td>{s.provider_name}</td><td>{s.dataset_name}</td><td>{s.license_status || "—"}</td><td><span className={`status ${s.is_active ? "status-good" : ""}`}>{s.is_active ? "ACTIVE" : "INACTIVE"}</span></td></tr>)}
              </tbody></table></div>}
          </div>
          <div className="panel">
            <div className="panel-heading"><div><div className="eyebrow">SYSTEM EVENTS</div><h3>Active Alerts</h3></div><span className="count">{activeAlerts}</span></div>
            {data.alerts.length === 0 ? <Empty text="No active source health alerts." /> :
              <div className="alert-list">{data.alerts.slice(0, 6).map((a, i) => <div className="alert-row" key={a.alert_id || i}><span className="alert-icon">!</span><div><strong>{a.title}</strong><p>{a.description}</p><small>{date(a.triggered_at)}</small></div><span className="severity">{a.severity}</span></div>)}</div>}
          </div>
        </section>

        <section className="section">
          <div className="section-heading"><div><div className="eyebrow">INTELLIGENCE ENGINE</div><h3>Development Roadmap</h3></div><span className="muted">Current project phase: 02</span></div>
          <div className="roadmap">
            <Roadmap n="01" title="Data Foundation" state="CLOSED" done />
            <Roadmap n="02" title="Intelligence Engine" state="IN PROGRESS" current />
            <Roadmap n="03" title="Multi-Agent Intelligence" state="PLANNED" />
            <Roadmap n="04" title="Chief Intelligence Officer" state="PLANNED" />
            <Roadmap n="05" title="Intelligence Workspace" state="PLANNED" />
            <Roadmap n="06" title="Data Expansion" state="PLANNED" />
            <Roadmap n="07" title="Production & Deployment" state="PLANNED" />
          </div>
        </section>

        <footer>
          <span>GOLD INTELLIGENCE SYSTEM</span>
          <span>Evidence-driven · Point-in-Time · Local-first</span>
          <span>Last update: {date(data.updatedAt)}</span>
        </footer>
        {loading && <div className="loading">Connecting to GIS services…</div>}
        {data.errors.length > 0 && <div className="error-box">{data.errors.join(" · ")}</div>}
      </main>
    </div>
  );
}

function Metric({ label, value, detail, status, warning }: any) {
  return <div className="metric-card"><div className="metric-label">{label}</div><div className="metric-value">{value}</div><div className="metric-detail">{status !== undefined && <i className={status ? "dot good" : "dot bad"} />}{warning && <i className="dot warn" />}{detail}</div></div>;
}

function Quality({ label, value, total, color }: any) {
  const width = total ? `${Math.min(100, value / total * 100)}%` : "0%";
  return <div className="quality-row"><div className="quality-meta"><span>{label}</span><strong>{value}</strong></div><div className="bar"><div className={color} style={{ width }} /></div></div>;
}

function Roadmap({ n, title, state, done, current }: any) {
  return <div className={`road-item ${done ? "done" : ""} ${current ? "current" : ""}`}><div className="road-number">{done ? "✓" : n}</div><div className="road-title">{title}</div><div className="road-state">{state}</div></div>;
}

function Empty({ text }: { text: string }) {
  return <div className="empty">{text}</div>;
}

export default App;
