import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { copy, type Locale } from "./copy";

type Choice = { action: string; value?: string };
type Stage = "intake" | "item" | "reason" | "condition" | "review" | "done" | "handoff";
type Result = {
  session: string | null;
  locale: Locale;
  stage: Stage;
  message: string;
  choices: Choice[];
  intake_source: string;
  return_id?: string;
  view: {
    notice: string | null;
    order?: string;
    market?: string;
    items?: Record<string, string>;
    item?: string;
    reason?: string;
    reasons?: { key: string; value: string; label: string }[];
  };
};
type Request = { action?: string; value?: string; message?: string };

const scenarios = {
  eligible: "LAB-NORTH-7101",
  expired: "LAB-NORTH-7103",
  excluded: "LAB-COAST-8201",
};
const stages = ["intake", "item", "reason", "condition", "review"];

function Textile() {
  return <svg className="textile" viewBox="0 0 420 250" aria-hidden="true" focusable="false">
    <defs>
      <pattern id="warp" width="5" height="7" patternUnits="userSpaceOnUse">
        <path d="M1 0v7m3-7v7" stroke="#f7efdc" strokeOpacity=".28" strokeWidth=".65"/>
        <path d="M0 2.5h5m-5 3h5" stroke="#293d30" strokeOpacity=".42" strokeWidth=".8"/>
      </pattern>
      <pattern id="selvedge" width="6" height="6" patternUnits="userSpaceOnUse">
        <path d="M0 2h3m1 3h2" stroke="#f7efdc" strokeOpacity=".55" strokeWidth=".8"/>
      </pattern>
      <path id="swatch" d="M-36 17C49 65 132 59 208 40c85-21 162-24 246 9v167c-100-55-170-50-254-30C109 208 35 213-36 180Z"/>
      <clipPath id="cloth"><use href="#swatch"/></clipPath>
    </defs>
    <path d="M0 214c83 34 174-4 242-9 62-4 113 8 178 37" fill="none" stroke="#bcc3a2" strokeOpacity=".45" strokeDasharray="2 5"/>
    <g transform="rotate(-12 210 125)">
      <use href="#swatch" fill="#a4a985"/>
      <g clipPath="url(#cloth)">
        <path d="M-40 56c92 46 167 34 255 16 90-20 161-19 236 13v25c-81-31-153-25-232-9-87 18-166 30-259-14Z" fill="#e8dbc0"/>
        <path d="M-40 116c82 40 169 36 261 11 83-21 162-12 230 19v35c-93-42-145-40-223-21-102 25-171 34-268-9Z" fill="#354f3e"/>
        <path d="M-35 89c104 43 178 28 251 11s147-20 227 12M-35 166c95 41 178 21 267-2s156-8 211 19" fill="none" stroke="#ebe0c4" strokeWidth="2"/>
        <use href="#swatch" fill="url(#warp)"/>
        <use href="#swatch" fill="none" stroke="#ded6b9" strokeWidth="8"/>
        <use href="#swatch" fill="none" stroke="url(#selvedge)" strokeWidth="17"/>
      </g>
    </g>
    <path d="M21 26h25M21 26v16m353 185h25m0-16v16" fill="none" stroke="#e8dbc0" strokeOpacity=".65"/>
  </svg>;
}

