import './skeleton.css';

export function Sk({
  w = '100%',
  h = '0.85rem',
  pill = false,
  circle = false,
}: {
  w?: string | number;
  h?: string | number;
  pill?: boolean;
  circle?: boolean;
}) {
  return (
    <span
      className={`sk-box${pill ? ' sk-pill' : ''}${circle ? ' sk-circle' : ''}`}
      style={{ width: w, height: h }}
      aria-hidden="true"
    />
  );
}

export function SidebarListSkeleton() {
  return (
    <div className="sk-stack" style={{ padding: '0.25rem 0.1rem' }} role="status" aria-label="Loading projects">
      {[82, 68, 90, 74, 60].map((pct, i) => (
        <div key={i} className="sk-sb-item">
          <Sk w={`${pct}%`} h="0.82rem" />
          <Sk w="48%" h="0.62rem" />
        </div>
      ))}
    </div>
  );
}

export function WorkspaceSkeleton({ title }: { title?: string }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }} role="status" aria-label="Loading project">
      <div className="sk-topbar">
        <div className="sk-row">
          {title ? (
            <strong
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '1.02rem',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                maxWidth: '18rem',
              }}
            >
              {title}
            </strong>
          ) : (
            <Sk w="13rem" h="1.05rem" />
          )}
          <Sk w="4.8rem" h="1.3rem" pill />
        </div>
        <div className="sk-row">
          <Sk w="19rem" h="2rem" pill />
        </div>
        <div className="sk-row">
          <Sk w="4.5rem" h="2rem" pill />
          <Sk w="2rem" h="2rem" circle />
        </div>
      </div>

      <div className="sk-workspace">
        {/* Stage bar skeleton */}
        <div className="sk-card" style={{ padding: '0.75rem 1rem' }}>
          <div className="sk-row" style={{ justifyContent: 'space-between' }}>
            <Sk w="35%" h="0.9rem" />
            <Sk w="22%" h="0.78rem" />
          </div>
          <Sk w="100%" h="0.42rem" pill />
        </div>

        {/* Hero / Editorial Brief skeleton */}
        <div className="sk-card">
          <Sk w="12rem" h="0.68rem" />
          <Sk w="62%" h="1.45rem" />
          <Sk w="84%" h="0.85rem" />
          <div className="sk-grid" style={{ marginTop: '0.35rem' }}>
            <div className="sk-card" style={{ background: 'var(--bg)' }}>
              <Sk w="55%" h="0.8rem" />
              <div className="sk-row">
                <Sk w="4.5rem" h="1.4rem" pill />
                <Sk w="3.5rem" h="1.4rem" pill />
                <Sk w="3.5rem" h="1.4rem" pill />
              </div>
            </div>
            <div className="sk-card" style={{ background: 'var(--bg)' }}>
              <Sk w="50%" h="0.8rem" />
              <div className="sk-row">
                <Sk w="4.5rem" h="1.4rem" pill />
                <Sk w="3.5rem" h="1.4rem" pill />
              </div>
            </div>
          </div>
        </div>

        {/* Cards grid skeleton */}
        <div className="sk-grid">
          {[0, 1, 2].map((i) => (
            <div key={i} className="sk-card">
              <div className="sk-row" style={{ justifyContent: 'space-between' }}>
                <Sk w="6rem" h="1.15rem" pill />
                <Sk w="5.5rem" h="1.45rem" pill />
              </div>
              <Sk w="78%" h="1rem" />
              <Sk w="100%" h="0.78rem" />
              <Sk w="88%" h="0.78rem" />
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function ResearchMapSkeleton() {
  return (
    <div className="sk-stack" style={{ padding: '0.25rem 0' }} role="status" aria-label="Loading Research Map">
      <div className="sk-card">
        <Sk w="11rem" h="0.68rem" />
        <Sk w="58%" h="1.35rem" />
        <Sk w="76%" h="0.82rem" />
        <div className="sk-row" style={{ gap: '1.2rem', marginTop: '0.2rem' }}>
          <Sk w="4.5rem" h="1.6rem" />
          <Sk w="4.5rem" h="1.6rem" />
          <Sk w="4.5rem" h="1.6rem" />
        </div>
      </div>
      <div className="sk-grid">
        {[0, 1, 2].map((i) => (
          <div key={i} className="sk-card">
            <div className="sk-row" style={{ justifyContent: 'space-between' }}>
              <Sk w="5rem" h="1.1rem" pill />
              <Sk w="5.2rem" h="1.4rem" pill />
            </div>
            <Sk w="80%" h="0.95rem" />
            <Sk w="95%" h="0.75rem" />
            <Sk w="72%" h="0.75rem" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function ResearchListSkeleton() {
  return (
    <div className="sk-stack" style={{ padding: '0.9rem 1rem' }} role="status" aria-label="Loading research items">
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="sk-card" style={{ padding: '0.8rem 0.95rem' }}>
          <div className="sk-row" style={{ justifyContent: 'space-between' }}>
            <Sk w="42%" h="0.76rem" />
            <Sk w="4.2rem" h="1.05rem" pill />
          </div>
          <Sk w="86%" h="0.92rem" />
        </div>
      ))}
    </div>
  );
}

export function FlowCanvasSkeleton() {
  return (
    <div
      style={{
        height: '100%',
        minHeight: '22rem',
        padding: '0.85rem 1rem',
        display: 'flex',
        flexDirection: 'column',
        gap: '0.9rem',
      }}
      role="status"
      aria-label="Loading Flow visualization"
    >
      <div className="sk-row">
        <Sk w="9rem" h="1.8rem" pill />
        <Sk w="6.5rem" h="1.8rem" pill />
        <Sk w="5.5rem" h="1.8rem" pill />
      </div>
      <div
        style={{
          flex: 1,
          borderRadius: '0.75rem',
          border: '1px solid var(--border-subtle)',
          background: 'var(--bg)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          gap: '2rem',
        }}
      >
        <Sk w="4.2rem" h="4.2rem" circle />
        <Sk w="5.5rem" h="5.5rem" circle />
        <Sk w="4.2rem" h="4.2rem" circle />
      </div>
    </div>
  );
}

export function ThreadDrawerSkeleton() {
  return (
    <div className="sk-stack" style={{ padding: '0.85rem' }} role="status" aria-label="Loading thread replies">
      {[0, 1, 2].map((i) => (
        <div key={i} className="sk-row" style={{ alignItems: 'flex-start' }}>
          <Sk w="1.65rem" h="1.65rem" />
          <div className="sk-stack" style={{ flex: 1, gap: '0.35rem' }}>
            <Sk w="45%" h="0.75rem" />
            <Sk w="96%" h="0.78rem" />
            <Sk w="74%" h="0.78rem" />
          </div>
        </div>
      ))}
    </div>
  );
}
