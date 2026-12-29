import React from "react";

// The full report on the success page, the same content as the PDF.
// Everything is plain text from the API, rendered without HTML injection.

const list = value => (Array.isArray(value) ? value.filter(Boolean) : []);

function Section({ id, kicker, title, children }) {
  return (
    <section className="report-section" id={id}>
      {kicker && <div className="eyebrow">{kicker}</div>}
      <h2 className="serif">{title}</h2>
      {children}
    </section>
  );
}

function Card({ tone, label, children }) {
  if (!children) return null;
  return (
    <div className={`report-card ${tone}`}>
      <div className="report-card-label">{label}</div>
      <p>{children}</p>
    </div>
  );
}

function Feature({ feature, index, L }) {
  return (
    <article className="report-feature">
      <header>
        <span className="report-number serif">{String(index).padStart(2, "0")}</span>
        <h3 className="serif">{feature.name}</h3>
        {feature.confidence && <span className="report-confidence mono">{L.confidence}: {L[`conf_${feature.confidence}`] || feature.confidence}</span>}
      </header>
      {feature.observation && <p className="report-observed"><strong>{L.observed}:</strong> {feature.observation}</p>}
      {feature.meaning && <p>{feature.meaning}</p>}
      {list(feature.lenses).length > 0 && (
        <dl className="report-lenses">
          {list(feature.lenses).map((lens, i) => (
            <div key={i}><dt>{lens.tradition}</dt><dd>{lens.insight}</dd></div>
          ))}
        </dl>
      )}
      <div className="report-cards">
        <Card tone="gift" label={L.gift}>{feature.gift}</Card>
        <Card tone="challenge" label={L.challenge}>{feature.challenge}</Card>
      </div>
      <Card tone="step" label={L.today_step}>{feature.today_step}</Card>
      {feature.affirmation && <blockquote className="serif">“{feature.affirmation}”</blockquote>}
    </article>
  );
}

export default function Report({ analysis, labels = {} }) {
  if (!analysis) return null;
  const L = labels;
  const features = list(analysis.features);
  const symmetry = analysis.symmetry || {};
  const micro = analysis.micro_expressions || {};
  const first = analysis.first_impression || {};
  const archetype = analysis.archetype || {};
  const shape = analysis.face_shape || {};
  const areas = list(analysis.life_areas);
  const plan = list(analysis.plan_7_days);
  const letter = String(analysis.letter || "").split("\n").filter(Boolean);

  // Reports written before the new format only carry a summary.
  if (!features.length) {
    return analysis.executive_summary ? (
      <section className="report-preview"><div className="eyebrow">{L.summary}</div><p>{analysis.executive_summary}</p></section>
    ) : null;
  }

  return (
    <div className="report" data-testid="report">
      {archetype.name && (
        <div className="report-hero">
          <div className="eyebrow">{L.archetype}</div>
          <p className="report-archetype serif">{archetype.name}</p>
        </div>
      )}
      <nav className="report-toc" aria-label={L.contents}>
        {[["summary", L.summary], ["features", L.features], ["symmetry", L.symmetry], ["life", L.life_areas], ["plan", L.plan]]
          .map(([id, title]) => <a key={id} href={`#${id}`}>{title}</a>)}
      </nav>

      {letter.length > 0 && (
        <Section id="letter" title={L.letter}>{letter.map((p, i) => <p key={i}>{p}</p>)}</Section>
      )}

      <Section id="summary" title={L.summary}>
        <p className="report-lead serif">{analysis.executive_summary}</p>
        {analysis.image_quality?.notes && <p className="report-small">{L.photo_quality}: {analysis.image_quality.notes}</p>}
      </Section>

      {(archetype.essence || shape.meaning) && (
        <Section id="archetype" title={L.archetype}>
          {archetype.essence && <p>{archetype.essence}</p>}
          {shape.meaning && <>
            <h3 className="serif">{L.face_shape}{shape.element ? ` · ${shape.element}` : ""}</h3>
            {shape.observation && <p className="report-observed"><strong>{L.observed}:</strong> {shape.observation}</p>}
            <p>{shape.meaning}</p>
          </>}
        </Section>
      )}

      <Section id="features" title={L.features}>
        {L.how_to_read && <p className="report-small">{L.how_to_read}</p>}
        {features.map((feature, i) => <Feature key={feature.key || i} feature={feature} index={i + 1} L={L} />)}
      </Section>

      {(symmetry.reading || symmetry.index) && (
        <Section id="symmetry" title={L.symmetry}>
          {symmetry.index && (
            <div className="report-gauge" role="img" aria-label={`${L.symmetry_index}: ${symmetry.index} / 100`}>
              <div className="report-gauge-value serif">{symmetry.index}<span>/100</span></div>
              <div className="report-gauge-bar"><span className="typical" /><i style={{ insetInlineStart: `${Math.max(0, Math.min(100, (symmetry.index - 50) * 2))}%` }} /></div>
              <p className="report-small">{L.symmetry_note}</p>
            </div>
          )}
          {symmetry.reading && <p>{symmetry.reading}</p>}
          {list(symmetry.exercises).length > 0 && <h3 className="serif">{L.exercises}</h3>}
          {list(symmetry.exercises).map((exercise, i) => (
            <Card key={i} tone="step" label={[exercise.name, exercise.duration].filter(Boolean).join(" · ")}>{exercise.how}</Card>
          ))}
        </Section>
      )}

      {(micro.meaning || first.reading) && (
        <Section id="micro" title={L.micro}>
          {micro.observation && <p className="report-observed"><strong>{L.observed}:</strong> {micro.observation}</p>}
          {micro.meaning && <p>{micro.meaning}</p>}
          <Card tone="step" label={L.practice}>{micro.practice}</Card>
          {first.reading && <>
            <h3 className="serif">{L.first_impression}</h3>
            <p>{first.reading}</p>
            <Card tone="gift" label={L.tip}>{first.tip}</Card>
          </>}
        </Section>
      )}

      {areas.length > 0 && (
        <Section id="life" title={L.life_areas}>
          <div className="report-areas">
            {areas.map((area, i) => (
              <article key={i} className="report-area">
                <h3 className="serif">{area.title}</h3>
                <p>{area.insight}</p>
                {list(area.practices).length > 0 && <ul>{list(area.practices).map((p, j) => <li key={j}>{p}</li>)}</ul>}
              </article>
            ))}
          </div>
        </Section>
      )}

      {plan.length > 0 && (
        <Section id="plan" title={L.plan}>
          <ol className="report-plan">
            {plan.map(day => (
              <li key={day.day}><span className="mono">{L.day} {day.day}</span><strong>{day.focus}</strong><p>{day.action}</p></li>
            ))}
          </ol>
        </Section>
      )}

      {analysis.closing_message && (
        <section className="report-closing">
          <div className="eyebrow">{L.closing}</div>
          <p className="serif">{analysis.closing_message}</p>
        </section>
      )}
      {analysis.disclaimer && <p className="report-small report-disclaimer"><strong>{L.limitations}:</strong> {analysis.disclaimer}</p>}
    </div>
  );
}