function ReturnsDesk() {
  const [locale, setLocale] = useState<Locale>("fr");
  const [result, setResult] = useState<Result | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<"error" | "expiredSession" | null>(null);
  const guard = useRef(false);
  const focusNext = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const tr = copy[locale];
  const stage = result?.view.notice === "canceled" ? "canceled" : result?.stage ?? "intake";
  const view = result?.view;

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = `${tr.title} | Returns Lab`;
  }, [locale, tr.title]);
  useEffect(() => {
    if (focusNext.current && !pending) {
      focusNext.current = false;
      heading.current?.focus();
    }
  }, [result, pending]);

  async function send(request: Request, language = locale) {
    if (guard.current) return;
    guard.current = true;
    setPending(true);
    setError(null);
    const session = request.action === "start" ? null : result?.session;
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, session, locale: language }),
      });
      if (!response.ok) throw new Error("Return request failed");
      const next: Result = await response.json();
      if (session && next.session !== session) {
        focusNext.current = true;
        setResult(null);
        setError("expiredSession");
      } else {
        focusNext.current = request.action !== "present";
        setResult(next);
      }
      setLocale(next.locale);
    } catch {
      setError("error");
    } finally {
      guard.current = false;
      setPending(false);
    }
  }

  function changeLocale(language: Locale) {
    if (guard.current || language === locale) return;
    if (result?.session) {
      void send({ action: "present" }, language);
    } else {
      setLocale(language);
    }
  }

  function restart() {
    if (guard.current) return;
    focusNext.current = true;
    setResult(null);
    setError(null);
  }

  const selectedItem = view?.item ? view.items?.[view.item] : undefined;
  const step = stage === "done" ? stages.length : stages.indexOf(stage);
  const activeTitle = stage === "intake" ? tr.startTitle : tr[stage];
  const confirm = result?.choices.find(choice => choice.action === "confirm");
  const source = result?.intake_source === "vertex_gemini" ? tr.vertex
    : result?.intake_source === "local_model" ? tr.localModel : tr.rules;
  const navigate = <div className="secondary-actions">
    <button type="button" data-testid="change-item" disabled={pending} onClick={() => void send({ action: "change" })}>{tr.change}</button>
    <button type="button" data-testid="cancel-return" disabled={pending} onClick={() => void send({ action: "cancel" })}>{tr.cancel}</button>
  </div>;

  return <div className="site">
    <header className="masthead">
      <div><p className="wordmark">Returns Lab</p><p className="edition">{tr.edition}</p></div>
      <label className="language">
        <span>{tr.language}</span>
        <select data-testid="locale" value={locale} aria-label={tr.language} aria-disabled={pending}
          onChange={event => changeLocale(event.currentTarget.value as Locale)}>
          <option lang="fr" value="fr">Français</option>
          <option lang="en" value="en">English</option>
          <option lang="ja" value="ja">日本語</option>
        </select>
      </label>
    </header>
    <main className="spread">
      <div className="cover">
        <div><p className="kicker">{tr.title}</p><h1>{tr.hero}</h1><p className="intro">{tr.intro}</p></div>
        <figure><Textile/><figcaption>{tr.textile}</figcaption></figure>
      </div>
      <section className="desk" aria-labelledby="stage-title" data-stage={stage}>
        {step >= 0 && <ol className="progress" aria-label={tr.progress}>
          {tr.steps.map((label, index) => <li key={index} data-passed={index < step}
            aria-current={index === step ? "step" : undefined}>{label}</li>)}
        </ol>}
        <h2 id="stage-title" ref={heading} tabIndex={-1} data-testid="stage-heading">{activeTitle}</h2>
        {view?.order && stage !== "canceled" && <p className="order-line">{tr.order} <bdi>{view.order}</bdi></p>}
        <div role="status" className="loading">{pending && tr.loading}</div>
        {error && <p role="alert" className="notice">{tr[error]}</p>}
        {view?.notice && stage !== "canceled" && stage !== "done" &&
          <p role="status" className="notice" data-testid="stage-notice">{result?.message}</p>}

        {stage === "intake" && <>
          <p className="lede">{tr.startBody}</p>
          <div className="featured">
            <p className="kicker">{tr.eligible}</p>
            <p>{tr.eligibleBody}</p>
            <button type="button" className="primary" data-testid="start-eligible" disabled={pending}
              onClick={() => void send({ action: "start", value: scenarios.eligible })}>
              {tr.start} <span aria-hidden="true">↗</span>
            </button>
          </div>
          <h3 className="other">{tr.other}</h3>
          <div className="alternatives">
            {(["expired", "excluded"] as const).map(key => <button type="button" className="card"
              data-testid={`start-${key}`} key={key} disabled={pending}
              onClick={() => void send({ action: "start", value: scenarios[key] })}>
              <strong>{tr[key]}</strong><span>{tr[`${key}Body`]}</span>
            </button>)}
          </div>
        </>}
        {stage === "item" && <div className="choice-grid">
          {Object.entries(view?.items ?? {}).map(([id, label]) => <button type="button" className="card"
            data-testid={`select-item-${id}`} key={id} disabled={pending}
            onClick={() => void send({ action: "item", value: id })}>
            <strong>{label}</strong><bdi>{id}</bdi>
          </button>)}
        </div>}
        {stage === "reason" && <>
          <p className="current-item">{selectedItem}</p>
          <div className="choice-grid">
            {view?.reasons?.map(reason => <button type="button" className="card" data-testid={`reason-${reason.key}`}
              key={reason.key} disabled={pending} onClick={() => void send({ message: reason.value })}>{reason.label}</button>)}
          </div>
          {navigate}
        </>}
        {stage === "condition" && <>
          <p className="current-item">{selectedItem}</p>
          <p className="lede">{result?.message}</p>
          <div className="decision">
            <button type="button" className="primary" data-testid="condition-yes" disabled={pending}
              onClick={() => void send({ action: "condition_ok" })}>{tr.yes}</button>
            <button type="button" className="card" data-testid="condition-no" disabled={pending}
              onClick={() => void send({ action: "condition_no" })}>{tr.no}</button>
          </div>
          {navigate}
        </>}
        {stage === "review" && <>
          <p className="lede">{tr.reviewBody}</p>
          <dl className="review">
            <div><dt>{tr.product}</dt><dd>{selectedItem}</dd></div>
            <div><dt>{tr.reasonLabel}</dt><dd>{view?.reason}</dd></div>
            <div><dt>{tr.conditionLabel}</dt><dd>{tr.attested}</dd></div>
          </dl>
          {confirm && <button type="button" className="primary" data-testid="confirm-return" disabled={pending}
            onClick={() => void send(confirm)}>{tr.confirm}</button>}
          {navigate}
        </>}
        {stage === "done" && <>
          <dl className="receipt"><dt>{tr.receipt}</dt><dd><bdi data-testid="return-reference">{result?.return_id}</bdi></dd></dl>
          <h3>{tr.next}</h3><p className="lede">{tr.doneBody}</p>
        </>}
        {(stage === "canceled" || stage === "handoff") && <p className="lede">{result?.message}</p>}
        {["done", "item", "canceled", "handoff"].includes(stage) &&
          <div className="secondary-actions"><button type="button" data-testid="choose-another-order"
            disabled={pending} onClick={restart}>{tr.reset}</button></div>}
      </section>
    </main>
    <footer>
      <p>{tr.privacy}</p>
      <details>
        <summary>{tr.diagnostics}</summary>
        <dl>
          {result && <div><dt>{tr.source}</dt><dd>{source}</dd></div>}
          <div><dt>{tr.policy}</dt><dd>{tr.policyBody}</dd></div>
          <div><dt>{tr.confirmation}</dt><dd>{tr.confirmationBody}</dd></div>
        </dl>
      </details>
    </footer>
  </div>;
}

const container = document.getElementById("root");
if (!container) throw new Error("Missing root");
createRoot(container).render(<ReturnsDesk/>);
