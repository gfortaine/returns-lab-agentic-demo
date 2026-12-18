import React, { useId } from "react";

export type Look = "polo" | "cardigan" | "knit" | "fragrance" | "pair";

function Polo({ id }: { id: string }) {
  const paint = (name: string) => `url(#${id}-${name})`;
  const body = "M245 64 Q211 79 132 107 C154 160 123 214 151 274 C163 348 144 427 148 475 L142 578 Q142 588 151 588 C257 598 380 599 488 588 Q498 587 497 576 L492 495 C499 416 478 354 489 274 C516 214 485 160 508 107 Q437 80 395 64Z";
  const sleeve = "M133 107 Q115 111 102 137 C76 177 63 231 34 273 Q78 302 129 318 L154 274 C127 216 156 153 133 107Z";
  const cuff = "M34 273 Q78 302 129 318 L139 298 Q87 281 47 252Z";
  const lapel = "M253 48 Q225 66 218 111 Q245 124 279 155 Q289 130 310 117 C278 98 253 77 253 48Z";
  return <>
    <defs>
      <linearGradient id={`${id}-cloth`}>
        <stop stopColor="#06291f"/><stop offset=".04" stopColor="#144737"/>
        <stop offset=".09" stopColor="#27604a"/><stop offset=".16" stopColor="#164934"/>
        <stop offset=".28" stopColor="#205b42"/><stop offset=".44" stopColor="#1a513c"/>
        <stop offset=".64" stopColor="#174a36"/><stop offset=".78" stopColor="#10422e"/>
        <stop offset=".88" stopColor="#1b523c"/><stop offset=".96" stopColor="#0a3328"/>
        <stop offset="1" stopColor="#06271e"/>
      </linearGradient>
      <linearGradient id={`${id}-arm`} x1="0" y1=".22" x2="1" y2=".65">
        <stop stopColor="#498465"/><stop offset=".27" stopColor="#276047"/>
        <stop offset=".55" stopColor="#144735"/><stop offset=".71" stopColor="#1b513b"/>
        <stop offset=".87" stopColor="#092e24"/><stop offset="1" stopColor="#021912"/>
      </linearGradient>
      <linearGradient id={`${id}-band`} x1="0" y1="0" x2=".94" y2=".35">
        <stop stopColor="#296049"/><stop offset=".5" stopColor="#113e2c"/><stop offset="1" stopColor="#06261d"/>
      </linearGradient>
      <linearGradient id={`${id}-collar`} x1=".05" y1=".22" x2=".85" y2=".68">
        <stop stopColor="#347256"/><stop offset=".22" stopColor="#1c543c"/>
        <stop offset=".59" stopColor="#124331"/><stop offset=".9" stopColor="#0b3225"/>
        <stop offset="1" stopColor="#194530"/>
      </linearGradient>
      <linearGradient id={`${id}-shade`} x2="0" y2="1">
        <stop stopColor="#78ad8f" stopOpacity=".22"/><stop offset=".31" stopColor="#699b74" stopOpacity="0"/>
        <stop offset=".63" stopColor="#031e16" stopOpacity=".16"/>
        <stop offset=".9" stopColor="#5b926a" stopOpacity=".08"/>
        <stop offset="1" stopColor="#031912" stopOpacity=".27"/>
      </linearGradient>
      <linearGradient id={`${id}-crease`}>
        <stop stopColor="#00190e" stopOpacity="0"/><stop offset=".42" stopColor="#00190e" stopOpacity=".48"/>
        <stop offset=".69" stopColor="#8eb999" stopOpacity=".16"/><stop offset="1" stopColor="#8eb999" stopOpacity="0"/>
      </linearGradient>
      <linearGradient id={`${id}-fold`} x1=".3" y1="0" x2=".6" y2="1">
        <stop stopColor="#011a15" stopOpacity="0"/><stop offset=".44" stopColor="#001911" stopOpacity=".47"/>
        <stop offset=".64" stopColor="#91bc93" stopOpacity=".18"/><stop offset="1" stopColor="#639870" stopOpacity="0"/>
      </linearGradient>
      <radialGradient id={`${id}-pearl`} cx=".34" cy=".26" r=".74">
        <stop stopColor="#fffdf0"/><stop offset=".6" stopColor="#e7e1cd"/>
        <stop offset=".83" stopColor="#b5af99"/><stop offset="1" stopColor="#ffffe9"/>
      </radialGradient>
      <pattern id={`${id}-pique`} width="4.4" height="5.2" patternUnits="userSpaceOnUse">
        <path d="m.3.6 1.25 1 1.25-1M2.5 3.2l1.25 1 1.25-1" fill="none" stroke="#d1e7b9" strokeOpacity=".19" strokeWidth=".85"/>
        <path d="M1.55 1.8v1.1m2.2 1.4v1" stroke="#01130d" strokeOpacity=".48" strokeWidth="1.45"/>
      </pattern>
      <pattern id={`${id}-rib`} width="2.9" height="5" patternUnits="userSpaceOnUse">
        <path d="M.7 0v5" stroke="#031d15" strokeOpacity=".55"/>
        <path d="M1.9 0v5" stroke="#97ba95" strokeOpacity=".18"/>
      </pattern>
      <pattern id={`${id}-slant`} href={`#${id}-rib`} patternTransform="rotate(26)"/>
      <g id={`${id}-sleeve`}>
        <path d={sleeve} fill={paint("arm")}/>
        <path d="M53 247 Q113 213 138 140 Q122 223 129 288Z" fill={paint("crease")} opacity=".6"/>
        <path d={sleeve} fill={paint("pique")}/>
        <path d={cuff} fill={paint("band")}/>
        <path d={cuff} fill={paint("slant")}/>
        <path d="M47 252 Q87 281 139 298" fill="none" stroke="#021e16" strokeWidth="2"/>
        <path d="M49 249 Q91 278 140 295M36 271 Q79 299 130 315" stroke="#8fb195" fill="none" strokeOpacity=".43" strokeDasharray="2 1"/>
      </g>
      <g id={`${id}-seams`} fill="none">
        <path d="M132 108 C154 160 123 214 151 274" stroke="#031e16" strokeWidth="3" opacity=".7"/>
        <path d="M136 108 C158 160 127 214 155 274 M138 111 Q191 93 236 74" stroke="#9fbfa0" strokeOpacity=".44" strokeDasharray="2 1.5"/>
        <path d="M138 114 Q190 96 235 77" stroke="#012315" strokeOpacity=".37" strokeWidth="2"/>
      </g>
      <g id={`${id}-lapel`}>
        <path d={lapel} fill="#00160e" transform="translate(2 7)" opacity=".48"/>
        <path d={lapel} fill={paint("collar")} stroke="#0c3326"/>
        <path d={lapel} fill={paint("slant")}/>
        <path d="M221 109 Q245 120 278 150 Q289 127 305 117" fill="none" stroke="#84a988" strokeOpacity=".64" strokeDasharray="2 1"/>
        <path d="M252 51 Q229 67 219 110" fill="none" stroke="#74a684" strokeWidth="2"/>
      </g>
      <g id={`${id}-button`}>
        <ellipse cy="2" rx="7.7" ry="7.4" fill="#041c12" opacity=".8"/>
        <circle r="6.6" fill={paint("pearl")}/>
        <circle r="4.8" fill="none" stroke="#998b6f" strokeWidth=".65"/>
        <path d="M-2 0h.1M2 0h.1" stroke="#564b36" strokeWidth="2.4" strokeLinecap="round"/>
        <path d="M-2 0h4" stroke="#fffcee" strokeWidth="1.2"/>
      </g>
    </defs>
    <use href={`#${id}-sleeve`}/>
    <use href={`#${id}-sleeve`} transform="translate(640) scale(-1 1)"/>
    <path d="M150 574 Q322 598 491 577 V596 Q321 611 150 596Z" fill="#082b1d"/>
    <path d={body} fill={paint("cloth")}/>
    <path d={body} fill={paint("shade")}/>
    <path d="M152 274 Q177 310 245 383 Q170 331 152 274 M154 362 Q186 352 246 278 Q196 376 154 381" fill={paint("fold")} opacity=".62"/>
    <path d="M487 274 Q414 351 397 396 Q476 335 487 274" fill={paint("fold")} opacity=".55"/>
    <path d="M156 277 Q208 420 162 580 L152 579 Q173 431 156 277 M239 583 Q198 496 237 352 Q213 477 273 589Z" fill={paint("crease")} opacity=".77"/>
    <path d="M439 588 Q422 435 487 277 Q463 446 479 585Z M362 591 C364 523 380 473 372 391 Q414 536 400 592Z" fill={paint("crease")}/>
    <path d="M151 476 Q213 451 300 467 Q210 472 150 508 M164 549 Q291 493 390 535 Q272 514 164 569" fill={paint("fold")} opacity=".45"/>
    <path d="M333 567 Q415 531 493 536 L493 557 Q398 550 333 567" fill={paint("fold")} opacity=".7"/>
    <path d={body} fill={paint("pique")}/>
    <use href={`#${id}-seams`}/>
    <use href={`#${id}-seams`} transform="translate(640) scale(-1 1)"/>
    <path d="M143 568 Q318 587 496 568 L497 583 Q497 588 488 588 Q317 605 151 588 Q141 588 142 578Z" fill={paint("rib")} opacity=".78"/>
    <path d="M144 568 Q319 587 495 568" fill="none" stroke="#041d14" strokeWidth="2"/>
    <path d="M145 571 Q318 590 494 571 M145 575 Q319 594 495 575" fill="none" stroke="#aac6a7" strokeOpacity=".43" strokeDasharray="2 1.8"/>
    <path d="M244 64 Q245 28 320 34 Q395 28 396 64 L320 151Z" fill="#0e3629"/>
    <path d="M253 54 Q311 32 387 54 L384 76 Q314 63 256 76Z" fill="#082c20"/>
    <path d="M253 54 Q311 32 387 54 L384 76 Q314 63 256 76Z" fill={paint("rib")}/>
    <path d="M254 55 Q314 32 386 55" fill="none" stroke="#478064" strokeWidth="3"/>
    <path d="M259 76 Q319 65 381 76 L320 153Z" fill="#07261d"/>
    <path d="M259 76 Q319 65 381 76 L320 153Z" fill={paint("pique")} opacity=".6"/>
    <path d="M300 72 Q319 69 340 72 L339 88 Q320 86 301 88Z" fill="#d6d4bc"/>
    <path d="M303 75 H337" stroke="#9d9984" strokeDasharray="2 2"/>
    <path d="M295 101 L306 252 H334 L342 104 L319 139Z" fill="#08291e"/>
    <path d="M298 107 L308 248 H332 L333 133 L314 146Z" fill={paint("collar")}/>
    <path d="M298 107 L308 248 H332 L333 133 L314 146Z" fill={paint("pique")}/>
    <path d="M333 129 L332 248 H308 L307 150 M309 228 L331 246 M331 228 L309 246 M309 227 H331" stroke="#77a184" strokeOpacity=".6" strokeDasharray="2 1.5" fill="none"/>
    <use href={`#${id}-lapel`}/>
    <use href={`#${id}-lapel`} transform="translate(640) scale(-1 1)"/>
    <use href={`#${id}-button`} x="302" y="124"/>
    <use href={`#${id}-button`} x="320" y="164"/>
    <use href={`#${id}-button`} x="320" y="209"/>
  </>;
}

