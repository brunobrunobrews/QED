import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { MathText } from './MathText';

interface DbTableMeta {
  name: string;
  rows: number;
  columns?: string[];
  custom?: boolean;
}

interface LooseDbPanelProps {
  projectId: string;
  running: boolean;
  dbSummary: {
    exists?: boolean;
    tables?: { name: string; rows: number }[];
    total_rows?: number;
    updated_at?: number;
    size_bytes?: number;
  };
}

function fmtBytes(n: number): string {
  if (!n) return '0 B';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

const COLLAPSE_KEY = 'qed.workspaceDb.collapsed';

/** The panel starts collapsed while the database is empty; once the user opens
 *  or closes it, that choice is remembered across projects and reloads. */
function useCollapsed(empty: boolean): [boolean, () => void] {
  const [choice, setChoice] = useState<boolean | null>(() => {
    const v = window.localStorage.getItem(COLLAPSE_KEY);
    return v === null ? null : v === '1';
  });
  const collapsed = choice ?? empty;
  const toggle = () => {
    const next = !collapsed;
    window.localStorage.setItem(COLLAPSE_KEY, next ? '1' : '0');
    setChoice(next);
  };
  return [collapsed, toggle];
}

function CollapseButton({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      className="btn-pill ldb-btn ldb-collapse"
      onClick={onToggle}
      aria-expanded={!collapsed}
      title={collapsed ? 'Show the workspace database' : 'Minimize the workspace database'}
    >
      {collapsed ? '▸ Show' : '▾ Hide'}
    </button>
  );
}

export function LooseDbPanel({ projectId, running, dbSummary }: LooseDbPanelProps) {
  const [collapsed, toggleCollapsed] = useCollapsed(!dbSummary?.total_rows);
  const [selectedTable, setSelectedTable] = useState('');
  const [query, setQuery] = useState('');
  const [showSchema, setShowSchema] = useState(false);
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [expandedRow, setExpandedRow] = useState<number | null>(null);

  const load = useCallback(
    async (tbl: string, q: string) => {
      if (!projectId) return;
      setLoading(true);
      try {
        const res = await api.getDb(projectId, tbl, q, 80);
        setData(res);
        if (!tbl && res.active_table) {
          setSelectedTable(res.active_table);
        }
      } catch {
        /* ignore transient read errors */
      } finally {
        setLoading(false);
      }
    },
    [projectId],
  );

  // Reset on project switch
  useEffect(() => {
    setSelectedTable('');
    setQuery('');
    setExpandedRow(null);
    setShowSchema(false);
  }, [projectId]);

  // Auto-refresh whenever workspace.db or WAL changes over WebSocket, or user switches table/search
  useEffect(() => {
    if (!dbSummary?.exists || collapsed) {
      if (!dbSummary?.exists) setData(null);
      return;
    }
    const timer = window.setTimeout(() => {
      load(selectedTable, query);
    }, query ? 140 : 0);
    return () => window.clearTimeout(timer);
  }, [projectId, dbSummary?.exists, dbSummary?.updated_at, dbSummary?.total_rows, selectedTable, query, load, collapsed]);

  if (!dbSummary?.exists) {
    return (
      <div className="ldb-box">
        <div className="ldb-head">
          <div className="ldb-title">
            <span className="sub-cap" style={{ margin: 0 }}>
              Shared SQLite Workspace DB
            </span>
            <span className="badge">Not initialized yet</span>
          </div>
          <CollapseButton collapsed={collapsed} onToggle={toggleCollapsed} />
        </div>
        {collapsed ? null : <div className="ldb-empty">
          <code>loose/workspace.db</code> initializes automatically when the session starts. Starter tables (<code>kv</code>,{' '}
          <code>messages</code>, <code>notes</code>, <code>experiments</code>) and any custom tables created by the prover or
          subagents will stream live here.
        </div>}
      </div>
    );
  }

  const tables: DbTableMeta[] = data?.tables ?? dbSummary.tables ?? [];
  const activeTable: string = data?.active_table || selectedTable || tables[0]?.name || '';
  const columns: string[] = data?.columns ?? [];
  const rows: Record<string, any>[] = data?.rows ?? [];
  const totalRows: number = data?.total_rows ?? dbSummary.total_rows ?? 0;
  const sizeBytes: number = data?.size_bytes ?? dbSummary.size_bytes ?? 0;

  if (collapsed) {
    return (
      <div className="ldb-box collapsed">
        <div className="ldb-head">
          <div className="ldb-title">
            <span className="sub-cap" style={{ margin: 0 }}>
              Workspace SQLite DB
            </span>
            <span className={`badge ${running ? 'ok' : ''}`}>
              <i />
              {totalRows ? `${totalRows} rows` : 'empty'}
            </span>
            {sizeBytes > 0 ? <span className="mono dim">{fmtBytes(sizeBytes)}</span> : null}
          </div>
          <CollapseButton collapsed={collapsed} onToggle={toggleCollapsed} />
        </div>
      </div>
    );
  }

  return (
    <div className="ldb-box">
      <div className="ldb-head">
        <div className="ldb-title">
          <span className="sub-cap" style={{ margin: 0 }}>
            Workspace SQLite DB
          </span>
          <span className={`badge ${running ? 'ok' : ''}`}>
            <i />
            {running ? 'Live watching' : `${totalRows} rows`}
          </span>
          {sizeBytes > 0 ? <span className="mono dim">{fmtBytes(sizeBytes)}</span> : null}
        </div>
        <div className="ldb-acts">
          <input
            className="ldb-search"
            value={query}
            onChange={(e) => {
              setQuery(e.currentTarget.value);
              setExpandedRow(null);
            }}
            placeholder="Filter rows…"
          />
          <button
            type="button"
            className={`btn-pill ldb-btn${showSchema ? ' accent' : ''}`}
            onClick={() => setShowSchema((v) => !v)}
            title="Show CREATE TABLE SQL schema"
          >
            Schema
          </button>
          <button
            type="button"
            className="btn-pill ldb-btn"
            onClick={() => load(activeTable, query)}
            disabled={loading}
            title="Refresh active table"
          >
            {loading ? '…' : 'Refresh'}
          </button>
          <CollapseButton collapsed={collapsed} onToggle={toggleCollapsed} />
        </div>
      </div>

      <div className="ldb-tabs">
        {tables.map((t) => {
          const on = activeTable === t.name;
          return (
            <button
              key={t.name}
              type="button"
              className={`ldb-tab${on ? ' on' : ''}${t.custom ? ' custom' : ''}`}
              onClick={() => {
                setSelectedTable(t.name);
                setExpandedRow(null);
              }}
              title={t.custom ? `Custom table (${t.rows} rows)` : `Starter table (${t.rows} rows)`}
            >
              {t.custom ? <i className="ldb-dot" /> : null}
              <span className="mono">{t.name}</span>
              <span className="ldb-cnt">{t.rows}</span>
            </button>
          );
        })}
      </div>

      {showSchema && data?.schema_sql ? <pre className="ldb-schema selectable">{data.schema_sql}</pre> : null}

      {!rows.length ? (
        <div className="ldb-empty">
          {query
            ? `No rows in "${activeTable}" match "${query}".`
            : `Table "${activeTable}" is empty. Rows written by the prover or subagents appear here live.`}
        </div>
      ) : (
        <div className="ldb-table-wrap">
          <table className="ldb-table">
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, idx) => {
                const isOpen = expandedRow === idx;
                return (
                  <tr
                    key={idx}
                    className={isOpen ? 'on' : undefined}
                    onClick={() => setExpandedRow((cur) => (cur === idx ? null : idx))}
                    title="Click row to inspect full cell contents"
                  >
                    {columns.map((c) => {
                      const val = row[c];
                      const s = val === null || val === undefined ? '—' : String(val);
                      return (
                        <td key={c} className={c === 'id' || c === 'ts' || c === 'updated_at' ? 'mono dim' : undefined}>
                          <div className="ldb-cell">{s}</div>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {expandedRow !== null && rows[expandedRow] ? (
        <div className="ldb-detail">
          <div className="ldb-det-head">
            <span className="mono dim">
              {activeTable} · row #{expandedRow + 1}
            </span>
            <button
              type="button"
              className="btn-icon"
              style={{ width: '1.5rem', height: '1.5rem' }}
              aria-label="Close row detail"
              onClick={() => setExpandedRow(null)}
            >
              ×
            </button>
          </div>
          <div className="ldb-det-grid">
            {columns.map((c) => {
              const val = rows[expandedRow][c];
              const s = val === null || val === undefined ? '—' : String(val);
              return (
                <div key={c} className="ldb-det-row">
                  <span className="mono dim ldb-dk">{c}</span>
                  <div className="ldb-dv selectable">
                    <MathText text={s} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
