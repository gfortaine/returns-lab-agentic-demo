import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  AssistantRuntimeProvider, ComposerPrimitive, MessagePrimitive, ThreadPrimitive,
  useExternalStoreRuntime, type ThreadMessageLike,
} from "@assistant-ui/react";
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
type Turn = { id: number; text: string; locale: Locale };
type Answered = Turn & { message: string; result: Result };
type Failure = "invalid" | "expiredSession" | "limited" | "unavailable" | "error" | "confirmationError";
type Retry = { request: Choice; text: string; language: Locale; typed: boolean };
type Line = { turn: number; role: "user" | "assistant"; text: string; failed?: boolean };

function convertMessage({ turn, role, text, failed }: Line): ThreadMessageLike {
  return {
    id: `${role}-${turn}`, role, content: text,
    status: failed ? { type: "incomplete", reason: "error" } : undefined,
  };
}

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

function ReturnFacts({ result }: { result: Result }) {
  const { view, stage, locale } = result;
  const tr = copy[locale];
  const facts = view.facts ?? [];
  const condition = stage === "condition" && (!view.reply || view.reply === "attest");
  if (condition || view.condition_failed) return <div className="facts" lang={locale} data-testid="return-facts">
    {condition && <p><strong>{tr.reasonLabel}</strong> · {view.reason}</p>}
    {view.condition_failed && <strong>{tr.conditionFailed}</strong>}
    <p>{tr.required}</p>
  </div>;
  if (!facts.length) return null;
  const single = facts.length === 1 ? facts[0] : undefined;
  const windows = [...new Set(facts.filter(f => f.deadline).map(f => f.days))];
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { dateStyle: "long", timeZone: "UTC" });
  return <details className="facts" lang={locale} data-testid="return-facts">
    <summary>
      {single ? <span className="fact-title">
        <strong>{single.name}</strong>
        <span data-decision={single.decision}>{tr.decisions[single.decision]}</span>
      </span> : <strong>{tr.windows(windows.map(tr.days))}</strong>}
      <span className="fact-line">
        {single?.deadline && <span>{tr.deadline} <time dateTime={single.deadline}>{date(single.deadline)}</time></span>}
        <span className="disclosure">{single ? tr.details : tr.byItem}<Icon name="down"/></span>
      </span>
    </summary>
    <div className="fine-print">
      {(!single || single.decision === "eligible") && <p>{tr.required}</p>}
      {facts.map(f => <div className="dates" key={f.name}>
        {!single && <strong>{f.name} · {tr.decisions[f.decision]}</strong>}
        {f.delivery && <p>{tr.delivery} · {date(f.delivery)}</p>}
        {f.deadline && <p>{tr.period} · {tr.days(f.days)}</p>}
        {!single && f.deadline && <p>{tr.deadline} {date(f.deadline)}</p>}
        {f.remaining !== null && <p>{tr.remaining(f.remaining, date(f.today))}</p>}
      </div>)}
    </div>
  </details>;
}

function Summary({ result, latest }: { result: Result; latest: boolean }) {
  const { view, stage, locale } = result;
  const tr = copy[locale];
  const receipt = stage === "done";
  return <section className="critical" lang={locale} data-testid="return-summary">
    <h2 data-testid={latest && receipt ? "stage-heading" : undefined}>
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
  </section>;
}

function Verdict({ text, locale }: { text: string; locale: Locale }) {
  const first = typeof Intl.Segmenter === "function"
    ? new Intl.Segmenter(locale, { granularity: "sentence" }).segment(text).containing(0)?.segment
    : undefined;
  const rest = first && text.slice(first.length);
  return <><strong>{first ?? text}</strong>{rest && <span className="next-step">{rest}</span>}</>;
}

