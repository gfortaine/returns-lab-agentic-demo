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

function Direction({ forward = false }: { forward?: boolean }) {
  return <svg className="direction" viewBox="0 0 20 20" fill="none" stroke="currentColor"
    strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d={forward ? "M3 10h13m-5-5 5 5-5 5" : "m8 5 5 5-5 5"}/>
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
  const contextOrder = stage === "canceled" ? undefined : view?.order;
  const contextItem = stage === "reason" || stage === "condition" ? selectedItem : undefined;
  const hasContext = stage === "intake" || Boolean(contextOrder || contextItem);
  const items = Object.entries(view?.items ?? {});
  const reasons = view?.reasons ?? [];
  const step = stage === "done" ? stages.length : stages.indexOf(stage);
  const activeTitle = stage === "intake" ? tr.startTitle : tr[stage];
  const assistantMessage = {
    intake: tr.startBody,
    item: tr.itemBody,
    reason: tr.reasonBody,
    condition: result?.message,
    review: tr.reviewBody,
    done: tr.doneBody,
    canceled: result?.message,
    handoff: result?.message,
  }[stage];
  const showStageNotice = Boolean(view?.notice && stage !== "canceled" && stage !== "done");
  const confirm = result?.choices.find(choice => choice.action === "confirm");
  const source = result?.intake_source === "vertex_gemini" ? tr.vertex
    : result?.intake_source === "local_model" ? tr.localModel : tr.rules;
  const navigate = <div className="secondary-actions">
    <button type="button" data-testid="change-item" disabled={pending} onClick={() => void send({ action: "change" })}>{tr.change}</button>
    <button type="button" data-testid="cancel-return" disabled={pending} onClick={() => void send({ action: "cancel" })}>{tr.cancel}</button>
  </div>;

  return <div className="site">
    <header className="masthead">
      <div className="brand"><p className="wordmark">Returns Lab</p><p className="demo">{tr.demo}</p></div>
      <label className="language">
        <span className="visually-hidden">{tr.language}</span>
        <select data-testid="locale" value={locale} aria-disabled={pending}
          onChange={event => changeLocale(event.currentTarget.value as Locale)}>
          <option lang="fr" value="fr">Français</option>
          <option lang="en" value="en">English</option>
          <option lang="ja" value="ja">日本語</option>
        </select>
      </label>
    </header>
    <main>
      <section className="desk" aria-labelledby="stage-title" data-stage={stage}>
        <div className="stage-meta">
          <p className="section-label">{tr.title}</p>
          {step >= 0 && <div className="progress">
            <ol aria-label={tr.progress} role="list">
              {tr.steps.map((label, index) => <li key={label} data-passed={index < step}
                aria-current={index === step ? "step" : undefined}><span className="visually-hidden">{label}</span></li>)}
            </ol>
            <span aria-hidden="true">{String(Math.min(step + 1, stages.length)).padStart(2, "0")} / 05</span>
          </div>}
        </div>
        <h1 id="stage-title" ref={heading} tabIndex={-1} data-testid="stage-heading">{activeTitle}</h1>
        <div className="conversation" data-has-context={hasContext}>
          <div className="assistant-turn">
            <span className="avatar" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5"
                strokeLinecap="round" strokeLinejoin="round" focusable="false">
                <path d="M6 4.5h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-7l-4.5 3v-3H6a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Z"/>
                <path d="M8 9h8m-8 3.5h5"/>
              </svg>
            </span>
            <div className="message">
              <p className="speaker">{tr.assistant}</p>
              {assistantMessage && (!showStageNotice || assistantMessage !== result?.message) && <p>{assistantMessage}</p>}
              <div role="status" className="loading">{pending && tr.loading}</div>
              {error && <p role="alert" className="notice">{tr[error]}</p>}
              {showStageNotice && <p role="status" className="notice" data-testid="stage-notice">{result?.message}</p>}
            </div>
          </div>
          {stage === "intake" ? <dl className="order-context">
            <div>
              <dt>{tr.example}</dt>
              <dd><span className="context-value">{tr.sampleItem}</span><span className="context-note">{tr.sampleWindow}</span></dd>
            </div>
          </dl> : hasContext && <dl className="order-context">
            {contextOrder && <div><dt>{tr.order}</dt><dd className="context-value"><bdi>{contextOrder}</bdi></dd></div>}
            {contextItem && <div><dt>{tr.product}</dt><dd className="context-value">{contextItem}</dd></div>}
          </dl>}
          <div className="replies">
            {stage === "intake" && <>
              <button type="button" className="primary" data-testid="start-eligible" disabled={pending}
                onClick={() => void send({ action: "start", value: scenarios.eligible })}>
                {tr.start} <Direction forward/>
              </button>
              <h2 className="other">{tr.other}</h2>
              <div className="choice-list">
                {(["expired", "excluded"] as const).map(key => <button type="button" className="choice"
                  data-testid={`start-${key}`} key={key} disabled={pending}
                  onClick={() => void send({ action: "start", value: scenarios[key] })}>
                  <span><strong>{tr[key]}</strong><span className="choice-note">{tr[`${key}Body`]}</span></span>
                  <Direction/>
                </button>)}
              </div>
            </>}
            {stage === "item" && (items.length ? <div className="choice-list">
              {items.map(([id, label]) => <button type="button" className="choice"
                data-testid={`select-item-${id}`} key={id} disabled={pending}
                onClick={() => void send({ action: "item", value: id })}>
                <span><strong>{label}</strong><bdi className="choice-note">{id}</bdi></span>
                <Direction/>
              </button>)}
            </div> : <p className="empty">{tr.emptyItems}</p>)}
            {stage === "reason" && <>
              {reasons.length ? <div className="choice-list">
                {reasons.map(reason => <button type="button" className="choice" data-testid={`reason-${reason.key}`}
                  key={reason.key} disabled={pending} onClick={() => void send({ message: reason.value })}>
                  <span>{reason.label}</span><Direction/>
                </button>)}
              </div> : <p className="empty">{tr.emptyReasons}</p>}
              {navigate}
            </>}
            {stage === "condition" && <>
              <div className="decision">
                <button type="button" className="primary" data-testid="condition-yes" disabled={pending}
                  onClick={() => void send({ action: "condition_ok" })}>{tr.yes}<Direction forward/></button>
                <button type="button" className="outline" data-testid="condition-no" disabled={pending}
                  onClick={() => void send({ action: "condition_no" })}>{tr.no}</button>
              </div>
              {navigate}
            </>}
            {stage === "review" && <>
              <dl className="review">
                <div><dt>{tr.product}</dt><dd>{selectedItem}</dd></div>
                <div><dt>{tr.reasonLabel}</dt><dd>{view?.reason}</dd></div>
                <div><dt>{tr.conditionLabel}</dt><dd>{tr.attested}</dd></div>
              </dl>
              {confirm && <button type="button" className="primary" data-testid="confirm-return" disabled={pending}
                onClick={() => void send(confirm)}>{tr.confirm}<Direction forward/></button>}
              {navigate}
            </>}
            {stage === "done" && <dl className="receipt">
              <dt>{tr.receipt}</dt><dd><bdi data-testid="return-reference">{result?.return_id}</bdi></dd>
            </dl>}
            {["done", "item", "canceled", "handoff"].includes(stage) &&
              <div className="secondary-actions"><button type="button" data-testid="choose-another-order"
                disabled={pending} onClick={restart}>{tr.reset}</button></div>}
          </div>
        </div>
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
