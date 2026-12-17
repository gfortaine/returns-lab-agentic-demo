import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";

type Locale = "en" | "fr" | "ja";
type Choice = { action: string; label?: string; value?: string };
type Bubble = { role: "assistant" | "you"; text: string };
type ChatResult = { session: string; locale: Locale; stage: string; message: string; choices: Choice[]; return_id?: string; error?: string };
const copy = {
  en: { intro: "Try a return with a fictional order.", placeholder: "Type a fictional message…", submit: "Send", loading: "Checking…", error: "Could not complete the request. Please try again.", human:"Support information", change:"Change item or reason", cancel:"Cancel", reset:"Start again", confirm:"Confirm demo return", condition_ok:"Yes, I attest", condition_no:"No", tagline:"SYNTHETIC STOREFRONT", privacy:"Fictional demo only. Never enter real data." },
  fr: { intro:"Essayez un retour avec une commande fictive.", placeholder:"Écrivez un message fictif…", submit:"Envoyer", loading:"Vérification…", error:"La demande n’a pas abouti. Réessayez.", human:"Informations sur le support", change:"Modifier l’article ou le motif", cancel:"Annuler", reset:"Recommencer", confirm:"Confirmer le retour fictif", condition_ok:"Oui, je l’atteste", condition_no:"Non", tagline:"BOUTIQUE FICTIVE", privacy:"Démo fictive. Ne saisissez aucune donnée réelle." },
  ja: { intro:"架空の注文で返品をお試しください。", placeholder:"架空の内容を入力…", submit:"送信", loading:"確認中…", error:"手続きを完了できませんでした。もう一度お試しください。", human:"サポートについて", change:"商品・理由を変更", cancel:"キャンセル", reset:"最初から", confirm:"デモ返品を確定", condition_ok:"はい、状態を確認しました", condition_no:"いいえ", tagline:"架空のストア", privacy:"架空のデモです。実際の情報は入力しないでください。" },
};

function Chat() {
  const [locale,setLocale]=useState<Locale>("en");
  const [lockedLocale,setLockedLocale]=useState<Locale|null>(null);
  const [session,setSession]=useState<string|null>(null);
  const [messages,setMessages]=useState<Bubble[]>([]);
  const [choices,setChoices]=useState<Choice[]>([]);
  const [input,setInput]=useState("");
  const [pending,setPending]=useState(false);
  const [error,setError]=useState("");
  const guard=useRef(false);
  const last=useRef<HTMLDivElement>(null);
  const tr=copy[locale];

  useEffect(() => { last.current?.scrollIntoView({block:"nearest"}); }, [messages,pending,error,choices]);
  useEffect(() => { document.documentElement.lang=locale; }, [locale]);

  function label(choice:Choice) {
    return choice.label ?? (tr[choice.action as keyof typeof tr] || choice.action);
  }

  async function send(message:string, choice?:Choice) {
    if (guard.current || (!message && !choice)) return;
    guard.current=true;
    setPending(true); setError("");
    try {
      const response=await fetch("/api/chat",{method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({session, message, action:choice?.action, value:choice?.value, locale:lockedLocale})});
      const result:ChatResult=await response.json();
      if (!response.ok) throw new Error(result.error||tr.error);
      setMessages(previous=>[...previous,{role:"you",text:choice?label(choice):message},{role:"assistant",text:result.message}]);
      setSession(result.session); setLocale(result.locale); setChoices(result.choices);
      if (!choice) setInput("");
    } catch (e) {
      setError(e instanceof Error && !["Failed to fetch","Load failed"].includes(e.message) ? e.message : tr.error);
    } finally { guard.current=false; setPending(false); }
  }

  return <section className="shell">
    <header>
      <div><p className="eyebrow">{tr.tagline}</p><h1>Returns Lab</h1></div>
      <select aria-label="Language" value={locale} onChange={(e)=>{
        const code=e.target.value as Locale; setLocale(code); setLockedLocale(code);
      }}>
        <option value="en">English</option><option value="fr">Français</option><option value="ja">日本語</option>
      </select>
    </header>
    <p className="privacy">{tr.privacy}</p>
    <div className="messages" role="log" aria-label="Conversation">
      <div className="row assistant"><p>{tr.intro}</p></div>
      {messages.map((x,i)=><div className={"row "+x.role} key={i}><p>{x.text}</p></div>)}
      {pending&&<div className="row assistant" role="status"><p>{tr.loading}</p></div>}
      {error&&<p role="alert" className="error">{error}</p>}
      <div ref={last}/>
    </div>
    {choices.length>0&&<div className="actions" aria-label="Response options">
      {choices.map((choice)=><button type="button" className={choice.action==="confirm"?"primary":""}
        key={choice.action+(choice.value||"")} disabled={pending} onClick={()=>send("",choice)}>{label(choice)}</button>)}
    </div>}
    <form onSubmit={(e)=>{e.preventDefault(); if (input.trim()) void send(input);}}>
      <input aria-label={tr.placeholder} placeholder={tr.placeholder} value={input} onChange={(e)=>setInput(e.target.value)}
        autoComplete="off" maxLength={1000} disabled={pending} />
      <button className="primary" type="submit" disabled={pending||!input.trim()}>{tr.submit}</button>
    </form>
  </section>;
}
const container=document.getElementById("root");
if (!container) throw new Error("Missing root");
createRoot(container).render(<Chat/>);
