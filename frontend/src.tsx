import React, { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { copy, type Locale } from "./copy";
import { Studio, type Look } from "./Studio";

type Choice = { action: string; value?: string; message?: string };
type Product = { id: string; name: string; variant?: string };
type Fact = {
  name: string; decision: "eligible" | "window" | "category" | "status" | "already";
  today: string; days: number; delivery: string | null; deadline: string | null; remaining: number | null;
};
type Result = {
  session: string | null;
  locale: Locale;
  stage: "intake" | "item" | "reason" | "condition" | "review" | "done" | "handoff";
  message?: string;
  turn_id?: string;
  choices: Choice[];
  return_id?: string;
  view: {
    notice: string | null;
    reply?: string;
    focus?: Product;
    facts?: Fact[];
    condition_failed?: boolean;
    can_prepare?: boolean;
    suggestion?: string;
    targets?: Record<string, string>;
    order?: string;
    items?: Record<string, string>;
    variants?: Record<string, string>;
    item?: string | null;
    reason?: string;
    reasons?: { key: string; value: string; label: string }[];
  };
};
type Turn = { text: string; locale: Locale; message: string; result: Result };
type Retry = { request: Choice; text: string; language: Locale; typed: boolean };

const scenarios = [
  { key: "eligible", order: "LAB-NORTH-7101", look: "polo" },
  { key: "expired", order: "LAB-NORTH-7103", look: "cardigan" },
  { key: "excluded", order: "LAB-COAST-8201", look: "pair" },
] as const;
const looks: Record<string, Look> = {
  "N7101-A": "polo", "N7103-A": "cardigan", "C8201-A": "fragrance", "C8201-B": "knit",
};

function Icon({ name }: { name: "hanger" | "globe" | "down" | "send" | "check" }) {
  const paths = {
    hanger: "M8.5 6.8a3 3 0 1 1 4.4 2.7Q11.5 10 11.5 12L21 18q1 1.5-1 1.5H3q-2 0-1-1.5l9.5-6M19 3v5m-2.5-2.5h5",
    globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-6 4-6 16 0 20 6-4 6-16 0-20Z",
    down: "m6 9 6 6 6-6",
    send: "M12 20V4m-7 7 7-7 7 7",
    check: "m4 12 5.5 5.5L20 6.5",
  };
  return <svg className={`icon ${name}`} viewBox="0 0 24 24" aria-hidden="true" focusable="false"
    fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name]}/>
  </svg>;
}

function Answer({ turn, latest }: { turn: Turn; latest: boolean }) {
  const { result } = turn;
  const { view, stage, locale } = result;
  const tr = copy[locale];
  const notice = view.notice && !view.reply;
  const summary = (!view.reply || view.reply === "confirm") && (stage === "review" || stage === "done");
  const receipt = summary && stage === "done";
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { timeZone: "UTC" });
  return <>
    <div className={`answer${notice ? " notice" : ""}`} lang={locale} data-testid={latest && view.notice ? "stage-notice" : undefined}>
      {stage === "item" && !view.reply && view.order && <p className="order">{tr.order} <bdi>{view.order}</bdi></p>}
      <h2 lang={turn.locale} tabIndex={latest && !receipt ? -1 : undefined} data-testid={latest && !receipt ? "stage-heading" : undefined}>
        {turn.message}
      </h2>
      {view.facts?.map(fact => <p className="fact" key={fact.name}>
        <strong>{fact.name} · {tr.decisions[fact.decision]}</strong>
        {fact.deadline && fact.delivery && <> · {tr.days(fact.days)} · {date(fact.delivery)} – {date(fact.deadline)}
          {fact.decision === "eligible" && fact.remaining !== null && <> · {tr.remaining(fact.remaining, date(fact.today))}</>}
        </>}
      </p>)}
      {stage === "condition" && (!view.reply || view.reply === "attest") && <p className="fact">{tr.reasonLabel} · {view.reason}</p>}
      {(view.condition_failed || view.reply === "conditions" || (stage === "condition" && (!view.reply || view.reply === "attest"))) &&
        <p className="fact">{view.condition_failed ? tr.conditionFailed : tr.conditionLabel} · {tr.attested}</p>}
    </div>
    {view.notice === "stale" && <p role="alert" className="notice" lang={locale}>{tr.stale}</p>}
    {summary && <section className="critical" lang={locale}>
      <h2 tabIndex={latest && receipt ? -1 : undefined} data-testid={latest && receipt ? "stage-heading" : undefined}>
        {receipt && <Icon name="check"/>}{receipt ? tr.done : tr.review}
      </h2>
      <dl className="summary">
        {receipt && <div className="receipt">
          <dt>{tr.receipt}</dt><dd><bdi data-testid={latest ? "return-reference" : undefined}>{result.return_id}</bdi></dd>
        </div>}
        <div><dt>{tr.order}</dt><dd><bdi>{view.order}</bdi></dd></div>
        {view.item && <div>
          <dt>{tr.product}</dt><dd>{view.items?.[view.item]}<span className="note">{view.variants?.[view.item]}</span></dd>
        </div>}
        <div><dt>{tr.reasonLabel}</dt><dd>{view.reason}</dd></div>
        <div><dt>{tr.conditionLabel}</dt><dd>{tr.attested}</dd></div>
      </dl>
    </section>}
  </>;
}