const LouMessage = React.memo(function LouMessage({ turn, latest, error, retry }: {
  turn: Turn | Answered; latest: boolean; error: Failure | null; retry?: () => void;
}) {
  const tr = copy[turn.locale];
  const answer = "result" in turn ? turn : null;
  const result = answer?.result;
  const state = answer ? "accepted" : error ? "error" : "pending";
  const summary = result && (!result.view.reply || result.view.reply === "confirm") &&
    (result.stage === "done" || (latest && result.stage === "review"));
  return <MessagePrimitive.Root className="turn" data-testid="turn" data-turn={turn.id} data-state={state} lang={turn.locale}>
    <div className="response" data-testid={latest && result?.view.notice ? "stage-notice" : undefined}>
      <div className={`answer${error ? " notice" : ""}`} data-role="assistant" data-state={state} data-testid="answer">
        <span className="signature"><Icon name="hanger"/>{tr.name}</span>
        {answer ? <h2 data-testid={latest && !(summary && result?.stage === "done") ? "stage-heading" : undefined}>
          <MessagePrimitive.Parts>{({ part }) =>
            part.type === "text" && <Verdict text={part.text} locale={turn.locale}/>
          }</MessagePrimitive.Parts>
        </h2> : error ? <>
          <p>{tr[error]}</p>
          {retry && <button type="button" className="restart" data-testid="retry-turn" onClick={retry}>{tr.retry}</button>}
        </> : <p className="pending" data-testid="pending">
          {tr.loading}<span className="dots" aria-hidden="true"><i/><i/><i/></span>
        </p>}
      </div>
      {result && <>
        <ReturnFacts result={result}/>
        {result.stage === "item" && !result.view.reply && result.view.order &&
          <p className="order" lang={result.locale}>{copy[result.locale].order} <bdi>{result.view.order}</bdi></p>}
        {result.view.notice === "stale" && <p className="notice" lang={result.locale}>{copy[result.locale].stale}</p>}
        {summary && <Summary result={result} latest={latest}/>}
      </>}
    </div>
  </MessagePrimitive.Root>;
});

function CustomerMessage({ turn }: { turn: Turn }) {
  if (!turn.text) return null;
  return <MessagePrimitive.Root className="sent" data-role="customer" data-turn={turn.id} lang={turn.locale}>
    <span className="visually-hidden">{copy[turn.locale].you}: </span>
    <MessagePrimitive.Parts>{({ part }) => part.type === "text" && part.text}</MessagePrimitive.Parts>
  </MessagePrimitive.Root>;
}