function Knit({ id, cardigan }: { id: string; cardigan: boolean }) {
  const paint = (name: string) => `url(#${id}-${name})`;
  const [dark, mid, light, glint] = cardigan
    ? ["#34121e", "#72283c", "#973e53", "#e89196"]
    : ["#867663", "#d4c6b2", "#f4ecdf", "#fffef2"];
  const arm = "M157 106 Q110 117 99 171 C71 264 62 393 30 524 L24 569 L111 585 L121 536 Q149 428 172 284Z";
  const body = "M251 56 L157 106 Q123 177 158 287 C161 374 139 473 151 540 L156 591 Q320 609 484 591 L489 540 C501 473 479 374 482 287 Q517 177 483 106 L389 56Z";
  const neck = "M245 57 Q320 20 395 57 C395 157 245 157 245 57Z";
  const band = "M151 540 Q320 555 489 540 L484 591 Q320 609 156 591Z";
  return <>
    <defs>
      <linearGradient id={`${id}-wool`}>
        <stop stopColor={dark}/><stop offset=".1" stopColor={mid}/><stop offset=".27" stopColor={light}/>
        <stop offset=".45" stopColor={mid}/><stop offset=".6" stopColor={light}/>
        <stop offset=".84" stopColor={mid}/><stop offset=".94" stopColor={light}/><stop offset="1" stopColor={dark}/>
      </linearGradient>
      <linearGradient id={`${id}-sleeve`}>
        <stop stopColor={mid}/><stop offset=".32" stopColor={light}/><stop offset=".69" stopColor={mid}/><stop offset="1" stopColor={dark}/>
      </linearGradient>
      <pattern id={`${id}-rib`} width="6" height="6" patternUnits="userSpaceOnUse">
        <path d="M1 0v6" stroke={dark} strokeWidth="2" opacity=".7"/>
        <path d="M4 0v6" stroke={glint} strokeWidth="2" opacity=".56"/>
      </pattern>
      <pattern id={`${id}-stitch`} width="5" height="6" patternUnits="userSpaceOnUse">
        <path d="m0 1 2.5 4L5 1" fill="none" stroke={dark} strokeWidth="1.5" opacity=".49"/>
        <path d="m.5 2 2 4" stroke={glint} strokeWidth="2" opacity=".68"/>
      </pattern>
      <pattern id={`${id}-cable`} width="48" height="64" patternUnits="userSpaceOnUse" x="8">
        <path d="M4 0v64M44 0v64" stroke={dark} strokeWidth="3" opacity=".48"/>
        <path d="M9 0v64M39 0v64" stroke={glint} strokeWidth="4"/>
        <g fill="none" strokeLinecap="round">
          <path d="M16 0C16 12 32 15 32 32S16 51 16 64M32 0C32 12 16 15 16 32S32 51 32 64" stroke={dark} strokeWidth="14" opacity=".56"/>
          <path d="M16 0C16 12 32 15 32 32S16 51 16 64M32 0C32 12 16 15 16 32S32 51 32 64" stroke={light} strokeWidth="10"/>
          <path d="M31 6Q29 13 17 24M31 39Q27 47 17 55" stroke={dark} strokeWidth="12" opacity=".42"/>
          <path d="M30 5Q26 13 17 22M30 38Q25 46 17 53" stroke={glint} strokeWidth="8"/>
        </g>
      </pattern>
      <pattern id={`${id}-texture`} href={`#${id}-${cardigan ? "rib" : "cable"}`} patternTransform="rotate(10)"/>
      <g id={`${id}-arm`}>
        <path d={arm} fill={paint("sleeve")}/>
        <path d={arm} fill={paint("texture")} opacity={cardigan ? ".36" : ".74"}/>
        <path d="M32 517 121 533 111 585 24 569Z" fill={mid}/>
        <path d="M32 517 121 533 111 585 24 569Z" fill={paint("rib")}/>
      </g>
    </defs>
    <use href={`#${id}-arm`}/>
    <use href={`#${id}-arm`} transform="translate(640) scale(-1 1)"/>
    <path d={body} fill={paint("wool")}/>
    {!cardigan && <path d={body} fill={paint("cable")} opacity=".82"/>}
    <path d={body} fill={paint("stitch")} opacity=".84"/>
    <path d={band} fill={paint("wool")}/>
    <path d={band} fill={paint("rib")}/>
    <path d="M157 108 Q123 177 158 287 M483 108 Q517 177 482 287 M151 540 Q320 555 489 540" fill="none" stroke={dark} strokeWidth="3" opacity=".62"/>
    {cardigan ? <>
      <path d="M251 56 Q320 20 389 56 L320 249Z" fill={dark}/>
      <path d="M251 56 Q320 20 389 56 L320 249Z" fill={paint("stitch")} opacity=".5"/>
      {[false, true].map(right => <g key={String(right)} transform={right ? "translate(640) scale(-1 1)" : undefined}>
        <path d="M165 389 272 413 268 504 Q217 523 169 495Z" fill={mid} stroke={dark} strokeWidth="2"/>
        <path d="M165 389 272 413 268 504 Q217 523 169 495Z" fill={paint("stitch")}/>
        <path d="M165 389 272 413 271 434 166 411Z" fill={paint("rib")}/>
        <path d="M237 61 262 50 335 248 307 259Z" fill={mid}/>
        <path d="M237 61 262 50 335 248 307 259Z" fill={paint("rib")}/>
      </g>)}
      <path d="M306 244H335V598H306Z" fill={mid} stroke={dark}/>
      <path d="M306 244H335V598H306Z" fill={paint("rib")}/>
      {[263, 339, 415, 491, 567].map(y => <g key={y} transform={`translate(320 ${y})`}>
        <circle cy="2" r="10" fill="#2a1915"/>
        <circle r="8" fill="#533428" stroke="#ca9871" strokeWidth="1.8"/>
        <path d="M-3 0h6" stroke="#d8ad82" strokeWidth="2"/>
      </g>)}
    </> : <>
      <path d={neck} fill={mid} stroke={dark} strokeWidth="2"/>
      <path d={neck} fill={paint("rib")}/>
      <path d="M264 62 Q320 36 376 62 C372 126 268 126 264 62Z" fill={dark}/>
      <path d="M263 62 Q320 36 377 62" stroke={light} strokeWidth="4" fill="none"/>
      <path d="M249 64 C253 152 387 152 391 64" stroke={glint} strokeWidth="4" fill="none"/>
    </>}
  </>;
}

