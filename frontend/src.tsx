import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { copy, type Locale } from "./copy";
import { Studio, type Look } from "./Studio";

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
    items?: Record<string, string>;
    variants?: Record<string, string>;
    item?: string | null;
    reason?: string;
    reasons?: { key: string; value: string; label: string }[];
  };
};
type Request = Choice | { message: string; action?: never };

const scenarios = [
  { key: "eligible", order: "LAB-NORTH-7101", look: "polo" },
  { key: "expired", order: "LAB-NORTH-7103", look: "cardigan" },
  { key: "excluded", order: "LAB-COAST-8201", look: "pair" },
] as const;
const looks: Record<string, Look> = {
  "N7101-A": "polo", "N7103-A": "cardigan", "C8201-A": "fragrance", "C8201-B": "knit",
};
const stages = ["intake", "item", "reason", "condition", "review"];

function Icon({ name }: { name: "hanger" | "globe" | "down" | "arrow" | "check" }) {
  const paths = {
    hanger: "M8.5 6.8a3 3 0 1 1 4.4 2.7Q11.5 10 11.5 12L21 18q1 1.5-1 1.5H3q-2 0-1-1.5l9.5-6M19 3v5m-2.5-2.5h5",
    globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 4-6 16 0 20 6-4 6-16 0-20Z",
    down: "m6 9 6 6 6-6",
    arrow: "M3 12h17m-7-7 7 7-7 7",
    check: "m4 12 5.5 5.5L20 6.5",
  };
  return <svg className={`icon ${name}`} viewBox="0 0 24 24" aria-hidden="true" focusable="false"
    fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]}/>
  </svg>;
}

type ReplyProps = {
  id: string;
  text: string;
  note?: string;
  describedBy?: string;
  look?: Look;
  primary?: boolean;
  pending: boolean;
  onClick: () => void;
};

function Reply({ id, text, note, describedBy, look, primary, pending, onClick }: ReplyProps) {
  return <button type="button" className={`reply${primary ? " primary" : ""}`}
    data-testid={id} aria-describedby={describedBy} disabled={pending} onClick={onClick}>
    {look && <span className="thumbnail"><Studio look={look}/></span>}
    <span className="reply-text">{text}{note && <span className="note">{note}</span>}</span>
    <Icon name="arrow"/>
  </button>;
}