function Concierge() {
  const [locale, setLocale] = useState<Locale>("fr");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<"error" | "unavailable" | "invalid" | "expiredSession" | null>(null);
  const [retry, setRetry] = useState<Retry | null>(null);
  const guard = useRef(false);
  const composing = useRef(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const focusReply = useRef(false);
  const tr = copy[locale];
  const result = turns.at(-1)?.result;
  const view = result?.view;
  const stage = view?.notice === "canceled" && !view.reply ? "canceled" : result?.stage ?? "intake";
  const pending = sending !== null;
  const expired = error === "expiredSession";
  const disabled = pending || expired;

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = `${tr.title} | Returns Lab`;
  }, [locale, tr.title]);

  useLayoutEffect(() => {
    const input = field.current;
    if (!input) return;
    input.style.height = "auto";
    input.style.height = `${input.scrollHeight}px`;
  }, [draft, locale, Boolean(result)]);

  useLayoutEffect(() => {
    const thread = log.current;
    if (!thread) return;
    const summary = thread.querySelector<HTMLElement>(".critical:last-child");
    if (!summary) {
      thread.style.removeProperty("--critical");
      return;
    }
    function fitSummary() {
      if (!thread || !summary) return;
      thread.style.setProperty("--critical", `${summary.offsetHeight + 2}px`);
      thread.scrollTop = thread.scrollHeight;
    }
    fitSummary();
    const observer = new ResizeObserver(fitSummary);
    observer.observe(summary);
    return () => observer.disconnect();
  }, [turns, sending, error]);

  useLayoutEffect(() => {
    const thread = log.current;
    if (!thread || (!turns.length && !sending && !error)) return;
    const latest = thread.lastElementChild;
    if (latest) thread.scrollTop = thread.scrollHeight - Math.max(thread.clientHeight, latest.clientHeight);
    if (!pending && focusReply.current) {
      focusReply.current = false;
      thread.querySelector<HTMLElement>("h2[tabindex]")?.focus({ preventScroll: true });
    }
    if (document.activeElement === field.current) {
      field.current?.scrollIntoView({ block: "nearest" });
    } else if (!(document.activeElement instanceof HTMLSelectElement)) {
      thread.scrollIntoView({ block: "nearest" });
    }
  }, [turns, sending, error]);

  useEffect(() => {
    const viewport = window.visualViewport;
    if (!viewport) return;
    function fitKeyboard() {
      if (!viewport || !log.current) return;
      log.current.style.setProperty("--viewport", `${viewport.height}px`);
      if (document.activeElement === field.current) field.current?.scrollIntoView({ block: "nearest" });
    }
    viewport.addEventListener("resize", fitKeyboard);
    return () => viewport.removeEventListener("resize", fitKeyboard);
  }, []);

  async function send(request: Choice, text: string, language = locale, typed = false) {
    if (guard.current || expired) return;
    guard.current = true;
    const speech = !["present", "confirm", "reset"].includes(request.action);
    focusReply.current = !typed && request.action !== "present";
    setSending(speech ? text : "");
    setError(null);
    setRetry(null);
    const session = result?.session;
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, session, locale: language }),
      });
      if (response.status === 400 || response.status === 409) {
        setError(response.status === 409 ? "expiredSession" : "invalid");
        return;
      }
      if (!response.ok) throw new Error("Return request failed");
      const next: Result = await response.json();
      if (request.action === "reset") {
        clearConversation();
        return;
      }
      if (!next.session || (session && next.session !== session)) {
        setError("expiredSession");
        return;
      }
      if (!speech) {
        setTurns(history => history.map((turn, i) => i === history.length - 1 ? { ...turn, result: next } : turn));
      } else {
        const message = next.message;
        if (!message || !next.turn_id) throw new Error("Missing Lou response");
        setTurns(history => [...history, { text, locale: language, message, result: next }]);
        if (typed) setDraft("");
      }
      setLocale(next.locale);
    } catch {
      setError(speech ? "unavailable" : "error");
      setRetry({ request, text, language, typed });
    } finally {
      guard.current = false;
      setSending(null);
    }
  }

  function changeLocale(language: Locale) {
    if (guard.current || language === locale) return;
    if (result?.session && !expired) void send({ action: "present" }, "", language);
    else setLocale(language);
  }

  function clearConversation() {
    focusReply.current = false;
    setTurns([]);
    setDraft("");
    setError(null);
    setRetry(null);
    field.current?.focus();
  }

  function restart() {
    if (guard.current) return;
    // Retire the server-side review token before dropping the tab's controls.
    if (!expired && result?.session) void send({ action: "reset" }, "");
    else clearConversation();
  }

  const items = Object.entries(view?.items ?? {}).map(([id, name]) => ({ id, name, variant: view?.variants?.[id] }));
  const selected = view?.focus ?? items.find(item => item.id === view?.item);
  const featured = selected ? [selected] : items.length ? items : [{ id: "N7101-A", name: tr.polo, variant: tr.variant }];
  const look = featured.length > 1 ? "pair" : looks[featured[0].id];
  const info = view?.reply;
  const stopped = view?.notice === "denied" || view?.notice === "already";
  const available = items.filter(item => !stopped || item.id !== selected?.id);
  const choosing = stage === "item" && (!info || (info === "eligibility" && stopped));
  const fit = info === "fit" || info === "suggest";
  const inProgress = stage === "review" || stage === "reason" || stage === "condition";
  const confirm = result?.choices.find(choice => choice.action === "confirm");
  const workflow = !info || info === "confirm" || info === "attest";
  const showExamples = !inProgress && !fit && !view?.targets && !view?.can_prepare &&
    (!choosing || !available.length) && stage !== "done" && selected?.id !== "C8201-A";

  function reply(id: string, text: string, request: Choice, art?: Look, primary = false) {
    return <button key={id} type="button" data-testid={id} disabled={disabled}
      className={`reply${primary ? " primary" : ""}`} onClick={() => void send(request, text)}>
      {art && <span className="thumbnail"><Studio look={art}/></span>}
      <span className="reply-text">{text}</span>
    </button>;
  }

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
    <main className="concierge" data-stage={stage} data-fresh={!turns.length} aria-labelledby="assistant">
      <header className="identity">
        <span className="avatar"><Icon name="hanger"/></span>
        <h1 id="assistant">{tr.name}<span>{tr.assistant}</span></h1>
        {(result || error) && <button className="restart" type="button" disabled={pending}
          data-testid="choose-another-order" onClick={restart}>{tr.reset}</button>}
      </header>
      <figure className="studio" key={look} data-look={look}>
        <div className="photo"><Studio look={look}/></div>
        <figcaption id="product-caption">
          {featured.map(product => <div key={product.id} data-look={looks[product.id]}>
            <strong>{product.name}</strong>
            <span className="variant">{product.variant}</span>
          </div>)}
        </figcaption>
      </figure>
      <div className="exchange" ref={log} role="log" aria-label={tr.thread} aria-live="polite"
        aria-relevant="additions text" tabIndex={turns.length ? 0 : undefined} data-testid="thread">
        <div className="answer welcome">
          <p>{tr.hello}</p>
          <h2 data-testid={!result ? "stage-heading" : undefined}>{tr.intake}</h2>
        </div>
        {turns.map((turn, index) => <React.Fragment key={index}>
          <p className="sent" lang={turn.locale}>{turn.text}</p>
          <Answer turn={turn} latest={index === turns.length - 1}/>
        </React.Fragment>)}
        {sending && <p className="sent" aria-hidden="true">{sending}</p>}
        {error && <div role="alert" className="notice">{tr[error]}
          {retry && <button type="button" className="restart" data-testid="retry-turn"
            onClick={() => void send(retry.request, retry.text, retry.language, retry.typed)}>{tr.retry}</button>}
        </div>}
      </div>
      <form className="composer" onSubmit={event => {
        event.preventDefault();
        const text = draft.trim();
        if (!disabled && !composing.current && text) void send({ action: "chat", message: text }, text, locale, true);
      }}>
        <div className="field">
          <textarea ref={field} rows={1} maxLength={240} data-testid="chat-input"
            aria-label={tr.composer} aria-describedby="privacy" placeholder={result ? tr.write : tr.hint}
            enterKeyHint="send" autoComplete="off" spellCheck={false} readOnly={disabled}
            value={draft} onChange={event => {
              setDraft(event.currentTarget.value);
              setError(null);
              setRetry(null);
            }}
            onCompositionStart={() => { composing.current = true; }}
            onCompositionEnd={() => { composing.current = false; }}
            onKeyDown={event => {
              if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing ||
                  composing.current || event.nativeEvent.keyCode === 229) return;
              event.preventDefault();
              event.currentTarget.form?.requestSubmit();
            }}/>
          <button type="submit" className="submit" data-testid="chat-send" aria-label={tr.send}
            disabled={disabled || !draft.trim()} onMouseDown={event => event.preventDefault()}>
            <Icon name="send"/>
          </button>
        </div>
        <p id="privacy">{tr.privacy}</p>
        <div role="status">{pending && tr.loading}</div>
      </form>
      <div className="replies" role="group" aria-label={tr.suggestions} aria-busy={pending}>
        {info && !workflow && inProgress && reply("resume-return", tr.resume, { action: "resume" })}
        {Object.entries(view?.targets ?? {}).map(([id, name]) =>
          reply(`choose-${id}`, name, { action: "item", value: id }, looks[id]))}
        {info && !inProgress && !fit && view?.can_prepare &&
          reply("prepare-return", tr.prepare, { action: "chat", message: tr.prepare })}
        {choosing && available.map(item => reply(`select-item-${item.id}`, items.length === 1 ? tr.select : item.name,
          { action: "item", value: item.id }, looks[item.id]))}
        {((!info && stage === "reason") || fit) && view?.reasons?.slice().sort((a, b) =>
          Number(b.key === view.suggestion) - Number(a.key === view.suggestion)).map(reason =>
          reply(`reason-${reason.key}`, reason.label, { action: "reason", value: reason.key }))}
        {workflow && stage === "condition" && <>
          {reply("condition-yes", tr.yes, { action: "condition_ok" })}
          {reply("condition-no", tr.no, { action: "condition_no" })}
        </>}
        {workflow && stage === "review" && confirm && reply("confirm-return", tr.confirm, confirm, undefined, true)}
        {!choosing && selected?.id === "C8201-A" && !view?.targets &&
          reply("ask-sweater", tr.sibling, { action: "chat", message: tr.sibling })}
        {showExamples && <>
          {scenarios.map(({ key, order, look }) => reply(`start-${key}`, tr[key], { action: "example", value: order }, look))}
          {info !== "conditions" && reply("return-conditions", tr.helpQuestion, { action: "chat", message: tr.helpQuestion })}
        </>}
        {(inProgress || (choosing && stopped)) && <div className="secondary">
          <button type="button" data-testid="change-item" disabled={disabled}
            onClick={() => void send({ action: "change" }, stopped ? tr.recheck : tr.change)}>{stopped ? tr.recheck : tr.change}</button>
          {inProgress && <button type="button" data-testid="cancel-return" disabled={disabled}
            onClick={() => void send({ action: "cancel" }, tr.cancel)}>{tr.cancel}</button>}
        </div>}
      </div>
    </main>
    <footer>
      <p>{tr.disclaimer}</p>
      <details>
        <summary>{tr.diagnostics}</summary>
        <dl>
          <div><dt>{tr.source}</dt><dd data-testid="turn-source">Gemini 3.8 Flash · Vertex AI · EU</dd></div>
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