function Thread({ locale, children, active, pending }: {
  locale: Locale; children: React.ReactNode; active: boolean; pending: boolean;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const lastTop = useRef(0);
  const [away, setAway] = useState(false);
  const tr = copy[locale];

  function track(node: HTMLDivElement, positioned = false) {
    const end = Math.max(0, node.scrollHeight - node.clientHeight);
    const top = Math.max(0, Math.min(node.scrollTop, end));
    // A delayed scroll event can see a taller answer or a browser-clamped offset.
    const movedUp = top < Math.min(lastTop.current, end) - 1;
    lastTop.current = top;
    if (positioned || movedUp || end - top <= 1) following.current = end - top <= 1;
    setAway(!following.current);
  }

  useLayoutEffect(() => {
    const node = viewport.current!;
    const list = content.current!;
    const visual = window.visualViewport;
    if (pending) following.current = true;
    lastTop.current = Math.min(lastTop.current, node.scrollHeight - node.clientHeight);
    let frame: number | undefined;
    // Resize the viewport outside the observer cycle shared with assistant-ui.
    function scheduleFit() {
      if (frame === undefined) frame = requestAnimationFrame(fit);
    }
    function fit() {
      frame = undefined;
      if (following.current) track(node);
      if (visual) node.style.setProperty("--viewport", `${visual.height}px`);
      const reply = list.querySelector<HTMLElement>(".turn:last-child");
      const previous = reply?.previousElementSibling;
      const start = previous instanceof HTMLElement && previous.matches(".sent") ? previous : reply;
      node.style.setProperty("--turn-size", `${start ? list.offsetHeight - start.offsetTop : 0}px`);
      node.style.setProperty("--answer-size", `${reply?.offsetHeight ?? 0}px`);
      if (following.current && reply) {
        // Never scroll past the first line of a reply taller than the viewport.
        node.scrollTop = Math.min(reply.offsetTop, node.scrollHeight - node.clientHeight);
      }
      track(node, true);
    }
    scheduleFit();
    const observer = new ResizeObserver(scheduleFit);
    observer.observe(list);
    window.addEventListener("resize", scheduleFit);
    visual?.addEventListener("resize", scheduleFit);
    return () => {
      if (frame !== undefined) cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", scheduleFit);
      visual?.removeEventListener("resize", scheduleFit);
    };
  }, [pending]);

  return <div className="thread-shell">
    <ThreadPrimitive.Viewport className="exchange" ref={viewport} role="log" aria-label={tr.thread} aria-live="off"
      autoScroll={false} scrollToBottomOnRunStart={false} scrollToBottomOnInitialize={false}
      scrollToBottomOnThreadSwitch={false}
      onClickCapture={event => {
        // Keep the disclosure the reader just opened in view as its details expand.
        if (event.target instanceof Element && event.target.closest("summary")) following.current = false;
      }}
      onScroll={event => track(event.currentTarget)} tabIndex={active ? 0 : undefined} data-testid="thread">
      <div className="transcript" ref={content}>
        {!active && <div className="answer welcome">
          <p><Icon name="hanger"/>{tr.hello}</p>
          <h2 data-testid="stage-heading">{tr.intake}</h2>
        </div>}
        {children}
      </div>
    </ThreadPrimitive.Viewport>
    {away && <button className="jump" data-testid="jump-latest" type="button" onClick={() => {
      const node = viewport.current!;
      node.scrollTop = node.scrollHeight;
      track(node, true);
      node.focus({ preventScroll: true });
    }}><Icon name="down"/>{tr.latest}</button>}
  </div>;
}

function Concierge() {
  const [locale, setLocale] = useState<Locale>("fr");
  const [turns, setTurns] = useState<Answered[]>([]);
  const [outgoing, setOutgoing] = useState<Turn | null>(null);
  const sequence = useRef(0);
  const [sending, setSending] = useState<string | null>(null);
  const [error, setError] = useState<Failure | null>(null);
  const [retry, setRetry] = useState<Retry | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const guard = useRef(false);
  const composing = useRef(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const tr = copy[locale];
  const exchanges = useMemo<(Turn | Answered)[]>(() => outgoing ? [...turns, outgoing] : turns, [turns, outgoing]);
  const result = turns.at(-1)?.result;
  const view = result?.view;
  const stage = view?.notice === "canceled" && !view.reply ? "canceled" : result?.stage ?? "intake";
  const pending = sending !== null;
  const expired = error === "expiredSession";
  const disabled = pending || expired;
  // Project just the two text roles per exchange. Sessions, quotes and views stay outside the runtime.
  const messages = useMemo(() => exchanges.flatMap<Line>(turn => [
    { turn: turn.id, role: "user", text: turn.text },
    { turn: turn.id, role: "assistant", text: "message" in turn ? turn.message : "", failed: turn === outgoing && !!error },
  ]), [exchanges, outgoing, error]);
  const runtime = useExternalStoreRuntime<Line>({
    messages, convertMessage, isRunning: pending && !!outgoing, isSendDisabled: disabled,
    onNew: async ({ content }) => {
      const part = content[0];
      if (part?.type !== "text" || content.length !== 1) {
        setError("invalid");
        setAnnouncement(tr.invalid);
        return;
      }
      const text = part.text.trim();
      if (text) await send({ action: "chat", message: text }, text, locale, part.text);
    },
  });

  useEffect(() => {
    document.documentElement.lang = locale;
    document.title = `${tr.title} | Returns Lab`;
  }, [locale, tr.title]);

  async function send(request: Choice, text: string, language = locale, draft?: string): Promise<void> {
    if (guard.current || expired) return;
    guard.current = true;
    if (document.activeElement?.matches("button:focus-visible")) field.current?.focus({ preventScroll: true });
    const speech = !["present", "confirm", "reset"].includes(request.action);
    const typed = draft !== undefined;
    const sameAttempt = retry && retry.typed === typed && retry.text === text &&
      retry.request.action === request.action && retry.request.value === request.value;
    const turn = speech ? { id: outgoing && sameAttempt ? outgoing.id : ++sequence.current, text, locale: language } : null;
    setOutgoing(turn);
    setSending(request.action);
    setAnnouncement(speech ? tr.loading : request.action === "confirm" ? tr.confirming : "");
    setError(null);
    setRetry(null);
    const session = result?.session;

    function fail(code: Failure) {
      if (draft !== undefined) runtime.thread.composer.setText(draft);
      setError(code);
      setAnnouncement(tr[code]);
      if (code === "invalid" || code === "expiredSession") {
        if (turn) setOutgoing({ ...turn, text: "" });
      } else {
        setRetry({ request, text, language, typed });
      }
    }

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, session, locale: language }),
      });
      if (response.status === 400) return fail(speech ? "invalid" : "error");
      if (response.status === 409) return fail("expiredSession");
      if (response.status === 429) return fail("limited");
      if (!response.ok) throw new Error("Return request failed");
      const next: Result = await response.json();
      if (request.action === "reset") {
        clearConversation();
        return;
      }
      if (!next.session) throw new Error("Missing conversation");
      if (session && next.session !== session) return fail("expiredSession");
      if (!next.view || !Array.isArray(next.choices) || next.locale !== language ||
          (next.stage === "done" && !next.return_id) ||
          (request.action === "confirm" && next.stage !== "done" && !next.view.notice)) {
        throw new Error("Incomplete response");
      }
      if (!turn) {
        setTurns(history => history.map((entry, i) => i === history.length - 1 ? { ...entry, result: next } : entry));
        if (request.action === "confirm") {
          setAnnouncement(next.view.notice ? tr.stale : next.stage === "done" ? tr.done : tr.confirmationError);
        }
      } else {
        const message = next.message;
        if (typeof message !== "string" || !message.trim() || typeof next.turn_id !== "string" || !next.turn_id) {
          throw new Error("Missing Lou response");
        }
        setTurns(history => [...history, { ...turn, message, result: next }]);
        setOutgoing(null);
        setAnnouncement(`${tr.name}: ${message}`);
      }
      setLocale(next.locale);
    } catch {
      fail(speech ? "unavailable" : request.action === "confirm" ? "confirmationError" : "error");
    } finally {
      guard.current = false;
      setSending(null);
    }
  }

  const retryLast = retry ? () => {
    if (retry.typed) runtime.thread.composer.send();
    else void send(retry.request, retry.text, retry.language);
  } : undefined;

  function dismissFailure() {
    setOutgoing(null);
    setRetry(null);
    setError(null);
    setAnnouncement("");
  }

  function changeLocale(language: Locale) {
    if (guard.current || language === locale) return;
    if (result?.session && !expired) void send({ action: "present" }, "", language);
    else {
      if (!expired) dismissFailure();
      else if (outgoing) setOutgoing({ ...outgoing, locale: language });
      setLocale(language);
    }
  }

  function clearConversation() {
    dismissFailure();
    setTurns([]);
    runtime.thread.composer.setText("");
    field.current?.focus({ preventScroll: true });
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

  function guardSubmit(event: React.SyntheticEvent) {
    if (disabled || composing.current || guard.current || !field.current?.value.trim()) event.preventDefault();
  }

  const deferActions = !inProgress && (stopped || (view?.facts?.length === 1 && view.facts[0].decision !== "eligible"));
  const actions = result && !expired && !(outgoing && pending) &&
    <div className="replies" role="group" aria-label={tr.suggestions}>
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
      {workflow && stage === "review" && confirm && retry?.request.action !== "confirm" &&
        reply("confirm-return", sending === "confirm" ? tr.confirming : tr.confirm, confirm, undefined, true)}
      {!choosing && selected?.id === "C8201-A" && !view?.targets &&
        reply("ask-sweater", tr.sibling, { action: "chat", message: tr.sibling })}
      {(inProgress || (choosing && stopped)) && <div className="secondary">
        <button type="button" data-testid="change-item" disabled={disabled}
          onClick={() => void send({ action: "change" }, stopped ? tr.recheck : tr.change)}>{stopped ? tr.recheck : tr.change}</button>
        {inProgress && <button type="button" data-testid="cancel-return" disabled={disabled}
          onClick={() => void send({ action: "cancel" }, tr.cancel)}>{tr.cancel}</button>}
      </div>}
    </div>;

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
    <main className="concierge" data-stage={stage} data-fresh={!exchanges.length} aria-labelledby="assistant">
      <header className="identity">
        <span className="avatar"><Icon name="hanger"/></span>
        <h1 id="assistant">{tr.name}<span>{tr.assistant}</span></h1>
        {(exchanges.length > 0 || error) && <button className="restart" type="button" disabled={pending}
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
      <AssistantRuntimeProvider runtime={runtime}>
        <ThreadPrimitive.Root className="conversation">
          <Thread locale={locale} active={exchanges.length > 0} pending={pending && !!outgoing}>
            <ThreadPrimitive.Messages>{({ message }) => {
              const turn = exchanges[Math.floor(message.index / 2)];
              if (!turn) return null;
              if (message.role === "user") return <CustomerMessage turn={turn}/>;
              return <LouMessage turn={turn} latest={turn === turns.at(-1)}
                error={turn === outgoing ? error : null} retry={turn === outgoing ? retryLast : undefined}/>;
            }}</ThreadPrimitive.Messages>
          </Thread>
          {!deferActions && actions}
          <ComposerPrimitive.Root className="composer" onSubmit={guardSubmit}>
            {!outgoing && error && <div className="notice">{tr[error]}
              {retryLast && <button type="button" className="restart" data-testid="retry-turn"
                onClick={retryLast}>{retry?.request.action === "confirm" ? tr.retryConfirm : tr.retry}</button>}
            </div>}
            <div className="field">
              <ComposerPrimitive.Input ref={field} rows={1} maxRows={4} maxLength={240} data-testid="chat-input"
                aria-label={tr.composer} aria-describedby="privacy" placeholder={result ? tr.write : tr.hint}
                enterKeyHint="send" autoComplete="off" spellCheck={false} readOnly={disabled}
                submitMode="none" autoFocus={false} addAttachmentOnPaste={false} cancelOnEscape={false}
                onChange={() => { if (error) dismissFailure(); }}
                onCompositionStart={() => { composing.current = true; }}
                onCompositionEnd={() => { composing.current = false; }}
                onKeyDown={event => {
                  if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing ||
                      composing.current || event.nativeEvent.keyCode === 229) return;
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }}/>
              <ComposerPrimitive.Send type="button" className="submit" data-testid="chat-send" aria-label={tr.send}
                disabled={disabled} onMouseDown={event => event.preventDefault()} onClick={guardSubmit}>
                <Icon name="send"/>
              </ComposerPrimitive.Send>
            </div>
            <p id="privacy">{tr.privacy}</p>
            <div className="visually-hidden" role="status" aria-atomic="true">{announcement}</div>
          </ComposerPrimitive.Root>
          {deferActions && actions}
          {showExamples && !outgoing && !expired && <div className="replies examples" role="group" aria-label={tr.suggestions}>
            {scenarios.map(({ key, order, look }) => reply(`start-${key}`, tr[key], { action: "example", value: order }, look))}
            {info !== "conditions" && reply("return-conditions", tr.helpQuestion, { action: "chat", message: tr.helpQuestion })}
          </div>}
        </ThreadPrimitive.Root>
      </AssistantRuntimeProvider>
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
