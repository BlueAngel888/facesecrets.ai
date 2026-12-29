import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./index.css";

// Localized home pages live at /ro/, /de/, ... so each language has its own
// indexable URL; ?lang= is still honoured for older links.
const PATH_LANGUAGES = ["ro", "de", "it", "fr", "es", "zh", "ar", "ja"];

function pageRequest() {
  const { pathname, search } = window.location;
  const query = new URLSearchParams(search);
  const segments = pathname.split("/").filter(Boolean);
  if (pathname === "/success") return { path: `/api/success${search}`, known: true };
  if (pathname === "/cancel") return { path: "/api/cancel", known: true };
  const isHome = segments.length === 0 || (segments.length === 1 && (segments[0] === "index.html" || PATH_LANGUAGES.includes(segments[0])));
  if (segments.length === 1 && PATH_LANGUAGES.includes(segments[0]) && !query.has("lang")) query.set("lang", segments[0]);
  return { path: `/api/page?${query}`, known: isHome };
}

function markNotFound() {
  const robots = document.querySelector('meta[name="robots"]') || document.head.appendChild(document.createElement("meta"));
  robots.setAttribute("name", "robots");
  robots.setAttribute("content", "noindex");
}

const WAITING = {
  en: ["Your report is being written", "This usually takes about a minute. Please keep this page open."],
  ro: ["Raportul tău se scrie acum", "Durează de obicei cam un minut. Te rugăm să lași pagina deschisă."],
  de: ["Dein Bericht wird geschrieben", "Das dauert meist etwa eine Minute. Bitte lass diese Seite geöffnet."],
  fr: ["Ton rapport est en cours de rédaction", "Cela prend en général environ une minute. Garde cette page ouverte."],
  it: ["Stiamo scrivendo il tuo report", "Di solito serve circa un minuto. Lascia aperta questa pagina."],
  es: ["Estamos escribiendo tu informe", "Suele tardar alrededor de un minuto. Mantén esta página abierta."],
  zh: ["正在撰写你的报告", "通常需要大约一分钟，请保持此页面打开。"],
  ja: ["レポートを作成しています", "通常は約 1 分かかります。このページを開いたままにしてください。"],
  ar: ["نكتب تقريرك الآن", "يستغرق ذلك عادة نحو دقيقة. يُرجى إبقاء هذه الصفحة مفتوحة."],
};
const STEPS = ["01", "02", "03"];

function Waiting() {
  let language = "en";
  try { language = window.localStorage?.getItem("fs_lang") || "en"; } catch { /* private mode */ }
  const [title, detail] = WAITING[language] || WAITING.en;
  const [step, setStep] = useState(0);
  useEffect(() => { const timer = setInterval(() => setStep(value => Math.min(value + 1, 2)), 18000); return () => clearInterval(timer); }, []);
  return <div className="shell" dir={language === "ar" ? "rtl" : "ltr"}><main className="container result" aria-live="polite"><div>
    <div className="waiting-orb" aria-hidden="true" />
    <h1 className="serif waiting-title">{title}</h1><p>{detail}</p>
    <div className="waiting-steps">{STEPS.map((label, index) => <span key={label} className={index <= step ? "active" : ""}>{label}</span>)}</div>
  </div></main></div>;
}

function Bootstrap() {
  const [data, setData] = useState(null);

  useEffect(() => {
    const { path, known } = pageRequest();
    if (!known) markNotFound();
    fetch(path, { credentials: "include" })
      .then(response => response.json())
      .then(payload => payload && setData(known ? payload : { ...payload, page: "error", error: "This page does not exist. Start again from the home page." }))
      .catch(() => setData({ page: "error", error: "The application could not start." }));
  }, []);

  useEffect(() => {
    // The static guide section under the app only belongs on the home page.
    const seoHome = document.getElementById("seo-home");
    if (seoHome && data) seoHome.hidden = (data.page || "home") !== "home";
  }, [data]);

  if (data) return <App {...data} />;
  // The success page writes the report before it answers, which takes about
  // a minute: show that work is happening instead of a blank screen.
  return window.location.pathname === "/success" ? <Waiting /> : null;
}

createRoot(document.getElementById("root")).render(<Bootstrap />);
