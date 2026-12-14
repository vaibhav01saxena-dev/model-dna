interface PlannedFeatureNoticeProps {
  targetPhase: string;
  backendDependency: string;
}

export function PlannedFeatureNotice({
  targetPhase,
  backendDependency,
}: PlannedFeatureNoticeProps) {
  return (
    <section className="notice-banner" aria-label="Future development phase notice">
      <h2 className="notice-banner-title">
        Not Implemented in Phase 1 — Reserved for {targetPhase}
      </h2>
      <p className="notice-banner-text">
        This workspace view is a foundational navigation shell. No model calls,
        scoring pipelines, or synthetic benchmark records are executed or
        simulated here. Backend module target:{' '}
        <code className="mono">{backendDependency}</code>.
      </p>
    </section>
  );
}
