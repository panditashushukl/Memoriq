/**
 * Lightweight build-time static HTML pre-renderer for public SEO routes (/, /login, /signup).
 * Injects crawlable semantic HTML & route-specific metadata directly into dist/*.html so crawlers
 * receive full content immediately without waiting for JS hydration.
 */
import fs from "node:fs";
import path from "node:path";

const distDir = path.resolve(process.cwd(), "dist");
const baseHtml = fs.readFileSync(path.join(distDir, "index.html"), "utf-8");

const routes = [
  {
    out: "index.html",
    title: "Memoriq — Forget Less. Master Faster.",
    description:
      "Master complex subjects with adaptive spaced repetition, nested folders, dynamic MCQ & 3D flashcards, fault-tolerant queues, and LangGraph-powered Gemini AI tutoring.",
    canonical: "https://memoriq.app/",
    body: `<main class="sr-only" aria-hidden="true"><h1>Forget less. Master faster.</h1><p>Memoriq combines adaptive spaced repetition (1m, 10m, 1d, 5d, and 20d Easy escalation), arbitrarily nested folders, structured JSON & AI batch card creation, fault-tolerant revision queues, and a per-question Gemini AI tutor.</p><nav><a href="/login">Sign in</a> <a href="/signup">Create free account</a></nav></main>`,
  },
  {
    out: "login/index.html",
    title: "Sign in — Memoriq",
    description: "Sign in to Memoriq to resume your active spaced-repetition queue and nested study folders.",
    canonical: "https://memoriq.app/login",
    body: `<main class="sr-only" aria-hidden="true"><h1>Sign in to Memoriq</h1><p>Access your personalized spaced-repetition decks, due queue, and pinned AI study notes.</p></main>`,
  },
  {
    out: "signup/index.html",
    title: "Create your account — Memoriq",
    description: "Start memorizing faster for free with Memoriq. Build nested folders, import JSON decks, and generate AI flashcards.",
    canonical: "https://memoriq.app/signup",
    body: `<main class="sr-only" aria-hidden="true"><h1>Create your Memoriq account</h1><p>Start building high-retention MCQ and Q/A flashcard decks with adaptive spaced repetition.</p></main>`,
  },
];

for (const route of routes) {
  let html = baseHtml
    .replace(/<title>.*?<\/title>/s, `<title>${route.title}</title>`)
    .replace(
      /<meta\s+name="description"\s+content="[^"]*"\s*\/?>/s,
      `<meta name="description" content="${route.description}" />`
    )
    .replace("<!--app-html-->", route.body)
    .replace(
      "</head>",
      `  <link rel="canonical" href="${route.canonical}" />\n  </head>`
    );

  const outPath = path.join(distDir, route.out);
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, html, "utf-8");
}
console.log(`Pre-rendered ${routes.length} public SEO routes into dist/.`);
