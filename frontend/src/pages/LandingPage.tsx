import { useState } from "react";
import { Link } from "react-router-dom";
import { m } from "motion/react";
import {
  ArrowRight,
  FolderTree,
  Layers,
  Rotate3D,
  ShieldCheck,
  Sparkles,
  Zap,
} from "lucide-react";
import { Logo } from "../components/brand/Logo";
import { SeoHead } from "../components/seo/SeoHead";
import { useAiEnabled } from "../hooks/useQueries";
import { useAuthStore } from "../stores/authStore";

export default function LandingPage() {
  const user = useAuthStore((s) => s.user);
  const aiEnabled = useAiEnabled();
  const [demoFlipped, setDemoFlipped] = useState(false);

  const description = aiEnabled
    ? "Spaced-repetition memorizer with nested study folders, interactive multiple-choice & 3D flashcards, and a built-in AI study assistant."
    : "Spaced-repetition memorizer with nested study folders, interactive multiple-choice & 3D flashcards, and smart review scheduling.";

  const landingJsonLd = {
    "@context": "https://schema.org",
    "@type": "WebApplication",
    name: "Memoriq",
    applicationCategory: "EducationalApplication",
    operatingSystem: "Any",
    description,
    offers: { "@type": "Offer", price: "0", priceCurrency: "USD" },
  };

  const features = [
    {
      icon: Zap,
      title: "Smart Review Timing",
      body: "Cards reschedule across natural intervals—Again (30s–1m), Hard (5m–10m), Medium (12h–1d), and Easy (3d–5d)—so reviews never pile up.",
    },
    {
      icon: FolderTree,
      title: "Nested Study Folders",
      body: "Organize any subject as deeply as you like with instant due, practiced, and total card counts at every level.",
    },
    {
      icon: ShieldCheck,
      title: "Never Lose Your Place",
      body: "Refresh mid-session or step away briefly—your active queue saves continuously and picks up on the exact card.",
    },
    ...(aiEnabled
      ? [
          {
            icon: Sparkles,
            title: "Built-In Study Assistant",
            body: "Create up to 20 practice cards from notes in the background and open instant analogies, mnemonics, or explanations right beside any card.",
          },
        ]
      : []),
    {
      icon: Layers,
      title: aiEnabled ? "Three Ways to Create" : "Two Ways to Create",
      body: aiEnabled
        ? "Build flashcards manually with fill-in-the-blank previews, bulk-import JSON decks, or generate study sets with AI."
        : "Build flashcards manually with fill-in-the-blank previews or bulk-import JSON decks in seconds.",
    },
    {
      icon: Rotate3D,
      title: "Effortless on Any Screen",
      body: "Smooth 3D card flips, crisp keyboard shortcuts, and matching mobile and desktop study flows.",
    },
  ];

  return (
    <div className="min-h-dvh overflow-x-clip bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <SeoHead
        title="Memoriq — Forget Less. Master Faster."
        description={description}
        canonicalPath="/"
        jsonLd={landingJsonLd}
      />

      {/* Sticky Header */}
      <header className="sticky top-0 z-30 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link to="/" className="inline-flex items-center">
            <Logo />
          </Link>
          <nav className="flex items-center gap-2 sm:gap-3" aria-label="Primary">
            {user ? (
              <Link
                to="/dashboard"
                className="touch-target inline-flex items-center gap-2 rounded-xl bg-[var(--brand)] px-4 py-2 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)]"
              >
                Open Dashboard
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
            ) : (
              <>
                <Link
                  to="/login"
                  className="touch-target inline-flex items-center rounded-xl px-4 py-2 text-sm font-semibold text-[var(--text-secondary)] transition hover:bg-[var(--bg-muted)] hover:text-[var(--text-primary)]"
                >
                  Sign in
                </Link>
                <Link
                  to="/signup"
                  className="touch-target inline-flex items-center gap-1.5 rounded-xl bg-[var(--brand)] px-4 py-2 text-sm font-bold text-white transition hover:bg-[var(--brand-hover)]"
                >
                  Start free
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-12 sm:px-6 sm:py-16 lg:grid-cols-12 lg:py-24">
          <div className="space-y-6 lg:col-span-7">
            <span className="inline-flex items-center gap-2 rounded-full border border-indigo-400/30 bg-indigo-500/10 px-3.5 py-1.5 text-xs font-bold text-indigo-700 dark:text-indigo-200">
              {aiEnabled ? (
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <Zap className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {aiEnabled
                ? "Smart Spaced Repetition · Built-In Study Assistant"
                : "Smart Spaced Repetition · Nested Study Folders"}
            </span>
            <h1 className="font-display text-4xl leading-[1.08] font-extrabold tracking-tight text-[var(--text-primary)] sm:text-5xl lg:text-6xl">
              Forget less.
              <br />
              <span className="bg-gradient-to-r from-indigo-600 to-violet-600 bg-clip-text text-transparent dark:from-indigo-400 dark:to-violet-400">
                Master faster.
              </span>
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-[var(--text-secondary)] sm:text-lg">
              {aiEnabled
                ? "Memoriq turns dense notes, textbooks, and exam syllabi into a distraction-free study studio with interactive MCQs, 3D flashcards, nested folders, and instant explanations whenever you need a hint."
                : "Memoriq turns dense notes, textbooks, and exam syllabi into a distraction-free study studio with interactive MCQs, 3D flashcards, and nested folders synced across every device."}
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                to={user ? "/dashboard" : "/signup"}
                className="touch-target inline-flex items-center gap-2 rounded-2xl bg-[var(--brand)] px-6 py-3.5 text-sm font-bold text-white shadow-sm transition hover:bg-[var(--brand-hover)]"
              >
                {user ? "Open your workspace" : "Create free account"}
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </Link>
              <Link
                to="/login"
                className="touch-target inline-flex items-center rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-6 py-3.5 text-sm font-semibold text-[var(--text-primary)] transition hover:bg-[var(--bg-muted)]"
              >
                Sign in
              </Link>
            </div>
          </div>

          {/* Interactive 3D Mini-Flashcard Demo */}
          <div className="lg:col-span-5">
            <div className="flip-scene mx-auto max-w-md">
              <button
                type="button"
                onClick={() => setDemoFlipped((f) => !f)}
                aria-pressed={demoFlipped}
                className="w-full cursor-pointer rounded-2xl text-left"
              >
                <m.div
                  className="flip-card-inner grid min-h-[260px] w-full"
                  animate={{ rotateY: demoFlipped ? 180 : 0 }}
                  transition={{ type: "spring", stiffness: 260, damping: 24 }}
                >
                  <div className="flip-face surface-elevated col-start-1 row-start-1 flex flex-col justify-between p-6 sm:p-7">
                    <div className="flex items-center justify-between">
                      <span className="rounded-lg bg-violet-500/12 px-2.5 py-1 text-xs font-bold text-violet-700 dark:text-violet-200">
                        Interactive Preview
                      </span>
                      <span className="text-xs font-medium text-[var(--text-muted)]">
                        Q/A Front
                      </span>
                    </div>
                    <p className="my-6 text-center font-display text-lg font-bold leading-snug text-[var(--text-primary)] sm:text-xl">
                      How does Memoriq keep difficult cards fresh during a study session?
                    </p>
                    <p className="flex items-center justify-center gap-1.5 text-xs font-medium text-[var(--brand)]">
                      <Rotate3D className="h-4 w-4" aria-hidden="true" />
                      Tap to flip card
                    </p>
                  </div>

                  <div className="flip-face flip-face-back surface-elevated col-start-1 row-start-1 flex flex-col justify-between border-emerald-500/40 bg-gradient-to-br from-[var(--bg-elevated)] to-emerald-500/8 p-6 sm:p-7">
                    <div className="flex items-center justify-between">
                      <span className="rounded-lg bg-emerald-500/15 px-2.5 py-1 text-xs font-bold text-emerald-700 dark:text-emerald-200">
                        Active Recall
                      </span>
                      <span className="text-xs font-medium text-[var(--text-muted)]">
                        Answer
                      </span>
                    </div>
                    <div className="my-6 text-center">
                      <p className="font-display text-2xl font-extrabold text-emerald-600 dark:text-emerald-400">
                        Keeps looping back
                      </p>
                      <p className="mt-2 text-sm text-[var(--text-secondary)]">
                        Cards rated Again (30s–1m) or Hard (5m–10m) resurface automatically until you master them.
                      </p>
                    </div>
                    <p className="flex items-center justify-center gap-1.5 text-xs font-medium text-[var(--text-muted)]">
                      <Rotate3D className="h-4 w-4" aria-hidden="true" />
                      Tap to flip back
                    </p>
                  </div>
                </m.div>
              </button>
            </div>
          </div>
        </section>

        {/* Features Grid */}
        <section
          aria-labelledby="features-heading"
          className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]/60 py-14 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-4 sm:px-6">
            <div className="mx-auto max-w-2xl text-center">
              <h2
                id="features-heading"
                className="font-display text-2xl font-extrabold tracking-tight sm:text-3xl"
              >
                Designed for effortless retention
              </h2>
              <p className="mt-2 text-sm text-[var(--text-secondary)] sm:text-base">
                Stay focused on learning—every folder and study card works seamlessly across phone and desktop.
              </p>
            </div>

            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {features.map(({ icon: Icon, title, body }) => (
                <article key={title} className="surface-card p-6">
                  <div className="mb-4 inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--brand-soft)] text-[var(--brand)]">
                    <Icon className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <h3 className="text-base font-bold text-[var(--text-primary)]">{title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-[var(--text-secondary)]">
                    {body}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-[var(--border-subtle)] py-8">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 text-xs text-[var(--text-muted)] sm:px-6">
          <Logo compact />
          <p>© {new Date().getFullYear()} Memoriq · Spaced-repetition studio</p>
          <div className="flex gap-4">
            <Link to="/login" className="hover:text-[var(--text-primary)]">
              Sign in
            </Link>
            <Link to="/signup" className="hover:text-[var(--text-primary)]">
              Sign up
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