function Fragrance({ id }: { id: string }) {
  return <>
    <defs>
      <linearGradient id={`${id}-glass`}>
        <stop stopColor="#583314"/><stop offset=".05" stopColor="#e5a755"/>
        <stop offset=".13" stopColor="#fff3c6"/><stop offset=".22" stopColor="#e2a64c"/>
        <stop offset=".67" stopColor="#c07a29"/><stop offset=".87" stopColor="#9d5316"/>
        <stop offset=".94" stopColor="#efd19a"/><stop offset="1" stopColor="#65340f"/>
      </linearGradient>
      <linearGradient id={`${id}-cap`}>
        <stop stopColor="#111"/><stop offset=".19" stopColor="#494641"/>
        <stop offset=".47" stopColor="#151411"/><stop offset=".92" stopColor="#090906"/><stop offset="1" stopColor="#39332b"/>
      </linearGradient>
    </defs>
    <rect x="271" y="158" width="98" height="65" fill={`url(#${id}-glass)`}/>
    <rect x="233" y="62" width="174" height="120" rx="12" fill={`url(#${id}-cap)`}/>
    <path d="M236 170H404" stroke="#b99159" strokeWidth="4"/>
    <rect x="161" y="209" width="318" height="366" rx="28" fill="#faf7ea" stroke="#aa926e" strokeWidth="5"/>
    <rect x="170" y="221" width="300" height="330" rx="24" fill={`url(#${id}-glass)`}/>
    <path d="M192 237H446L430 262H206Z" fill="#fff1c8" opacity=".73"/>
    <path d="M182 513 216 530H425L458 513 445 548H195Z" fill="#71340c" opacity=".73"/>
    <path d="M191 256V496M454 243V516" fill="none" stroke="white" strokeWidth="7" opacity=".71"/>
    <path d="M184 561H456" stroke="#dbb985" strokeWidth="6"/>
    <rect x="234" y="305" width="172" height="135" fill="#fffbef"/>
    <rect x="242" y="313" width="156" height="119" fill="none" stroke="#c3a273" strokeWidth="2"/>
    <path d="M320 329Q281 386 320 402Q359 386 320 329Z" fill="none" stroke="#ab8144" strokeWidth="4"/>
  </>;
}

export function Studio({ look }: { look: Look }) {
  const id = useId();
  return <svg className="artwork" viewBox="0 0 640 640" aria-hidden="true" focusable="false">
    {look === "polo" && <Polo id={id}/>}
    {(look === "cardigan" || look === "knit") && <Knit id={id} cardigan={look === "cardigan"}/>}
    {look === "fragrance" && <Fragrance id={id}/>}
    {look === "pair" && <>
      <g transform="translate(4 24) scale(.85)"><Knit id={id} cardigan={false}/></g>
      <g transform="translate(342 300) scale(.53)"><Fragrance id={id}/></g>
    </>}
  </svg>;
}