function Concierge() {
  const [locale, setLocale] = useState<Locale>("fr");
  const [result, setResult] = useState<Result | null>(null);
  const [last, setLast] = useState<{ action?: string; item?: string | null; recheck?: boolean }>({});
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<"error" | "expiredSession" | null>(null);
  const guard = useRef(false);
  const focusNext = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const tr = copy[locale];
  const view = result?.view;
  const stage = view?.notice === "canceled" ? "canceled" : result?.stage ?? "intake";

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
        setLast({});
        setError("expiredSession");
      } else {
        if (request.action !== "present") {
          focusNext.current = true;
          // A denial clears the server selection. Keep just the reply for this turn.
          setLast({
            action: request.action,
            item: request.action === "item" ? request.value : view?.item,
            recheck: request.action === "change" && last.action === "condition_no",
          });
        }
        setResult(next);
      }
      setLocale(next.locale);
    } catch {
      focusNext.current = request.action !== "present";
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
    setLast({});
    setError(null);
  }

  const scenario = scenarios.find(entry => entry.order === view?.order);
  const items = Object.entries(view?.items ?? {}).map(([id, name]) => ({
    id, name, variant: view?.variants?.[id], look: looks[id],
  }));
  const selected = items.find(item => item.id === (view?.item ?? (view?.notice ? last.item : null)));
  const [color, size] = tr.variant.split(" · ");
  const previewVariant = locale === "fr" ? tr.variant
    : <span className="intake-variant">{color}<span className="separator"> · </span><span>{size}</span></span>;
  const featured = stage === "intake"
    ? [{ id: "N7101-A", name: tr.polo, variant: previewVariant, look: scenarios[0].look }]
    : selected ? [selected] : items;
  const look = featured.length > 1 ? "pair" : featured[0]?.look;
  const blocked = view?.notice === "denied" || view?.notice === "already";
  const declined = blocked && last.action === "condition_no";
  const available = declined ? [] : items.filter(item => !blocked || item.id !== selected?.id);
  const reasons = view?.reasons ?? [];
  const confirm = result?.choices.find(choice => choice.action === "confirm");
  const step = stage === "done" ? stages.length : stages.indexOf(stage);
  const showNotice = Boolean(view?.notice && stage !== "canceled" && stage !== "done");
  const response = {
    intake: null,
    item: declined ? tr.no : last.recheck ? tr.recheck : last.action === "change" ? tr.change
      : blocked ? selected?.name : scenario && tr[scenario.key],
    reason: items.length === 1 ? tr.select : selected?.name,
    condition: view?.reason,
    review: tr.yes,
    done: tr.confirm,
    canceled: tr.cancel,
    handoff: null,
  }[stage];
  const question = showNotice ? result?.message : {
    intake: tr.intake,
    item: items.length === 1 ? tr.single : result?.message,
    reason: tr.reason,
    condition: result?.message,
    review: tr.review,
    done: tr.done,
    canceled: result?.message,
    handoff: result?.message,
  }[stage];
  const source = result?.intake_source === "vertex_gemini" ? "Vertex AI · EU"
    : result?.intake_source === "local_model" ? tr.localModel : tr.rules;
  const empty = (stage === "item" && !items.length) || (stage === "reason" && !reasons.length);
  const showReset = empty || stage === "item" || stage === "done" || stage === "canceled" || stage === "handoff";

  return <div className="site">
    <header className="masthead">
      <div className="brand"><p className="wordmark">Returns Lab</p><p className="demo">{tr.demo}</p></div>
      <label className="language">
        <Icon name="globe"/>
        <span className="visually-hidden">{tr.language}</span>
        <select data-testid="locale" value={locale} aria-disabled={pending}
          onChange={event => changeLocale(event.currentTarget.value as Locale)}>
          <option lang="fr" value="fr">Français</option>
          <option lang="en" value="en">English</option>
          <option lang="ja" value="ja">日本語</option>
        </select>
        <Icon name="down"/>
      </label>
    </header>
    <main className="concierge" data-stage={stage} aria-labelledby="assistant">
      <header className="identity">
        <span className="avatar"><Icon name="hanger"/></span>
        <h1 id="assistant">{tr.name}<span>{tr.assistant}</span></h1>
        <div role="status" className={pending ? "status" : "visually-hidden"}>{pending && tr.loading}</div>
        {!pending && step >= 0 && <ol className="progress" aria-label={tr.progress} role="list">
          {tr.steps.map((label, index) => <li key={label} data-passed={index < step}
            aria-current={index === step ? "step" : undefined}><span className="visually-hidden">{label}</span></li>)}
        </ol>}
      </header>

      <div className="exchange" key={`${stage}-${view?.notice ?? ""}`}>
        {response && <p className="sent">{response}</p>}
        <div className={`answer${showNotice ? " notice" : ""}`} data-testid={showNotice ? "stage-notice" : undefined}>
          {stage === "intake" && <p>{tr.hello}</p>}
          {stage === "item" && view?.order && <p className="order">{tr.order} <bdi>{view.order}</bdi></p>}
          <h2 ref={heading} tabIndex={-1} data-testid="stage-heading">
            {stage === "done" && <Icon name="check"/>}{question}
          </h2>
        </div>
        {error && <p role="alert" className="notice">{tr[error]}</p>}
      </div>

      {look && <figure className="studio" key={look} data-look={look}>
        <div className="photo"><Studio look={look}/></div>
        <figcaption id="product-caption">
          {featured.map(product => <div key={product.id} data-look={product.look}>
            <strong>{product.name}</strong>
            <span className="variant">{product.variant}</span>
          </div>)}
        </figcaption>
      </figure>}

      <div className="replies" key={`replies-${stage}-${view?.notice ?? ""}`} aria-busy={pending}>
        {stage === "intake" && scenarios.map(({ key, order, look }) =>
          <Reply id={`start-${key}`} key={key} text={tr[key]} note={tr[`${key}Note`]} look={look}
            describedBy={key === "eligible" ? "product-caption" : undefined}
            primary={key === "eligible"} pending={pending} onClick={() => void send({ action: "start", value: order })}/>
        )}
        {stage === "intake" && <details className="return-help" onToggle={event => {
          if (event.currentTarget.open) event.currentTarget.scrollIntoView({ block: "nearest" });
        }}>
          <summary data-testid="return-conditions">{tr.helpQuestion}<Icon name="down"/></summary>
          <p className="answer"><strong>{tr.name}</strong>{tr.helpAnswer}</p>
        </details>}
        {stage === "item" && available.map(item =>
          <Reply id={`select-item-${item.id}`} key={item.id} pending={pending}
            text={items.length === 1 ? tr.select : item.name} primary={items.length === 1}
            describedBy={items.length === 1 ? "product-caption" : undefined}
            look={items.length > 1 ? item.look : undefined} note={items.length > 1 ? item.variant : undefined}
            onClick={() => void send({ action: "item", value: item.id })}/>
        )}
        {stage === "reason" && reasons.map(reason =>
          <Reply id={`reason-${reason.key}`} key={reason.key} text={reason.label} pending={pending}
            onClick={() => void send({ message: reason.value })}/>
        )}
        {stage === "condition" && <>
          <Reply id="condition-yes" text={tr.yes} primary pending={pending}
            onClick={() => void send({ action: "condition_ok" })}/>
          <Reply id="condition-no" text={tr.no} pending={pending}
            onClick={() => void send({ action: "condition_no" })}/>
        </>}
        {(stage === "review" || stage === "done") && <>
          <dl className="summary">
            {stage === "done" && <div className="receipt">
              <dt>{tr.receipt}</dt><dd><bdi data-testid="return-reference">{result?.return_id}</bdi></dd>
            </div>}
            <div><dt>{tr.order}</dt><dd><bdi>{view?.order}</bdi></dd></div>
            {selected && <div className="summary-item">
              <dt>{tr.product}</dt><dd>{selected.name}<span className="note">{selected.variant}</span></dd>
            </div>}
            <div><dt>{tr.reasonLabel}</dt><dd>{view?.reason}</dd></div>
            <div><dt>{tr.conditionLabel}</dt><dd>{tr.attested}</dd></div>
          </dl>
          {stage === "review" && confirm && <Reply id="confirm-return" text={tr.confirm} primary describedBy="product-caption"
            pending={pending} onClick={() => void send(confirm)}/>}
        </>}
        {empty && <p role="alert">{tr.empty}</p>}
        {showReset && (stage === "item" && available.length > 0
          ? <div className="secondary"><button type="button" data-testid="choose-another-order"
              disabled={pending} onClick={restart}>{tr.reset}</button></div>
          : <Reply id="choose-another-order" text={tr.reset} primary pending={pending} onClick={restart}/>)}
        {(declined || (!showReset && stage !== "intake")) && <div className="secondary">
          <button type="button" data-testid="change-item" disabled={pending}
            onClick={() => void send({ action: "change" })}>{declined ? tr.recheck : tr.change}</button>
          {!declined && <button type="button" data-testid="cancel-return" disabled={pending}
            onClick={() => void send({ action: "cancel" })}>{tr.cancel}</button>}
        </div>}
      </div>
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
createRoot(container).render(<Concierge/>);
