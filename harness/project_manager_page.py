# Copyright (c) 2026 KpiMinds LLC. Licensed under the Apache License, Version 2.0; see LICENSE. SPDX-License-Identifier: Apache-2.0
"""Human-facing Projects landing page for the stable manager process."""

PAGE = r'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>NoMoreHappyPath</title>
  <link rel="icon" type="image/png" href="/favicon.png?v=2">
  <style>
    :root {
      color-scheme: light;
      --ink: #142033;
      --muted: #65738a;
      --subtle: #8b97aa;
      --line: #dfe5ec;
      --paper: #f3f6fa;
      --card: #ffffff;
      --nav: #0d1728;
      --blue: #365cf5;
      --blue-strong: #2847d7;
      --blue-soft: #edf1ff;
      --green: #087a55;
      --green-soft: #e9f8f1;
      --amber: #9a5b0a;
      --amber-soft: #fff6e5;
      --red: #b42318;
      --red-soft: #fff0ee;
      --shadow: 0 18px 48px rgba(23, 36, 58, .08);
    }
    * { box-sizing: border-box; }
    html, body { height: 100%; overflow: hidden; }
    html { background: var(--paper); }
    body { margin: 0; display: flex; flex-direction: column; color: var(--ink); background: var(--paper); font: 15px/1.5 Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    button, input, textarea, select { font: inherit; }
    button { cursor: pointer; }
    button:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible { outline: 3px solid rgba(54, 92, 245, .25); outline-offset: 2px; }
    [hidden] { display: none !important; }

    .topbar { position: relative; z-index: 10; flex: none; height: 68px; display: flex; align-items: center; padding: 0 34px; background: rgba(13, 23, 40, .97); color: white; box-shadow: 0 1px 0 rgba(255,255,255,.08); backdrop-filter: blur(14px); }
    .brand { display: flex; align-items: center; gap: 11px; min-width: 230px; font-size: 16px; font-weight: 780; letter-spacing: -.01em; }
    .brand-mark { width: 30px; height: 30px; display: grid; place-items: center; border-radius: 9px; color: white; background: linear-gradient(145deg, #5576ff, #7a52f5); box-shadow: 0 8px 20px rgba(83, 91, 245, .35); }
    .brand-logo { width: 30px; height: 30px; border-radius: 8px; object-fit: contain; }
    .nav { display: flex; align-items: center; gap: 5px; height: 100%; }
    .nav button { height: 40px; border: 0; border-radius: 9px; padding: 0 15px; color: #9eabc0; background: transparent; font-weight: 680; }
    .nav button:hover { color: white; background: rgba(255,255,255,.07); }
    .nav button[aria-current="page"] { color: white; background: rgba(255,255,255,.1); }
    .connection { margin-left: auto; display: inline-flex; align-items: center; gap: 8px; color: #cbd5e5; font-size: 13px; font-weight: 650; }
    .connection-dot { width: 8px; height: 8px; border-radius: 50%; background: #42d69a; box-shadow: 0 0 0 4px rgba(66,214,154,.12); }

    .page { flex: 1; min-height: 0; width: min(1180px, calc(100% - 48px)); margin: 0 auto; padding: 24px 0 18px; overflow: hidden; }
    #projects-page { height: 100%; min-height: 0; display: flex; flex-direction: column; }
    #settings-page, #help-page, #legal-page { height: 100%; min-height: 0; overflow-y: auto; }
    .hero { display: flex; align-items: center; justify-content: space-between; gap: 32px; margin-bottom: 16px; }
    .eyebrow { margin-bottom: 4px; color: var(--blue); font-size: 12px; font-weight: 820; letter-spacing: .1em; text-transform: uppercase; }
    h1 { margin: 0; font-size: 38px; line-height: 1.08; letter-spacing: -.045em; }
    .hero-copy { max-width: 650px; margin: 5px 0 0; color: var(--muted); font-size: 14px; }
    .hero-actions, .actions, .dialog-actions { display: flex; align-items: center; gap: 10px; }
    .button { appearance: none; border: 1px solid transparent; border-radius: 10px; min-height: 42px; padding: 9px 15px; color: white; background: var(--blue); font-weight: 740; box-shadow: 0 5px 14px rgba(54,92,245,.18); transition: transform .12s ease, background .12s ease, border-color .12s ease; }
    .button:hover { background: var(--blue-strong); transform: translateY(-1px); }
    .button.secondary { color: #33415a; background: white; border-color: var(--line); box-shadow: 0 2px 5px rgba(23,36,58,.04); }
    .button.secondary:hover { color: var(--blue); border-color: #b9c5e8; background: #fafbff; }
    .button.ghost { color: var(--muted); background: transparent; box-shadow: none; }
    .button.danger { color: var(--red); background: var(--red-soft); border-color: #ffd5d0; box-shadow: none; }
    .button:disabled { cursor: not-allowed; opacity: .52; transform: none; }

    .summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 8px; }
    .summary-card { min-height: 58px; padding: 9px 14px; border: 1px solid var(--line); border-radius: 14px; background: rgba(255,255,255,.72); }
    .summary-label { color: var(--muted); font-size: 12px; font-weight: 760; text-transform: uppercase; letter-spacing: .06em; }
    .summary-value { margin-top: 0; font-size: 22px; line-height: 1.2; font-weight: 790; letter-spacing: -.03em; }
    .summary-note { color: var(--subtle); font-size: 12px; }

    .list-head { display: flex; align-items: center; justify-content: space-between; margin: 10px 0 8px; }
    .list-head h2 { margin: 0; font-size: 17px; letter-spacing: -.015em; }
    .list-note { color: var(--subtle); font-size: 13px; }
    #projects { flex: 1; min-height: 0; display: grid; grid-auto-rows: max-content; align-content: start; gap: 10px; overflow-y: auto; overscroll-behavior: contain; scrollbar-gutter: stable; padding: 8px 10px 12px 8px; border: 1px solid var(--line); border-radius: 18px; background: rgba(255,255,255,.38); box-shadow: inset 0 1px 2px rgba(23,36,58,.035); }
    #projects::-webkit-scrollbar { width: 10px; }
    #projects::-webkit-scrollbar-track { background: transparent; }
    #projects::-webkit-scrollbar-thumb { border: 3px solid var(--paper); border-radius: 999px; background: #c2ccd9; }
    .project { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 16px; padding: 16px; overflow: hidden; border: 1px solid var(--line); border-radius: 16px; background: var(--card); box-shadow: 0 2px 4px rgba(23,36,58,.025); transition: border-color .16s ease, box-shadow .16s ease, transform .16s ease; }
    .project::before { content: ""; position: absolute; inset: 0 auto 0 0; width: 4px; background: #cad3df; }
    .project.active::before { background: var(--blue); }
    .project.running::before { background: #18a873; }
    .project.stopped::before { background: #e39a2d; }
    .project.paused::before { background: #7756b7; }
    .project.unhealthy::before { background: #e06457; }
    .project.obsolete-model { border-color: #e06457; background: var(--red-soft); }
    .project.obsolete-model::before { background: #e06457; }
    .obsolete-notice { margin: 10px 0 4px; padding: 10px 12px; border-radius: 10px; border: 1px solid #e06457; background: #fff; color: var(--ink); font-size: 14px; line-height: 1.4; }
    .obsolete-notice strong { color: var(--red); }
    .obsolete-notice ul { margin: 6px 0 6px; padding-left: 20px; }
    @media (prefers-color-scheme: dark) { .obsolete-notice { background: #2a1513; } }
    .project:hover { border-color: #c8d2df; box-shadow: var(--shadow); transform: translateY(-1px); }
    .project-top { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .project h3 { margin: 0; font-size: 19px; line-height: 1.25; letter-spacing: -.02em; }
    .badges { display: inline-flex; gap: 6px; flex-wrap: wrap; }
    .badge { display: inline-flex; align-items: center; min-height: 24px; border-radius: 999px; padding: 3px 9px; font-size: 10px; font-weight: 820; letter-spacing: .04em; text-transform: uppercase; }
    .badge.open { color: #2847d7; background: var(--blue-soft); }
    .badge.running { color: var(--green); background: var(--green-soft); }
    .badge.idle { color: #637084; background: #eef2f6; }
    .badge.stopped { color: #85510a; background: #fff0d5; }
    .badge.paused { color: #5a398e; background: #f0eaff; }
    .badge.bad { color: var(--red); background: var(--red-soft); }
    .badge.waiting { color: #fff; background: var(--red); animation: waiting-blink 1.1s steps(2, start) infinite; }
    .waiting-banner { margin: 0 0 18px; padding: 18px 22px; border-radius: 16px; background: var(--red); color: #fff; font-size: 18px; font-weight: 800; line-height: 1.35; box-shadow: 0 14px 36px rgba(180, 35, 24, .28); animation: waiting-blink 1.1s steps(2, start) infinite; }
    .waiting-banner p { margin: 8px 0 0; font-size: 15px; font-weight: 600; }
    .limit-notice { margin: 0 0 18px; padding: 14px 20px; border-radius: 14px; background: #fff7e0; color: #4a3500; border: 1px solid #e3c766; font-size: 15px; line-height: 1.4; }
    .limit-notice p { margin: 4px 0; }
    @media (prefers-color-scheme: dark) { .limit-notice { background: #3a2f0d; color: #f4e3a6; border-color: #7a6420; } }
    .waiting-banner small { display: block; margin-top: 10px; font-size: 13px; font-weight: 500; opacity: .92; }
    @keyframes waiting-blink { 50% { background: #7a1610; } }
    @media (prefers-reduced-motion: reduce) { .waiting-banner, .badge.waiting { animation: none; } .waiting-banner { outline: 4px solid #7a1610; } }
    .badge.kind { color: #765314; background: #fff7df; }
    .description { display: -webkit-box; max-width: 760px; min-height: 0; margin: 5px 0 9px; overflow: hidden; color: #4f5e74; font-size: 14px; white-space: pre-line; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
    .description.empty-copy { color: var(--subtle); font-style: italic; }
    .metrics { display: flex; flex-wrap: wrap; gap: 6px 14px; margin-bottom: 8px; }
    .metric { color: var(--muted); font-size: 13px; }
    .metric strong { color: var(--ink); font-weight: 760; }
    .progress { display: flex; gap: 10px; align-items: flex-start; max-width: 780px; padding: 8px 10px; border-radius: 10px; color: #44536a; background: #f7f9fc; font-size: 13px; }
    .progress-icon { flex: none; width: 20px; height: 20px; display: grid; place-items: center; border-radius: 6px; color: var(--blue); background: var(--blue-soft); font-size: 11px; font-weight: 850; }
    .path { display: flex; align-items: center; gap: 7px; min-width: 0; margin-top: 8px; color: var(--subtle); font: 12px/1.35 ui-monospace, SFMono-Regular, Menlo, monospace; }
    .path span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .project-side { min-width: 150px; display: flex; flex-direction: column; align-items: flex-end; justify-content: space-between; gap: 9px; }
    .last-active { color: var(--subtle); font-size: 12px; text-align: right; }
    .actions { justify-content: flex-end; flex-wrap: wrap; }
    .actions .button { min-height: 38px; padding: 7px 12px; font-size: 13px; }

    .empty, .skeleton { border: 1px dashed #cbd4df; border-radius: 16px; padding: 52px 24px; text-align: center; color: var(--muted); background: rgba(255,255,255,.55); }
    .empty strong { display: block; margin-bottom: 5px; color: var(--ink); font-size: 18px; }
    .skeleton { min-height: 150px; display: grid; place-items: center; }
    .spinner { width: 24px; height: 24px; border: 3px solid #dce3ed; border-top-color: var(--blue); border-radius: 50%; animation: spin .8s linear infinite; }
    @keyframes spin { to { transform: rotate(360deg); } }

    .notice { position: fixed; right: 24px; bottom: 24px; z-index: 20; width: min(420px, calc(100% - 48px)); padding: 13px 15px; border: 1px solid #d9e1ed; border-radius: 12px; color: #33415a; background: white; box-shadow: 0 18px 50px rgba(23,36,58,.18); }
    .notice.error { color: #8a241d; border-color: #facfc9; background: #fff8f7; }
    .settings-shell { display: grid; gap: 18px; padding-bottom: 30px; }
    .settings-intro { display: flex; justify-content: space-between; gap: 24px; align-items: center; padding: 18px 20px; border: 1px solid #d8e1fb; border-radius: 14px; color: #34425a; background: var(--blue-soft); }
    .settings-intro strong { display: block; margin-bottom: 3px; color: var(--ink); }
    .settings-intro p { margin: 0; color: var(--muted); font-size: 13px; }
    .settings-cards { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
    .settings-card { display: grid; align-content: start; gap: 14px; padding: 20px; border: 1px solid var(--line); border-radius: 16px; background: white; box-shadow: 0 2px 5px rgba(23,36,58,.035); }
    .settings-card h2 { margin: 0; font-size: 18px; letter-spacing: -.02em; }
    .settings-card-copy { min-height: 40px; margin: -8px 0 0; color: var(--muted); font-size: 12px; }
    .settings-card .field { margin: 0; }
    .role-color-swatch { display: inline-block; width: 12px; height: 12px; margin-right: 6px; border-radius: 3px; vertical-align: -1px; }
    .settings-card select, .settings-card input { width: 100%; min-height: 42px; border: 1px solid #cfd7e2; border-radius: 10px; padding: 8px 10px; color: var(--ink); background: white; }
    .connection-result { min-height: 58px; padding: 10px 11px; border-radius: 10px; color: var(--muted); background: #f6f8fb; font-size: 12px; }
    .connection-result.ok { color: var(--green); background: var(--green-soft); }
    .connection-result.bad { color: var(--red); background: var(--red-soft); }
    .openai-card { max-width: 620px; }
    .openai-state { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; color: var(--muted); font-size: 12px; }
    .openai-actions { display: flex; gap: 10px; flex-wrap: wrap; }
    .topbar-version { margin-right: 14px; border: 1px solid rgba(255,255,255,.22); border-radius: 999px; background: transparent; color: #cbd5e5; padding: 5px 12px; font-size: 12px; font-weight: 700; }
    .topbar-version:hover { color: white; border-color: rgba(255,255,255,.45); }
    .settings-footer { display: flex; justify-content: flex-end; align-items: center; gap: 14px; }
    .settings-notice { margin: 0 0 10px; color: var(--ink, #1f2937); background: #f4f1e6; border: 1px solid #e0d9b8; border-radius: 6px; padding: 8px 12px; font-size: 13px; }
    .settings-notice[hidden] { display: none; }
    .settings-error { flex: 1; margin: 0; color: var(--red); font-size: 13px; font-weight: 600; }
    .settings-switch { min-height: 0; margin: 0; font-weight: 600; }
    .help-shell { display: grid; gap: 14px; padding-bottom: 30px; }
    .help-section { min-width: 0; padding: 18px 20px; border: 1px solid var(--line); border-radius: 16px; background: white; box-shadow: 0 2px 5px rgba(23,36,58,.035); overflow-wrap: anywhere; }
    .help-section h2 { margin: 0 0 8px; font-size: 18px; letter-spacing: -.02em; }
    .help-section p { margin: 6px 0; color: #4f5e74; }
    .help-section strong { color: var(--ink); }
    .help-steps, .help-list { margin: 8px 0 0; padding-left: 22px; color: #4f5e74; }
    .help-steps li, .help-list li { margin: 7px 0; }
    .help-code { margin: 8px 0; padding: 10px 12px; border-radius: 9px; background: #0f1b2d; color: #e8eefb; font: 13px/1.5 ui-monospace, Menlo, Consolas, monospace; overflow-x: auto; white-space: pre; }
    .help-section code { font: 13px ui-monospace, Menlo, Consolas, monospace; }
    .help-table { width: 100%; border-collapse: collapse; margin-top: 9px; font-size: 14px; }
    .help-table th, .help-table td { padding: 9px 10px; border-top: 1px solid var(--line); text-align: left; vertical-align: top; }
    .help-table th { color: var(--muted); font-size: 12px; font-weight: 820; letter-spacing: .06em; text-transform: uppercase; }
    .help-callout { margin-top: 10px; padding: 10px 12px; border-left: 3px solid var(--blue); border-radius: 0 9px 9px 0; color: #27476f; background: var(--blue-soft); font-size: 13px; }
    .help-how, .help-find { padding: 18px 20px; border: 1px solid var(--line); border-radius: 16px; background: white; box-shadow: 0 2px 5px rgba(23,36,58,.035); }
    .help-how h2, .help-group-title { margin: 0 0 8px; font-size: 20px; letter-spacing: -.02em; }
    .help-how p { margin: 6px 0; color: #4f5e74; max-width: 760px; }
    .help-phases { list-style: none; margin: 14px 0 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
    .help-phase { padding: 14px 16px; border: 1px solid var(--line); border-top: 4px solid var(--phase, #f5a524); border-radius: 12px; background: white; }
    .help-phase-when { font-size: 12px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; color: #4b5a70; }
    .help-phase h3 { margin: 3px 0 0; font-size: 16px; }
    .help-phase p { margin: 6px 0 0; font-size: 14px; }
    .help-phase ol { margin: 8px 0 0; padding-left: 20px; color: #4f5e74; font-size: 13.5px; }
    .help-find label { font-size: 16px; }
    .help-find input { display: block; width: 100%; box-sizing: border-box; margin-top: 10px; min-height: 44px; padding: 10px 14px; border: 1px solid #b8c4cf; border-radius: 10px; font: inherit; }
    .help-find input:focus-visible, .help-topics a:focus-visible { outline: 3px solid #1d4fd8; outline-offset: 2px; }
    .help-search-status { margin: 8px 0 0; min-height: 1.2em; color: #4b5a70; font-size: 13px; }
    .help-topics { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
    .help-topics a { display: block; padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: white; color: var(--ink); text-decoration: none; min-height: 44px; box-sizing: border-box; }
    .help-topics a:hover { border-color: var(--blue); }
    .help-topics strong { display: block; font-size: 15px; }
    .help-topics span { display: block; margin-top: 3px; color: #4b5a70; font-size: 13px; line-height: 1.4; }
    .help-group { display: grid; gap: 14px; margin-top: 8px; }
    .help-group[hidden], .help-section[hidden], .help-how[hidden], .help-topics[hidden] { display: none; }

    .machine-card { margin-top: 12px; padding: 12px 14px; border: 1px solid var(--line); border-radius: 12px; background: #f8fafc; font-size: 14px; line-height: 1.45; }
    .machine-card.needs { border-color: #e3a34a; background: #fff6e6; color: #4a2e00; }
    .machine-card.ok { border-color: #8bc7a0; background: #eefaf2; color: #0f3b22; }
    .machine-card .machine-line { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; }
    .machine-card small { display: block; margin-top: 4px; font-size: 12.5px; opacity: .9; }
    .machine-steps { display: flex; gap: 14px; flex-wrap: wrap; margin: 8px 0 0; padding: 0; list-style: none; font-size: 13px; }
    .machine-steps .confirmed::before { content: "✓ "; }
    .machine-steps .unknown::before { content: "? "; }
    .machine-busy { display: flex; align-items: center; gap: 10px; margin-top: 12px; font-weight: 650; }
    .machine-identity { margin-top: 12px; padding: 10px 12px; border-radius: 10px; border: 1px solid #e3a34a; background: #fff6e6; color: #4a2e00; font-size: 13.5px; }
    .machine-warning { margin: 12px 0 0; padding: 10px 12px; border-radius: 10px; border: 1px solid #e3a34a; background: #fff6e6; color: #4a2e00; font-size: 13.5px; }
    .machine-warning[hidden] { display: none; }
    .machine-identity code { font: 12px ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere; }
    @media (prefers-color-scheme: dark) { .machine-card { background: #1b2433; } .machine-card.needs, .machine-identity { background: #3a2f0d; color: #f4e3a6; border-color: #7a6420; } .machine-card.ok { background: #12301f; color: #cdeedd; border-color: #2d6a47; } }
    dialog { width: min(560px, calc(100% - 32px)); padding: 0; border: 0; border-radius: 18px; color: var(--ink); background: white; box-shadow: 0 30px 90px rgba(8,18,35,.34); }
    dialog::backdrop { background: rgba(9,17,30,.58); backdrop-filter: blur(3px); }
    .modal { padding: 25px; }
    .modal h2 { margin: 0; font-size: 22px; letter-spacing: -.025em; }
    .modal-copy { margin: 5px 0 18px; color: var(--muted); font-size: 14px; }
    .field { display: grid; gap: 6px; margin-top: 13px; }
    .field label { color: #435168; font-size: 13px; font-weight: 710; }
    .field input, .field textarea { width: 100%; border: 1px solid #cfd7e2; border-radius: 10px; padding: 10px 12px; color: var(--ink); background: white; }
    .field textarea { min-height: 104px; resize: vertical; line-height: 1.5; }
    .field-hint { margin: 0; color: var(--subtle); font-size: 12px; }
    .folder-control { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 9px; align-items: stretch; }
    .folder-control .button { min-height: 44px; box-shadow: none; }
    .folder-list { display: grid; gap: 6px; max-height: 35vh; overflow: auto; margin: 12px 0; }
    .folder-list .button { text-align: left; overflow-wrap: anywhere; }
    #folder-browser { width: min(780px, calc(100% - 32px)); }
    .fb-modal { min-width: 0; }
    .fb-bar { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 8px; margin: 6px 0 10px; }
    .fb-bar .button { min-height: 40px; box-shadow: none; }
    .fb-bar input { min-width: 0; padding: 8px 11px; border: 1px solid var(--line); border-radius: 10px; font: 13px ui-monospace, SFMono-Regular, Menlo, monospace; }
    .fb-body { display: grid; grid-template-columns: 188px minmax(0, 1fr); gap: 10px; height: min(340px, 45vh); }
    .fb-places { overflow: auto; display: grid; align-content: start; gap: 2px; padding: 6px; border: 1px solid var(--line); border-radius: 10px; background: #f8fafc; }
    .fb-places-title { margin: 4px 8px 2px; color: var(--subtle); font-size: 11px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; }
    .fb-place, .fb-item { width: 100%; min-height: 34px; padding: 6px 10px; border: 0; border-radius: 8px; background: transparent; color: #25324a; font: inherit; font-size: 14px; text-align: left; cursor: pointer; overflow-wrap: anywhere; }
    .fb-place:hover, .fb-item:hover { background: #eef2fb; }
    .fb-place[aria-current="true"] { background: #e3e9fb; color: var(--blue); font-weight: 650; }
    .fb-list { overflow: auto; padding: 4px; border: 1px solid var(--line); border-radius: 10px; }
    .fb-list:focus-visible, .fb-place:focus-visible, .fb-item:focus-visible { outline: 2px solid var(--blue); outline-offset: -2px; }
    .fb-item[aria-selected="true"] { background: var(--blue); color: white; }
    .fb-newrow { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 6px; padding: 4px; }
    .fb-newrow input { min-width: 0; padding: 7px 10px; border: 1px solid var(--line); border-radius: 8px; font: inherit; }
    .fb-status { min-height: 20px; margin: 8px 0 0; color: var(--muted); font-size: 13px; }
    .fb-actions { display: flex; align-items: center; gap: 10px; margin-top: 14px; }
    .fb-actions .fb-spacer { flex: 1; }
    @media (max-width: 720px) { .fb-body { grid-template-columns: 1fr; height: min(420px, 60vh); } .fb-places { grid-auto-flow: column; grid-auto-columns: max-content; overflow-x: auto; } .fb-place { width: auto; } }
    .typed-path { flex: 1; min-width: 220px; padding: 8px 11px; border: 1px solid var(--line); border-radius: 10px; }
    .selected-path { min-width: 0; display: flex; align-items: center; padding: 10px 12px; overflow: hidden; border: 1px solid #cfd7e2; border-radius: 10px; color: #526078; background: #f8fafc; font: 12px/1.35 ui-monospace, SFMono-Regular, Menlo, monospace; text-overflow: ellipsis; white-space: nowrap; }
    .selected-path.empty { color: var(--subtle); font-family: inherit; font-style: italic; }
    .folder-preview { margin-top: 7px; padding: 9px 11px; border-radius: 9px; color: #41506a; background: var(--blue-soft); font-size: 12px; overflow-wrap: anywhere; }
    .form-error { min-height: 21px; margin: 12px 0 0; color: var(--red); font-size: 13px; }
    .danger-copy { padding: 12px 14px; border-radius: 10px; color: #7e2b24; background: var(--red-soft); font-size: 13px; }
    .dialog-actions { justify-content: flex-end; margin-top: 21px; }

    /* Keep the first project readable on laptop-height windows while the
       project list remains the only scrolling region. */
    @media (max-height: 700px) and (min-width: 761px) {
      .topbar { height: 58px; }
      .page { padding: 10px 0; }
      .hero { margin-bottom: 8px; }
      .eyebrow { display: none; }
      h1 { font-size: 30px; }
      .hero-copy { margin-top: 2px; font-size: 13px; line-height: 1.25; }
      .summary { gap: 8px; margin-bottom: 4px; }
      .summary-card { min-height: 42px; padding: 5px 10px; }
      .summary-label { font-size: 10px; }
      .summary-value { font-size: 18px; }
      .summary-note { display: none; }
      .list-head { margin: 6px 0 4px; }
      .list-note { font-size: 12px; }
      #projects { gap: 8px; padding: 6px 8px 8px 6px; }
      .project { gap: 10px; padding: 10px 12px; }
      .project h3 { font-size: 16px; }
      .badge { min-height: 20px; padding: 2px 7px; font-size: 9px; }
      .description { margin: 3px 0 5px; font-size: 13px; -webkit-line-clamp: 1; }
      .metrics { gap: 4px 10px; margin-bottom: 5px; }
      .metric { font-size: 12px; }
      .progress { padding: 6px 8px; font-size: 12px; }
      .progress > span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .path { margin-top: 5px; font-size: 11px; }
      .project-side { min-width: 135px; gap: 6px; }
      .last-active { font-size: 11px; }
      .actions .button { min-height: 32px; padding: 5px 9px; font-size: 12px; }
    }

    @media (max-width: 760px) {
      .topbar { height: auto; min-height: 64px; padding: 12px 18px; flex-wrap: wrap; gap: 8px; }
      .brand { min-width: 0; margin-right: auto; }
      .nav { order: 3; flex: 0 0 100%; width: 100%; height: auto; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .nav button { min-width: 0; width: 100%; padding: 0 8px; }
      .connection { font-size: 0; }
      .page { width: calc(100% - 30px); max-width: 1180px; padding: 26px 0 18px; }
      .hero { align-items: flex-start; flex-direction: column; gap: 20px; }
      .hero-actions { width: 100%; }
      .hero-actions .button { flex: 1; }
      .summary { grid-template-columns: 1fr; }
      .settings-cards { grid-template-columns: 1fr; }
      .settings-intro { align-items: flex-start; flex-direction: column; }
      .help-table, .help-table tbody, .help-table tr, .help-table th, .help-table td { display: block; width: 100%; }
      .help-table thead { display: none; }
      .help-table tr { border-top: 1px solid var(--line); padding: 8px 0; }
      .help-table td { border-top: 0; padding: 4px 0; }
      .help-table td:first-child { color: var(--ink); font-weight: 760; }
      .project { grid-template-columns: 1fr; padding: 19px; }
      .project-side { min-width: 0; align-items: stretch; }
      .last-active { text-align: left; }
      .actions { justify-content: flex-start; }
      .folder-control { grid-template-columns: 1fr; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { scroll-behavior: auto !important; transition: none !important; animation-duration: .01ms !important; animation-iteration-count: 1 !important; }
    }
    .metric.waiting-you { color: #8a2c0d; font-weight: 600; }

    /* Mission Control story (2026-10-27): the Now card, the "needs you" banner, the Advanced menu, the regrouped Settings.
       Text colours are chosen for at least 4.5:1 on their backgrounds; no grey body text on the dark bar. */
    :root { --muted: #566680; --subtle: #5c6b82; --mc-muted: #4b5a70; --mc-amber-bg: #fff7e6; --mc-amber-line: #f5c26b; --mc-amber-ink: #78350f; --mc-teal: #14b8a6; --mc-coral: #f97361; --mc-purple: #8b7cf6; }
    .needs-banner { display: grid; gap: 10px; max-height: 38vh; overflow-y: auto; margin: 0 0 14px; padding: 14px 18px; border: 1px solid var(--mc-amber-line); border-radius: 14px; background: var(--mc-amber-bg); color: var(--mc-amber-ink); }
    .needs-banner h2 { margin: 0; font-size: 16px; color: var(--mc-amber-ink); }
    .need-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 16px; justify-content: space-between; padding-top: 8px; border-top: 1px solid var(--mc-amber-line); }
    .need-row:first-of-type { border-top: 0; padding-top: 0; }
    .need-row > div { flex: 1 1 320px; min-width: 0; }
    .need-title { font-weight: 700; font-size: 15px; }
    .need-detail, .need-action { font-size: 14px; color: #7c2d12; overflow-wrap: anywhere; }
    .need-row .button { background: var(--mc-amber-ink); box-shadow: none; }
    .need-row .button:hover { background: #5b2a0b; }
    .project .now-block { margin: 10px 0 2px; }
    .now-label { color: var(--mc-muted); font-size: 12px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; }
    .now-sentence { margin-top: 2px; font-size: 16px; line-height: 1.45; overflow-wrap: anywhere; }
    .now-next { margin-top: 4px; color: var(--mc-muted); font-size: 14px; overflow-wrap: anywhere; }
    .now-needs { margin-top: 8px; padding: 8px 10px; border-radius: 10px; border: 1px solid var(--mc-amber-line); background: var(--mc-amber-bg); color: var(--mc-amber-ink); font-size: 14px; font-weight: 600; }
    .now-task { margin-top: 6px; color: var(--mc-muted); font-size: 12px; overflow-wrap: anywhere; }
    .step-line { display: flex; justify-content: space-between; gap: 10px; margin: 10px 0 5px; color: var(--mc-muted); font-size: 12.5px; }
    .bar { height: 8px; overflow: hidden; border-radius: 999px; background: #e2e8f0; }
    .bar > i { display: block; height: 100%; background: var(--mc-teal); }
    .project.needs-you .bar > i { background: #d98a0b; }
    .pills { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    .pill { padding: 5px 10px; border-radius: 8px; background: #f1f5f9; color: #334155; font-size: 12.5px; }
    .pill.metric { margin: 0; }
    .card-links { display: flex; flex-wrap: wrap; gap: 4px 18px; margin-top: 6px; }
    .card-links button { min-height: 44px; padding: 8px 0; border: 0; border-radius: 8px; background: transparent; color: #1e3a8a; font-weight: 650; font-size: 14px; }
    .card-links button:hover { text-decoration: underline; }
    .tell-builder { margin-top: 12px; min-height: 46px; font-size: 15px; }
    details.adv { margin-top: 10px; border-top: 1px solid var(--line); padding-top: 8px; }
    details.adv > summary { cursor: pointer; min-height: 32px; display: flex; align-items: center; color: var(--mc-muted); font-size: 13px; font-weight: 700; }
    details.adv > summary::before { content: "\25B8"; margin-right: 6px; }   /* an arrow, so it reads as something that opens */
    details.adv[open] > summary::before { content: "\25BE"; }
    details.adv > summary:focus-visible { outline: 3px solid rgba(54, 92, 245, .35); outline-offset: 2px; border-radius: 6px; }
    .adv-body { margin-top: 6px; }
    .adv-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .adv-actions .button { min-height: 38px; }
    .adv-body .last-active { text-align: left; margin-top: 8px; }
    .settings-section { display: grid; gap: 14px; padding: 20px 22px; border: 1px solid var(--line); border-radius: 16px; background: white; }
    .settings-section > .settings-cards, .settings-section > .settings-card { box-shadow: none; }
    .settings-section h2 { margin: 0; font-size: 18px; letter-spacing: -.02em; }
    .settings-section > p, .settings-section-copy { margin: 0; color: var(--mc-muted); font-size: 14px; }
    .settings-section.openai-card { max-width: none; }
    .email-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    details.settings-section > summary { cursor: pointer; font-size: 16px; font-weight: 700; }
    .plumbing-table { width: 100%; border-collapse: collapse; font-size: 14px; }
    .plumbing-table th, .plumbing-table td { padding: 8px 10px; border-top: 1px solid var(--line); text-align: left; vertical-align: top; }
    .plumbing-table th { color: var(--mc-muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }
    /* The Now cards sit side by side on a wide window (the approved mockup) and stack on a narrow one; the actions sit under the text. */
    #projects { grid-template-columns: repeat(auto-fit, minmax(min(100%, 460px), 1fr)); }
    .project { grid-template-columns: minmax(0, 1fr); align-content: start; }
    .project-side { min-width: 0; flex-direction: row; align-items: center; justify-content: flex-start; flex-wrap: wrap; }
    .project-side .actions { justify-content: flex-start; }
    @media (max-height: 700px) and (min-width: 761px) {
      .project .description, .now-task, .now-next, .pills, .project [data-reopen-restores] { display: none; }
      details.adv { margin-top: 4px; padding-top: 2px; }
      details.adv > summary { min-height: 26px; }
      .project .now-block { margin: 4px 0 0; }
      .now-sentence { font-size: 14px; }
      .step-line { margin: 6px 0 4px; }
      .card-links button { min-height: 30px; padding: 2px 0; }
      .project-side { margin-top: 2px; }
    }
    /* Costs page (slice 4): three tiles, one table per project that scrolls inside its own box on a phone. */
    .cost-tiles { display: flex; flex-wrap: wrap; gap: 12px; margin: 0 0 18px; }
    .cost-tile { flex: 1 1 200px; min-width: 0; padding: 14px 18px; border: 1px solid var(--line); border-radius: 12px; background: white; }
    .cost-tile-label { color: #475569; font-size: 12px; font-weight: 700; }
    .cost-tile-value { margin-top: 2px; font-size: 22px; font-weight: 760; overflow-wrap: anywhere; }
    .cost-tile-value.unmeasured { font-size: 16px; font-weight: 650; color: #334155; padding-top: 4px; }
    .cost-tile-note { margin-top: 2px; color: #475569; font-size: 12px; }
    .cost-box { overflow-x: auto; border: 1px solid var(--line); border-radius: 16px; background: white; }
    .cost-table { width: 100%; min-width: 720px; border-collapse: collapse; font-size: 14px; }
    .cost-table th, .cost-table td { padding: 11px 12px; text-align: left; vertical-align: top; border-top: 1px solid var(--line); }
    .cost-table thead th { border-top: 0; background: #f8fafc; color: #475569; font-weight: 700; }
    .cost-table th:first-child, .cost-table td:first-child { padding-left: 18px; }
    .cost-table tr.cost-project th, .cost-table tr.cost-project td { background: #f8fafc; font-weight: 700; }
    .cost-table tr.cost-task th { font-weight: 400; padding-left: 34px; }
    .cost-table td.cost-total { font-weight: 700; }
    .cost-table .cost-sub { display: block; margin-top: 3px; color: #475569; font-size: 12px; font-weight: 400; }
    .cost-table td.unmeasured { color: #334155; font-style: italic; }
    .cost-box h3 { margin: 0; padding: 12px 18px 0; font-size: 13px; color: #475569; font-weight: 600; }
    .cost-foot { margin: 14px 0 0; color: #475569; font-size: 12px; }
    @media (max-width: 760px) {
      .need-row .button { width: 100%; min-height: 44px; }
      .card-links button, .tell-builder, .project .actions .button { min-height: 44px; }
      .plumbing-table, .plumbing-table tbody, .plumbing-table tr, .plumbing-table th, .plumbing-table td { display: block; width: 100%; }
      .plumbing-table thead { display: none; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand"><img class="brand-logo" src="/favicon.png" alt="" aria-hidden="true"><span>NoMoreHappyPath</span></div>
    <nav class="nav" aria-label="Primary navigation">
      <button type="button" data-page="projects" aria-current="page">Projects</button>
      <button type="button" data-page="costs">Costs</button>
      <button type="button" data-page="settings">Settings</button>
      <button type="button" data-page="help">Help</button>
      <button type="button" data-page="legal">Legal</button>
    </nav>
    <button type="button" class="topbar-version" id="update-open" title="Version and updates"><span id="app-version">…</span></button>
    <div class="connection"><span class="connection-dot" aria-hidden="true"></span><span>Manager connected</span></div>
  </header>

  <main class="page">
    <section id="projects-page">
      <section class="waiting-banner" id="waiting-banner" hidden role="alert" aria-live="assertive"></section>
      <section class="limit-notice" id="limit-notice" hidden role="status" aria-live="polite"></section>
      <div class="hero">
        <div>
          <div class="eyebrow">Your workspace</div>
          <h1>Projects</h1>
          <p class="hero-copy" id="hero-sentence" role="status">Loading your projects…</p>
        </div>
        <div class="hero-actions">
          <button class="button secondary" id="adopt-btn" type="button">Adopt existing</button>
          <button class="button" id="new-btn" type="button">New project</button>
        </div>
      </div>
      <section class="needs-banner" id="needs-banner" hidden aria-label="Needs you"></section>

      <div class="list-head"><h2>All projects</h2><span class="list-note">One project can be open at a time</span></div>
      <div id="projects" aria-busy="true"><div class="skeleton"><div class="spinner" aria-label="Loading projects"></div></div></div>

    </section>

    <section id="costs-page" hidden>
      <div class="hero"><div><div class="eyebrow">What the agents used</div><h1>Costs</h1><p class="hero-copy">What your projects would have cost at the providers' published prices. You pay by subscription, so this is a measure, not a bill. Codex also shows how much of your usage window each task used.</p></div></div>
      <div class="cost-tiles" id="costs-tiles" aria-label="Cost summary"></div>
      <div id="costs-list"><div class="skeleton"><div class="spinner" aria-label="Loading costs"></div></div></div>
      <p class="cost-foot" id="costs-foot"></p>
    </section>

    <section id="settings-page" hidden>
      <div class="hero"><div><div class="eyebrow">NoMoreHappyPath configuration</div><h1>Settings</h1><p class="hero-copy">Chosen once, used by every project. No one asks you these during a task.</p></div></div>
      <form class="settings-shell" id="settings-form">
        <section class="settings-section" id="settings-who" aria-labelledby="who-title">
          <div><h2 id="who-title">Who does the work</h2><p class="settings-section-copy">Global agent defaults. The reviewer is always from a different AI company than the builder: change one and the other switches for you. These choices apply to new agent sessions in every project; running sessions keep the model and effort they started with. Chosen once, used by every project.</p></div>
          <div class="settings-cards" id="settings-fields"><div class="skeleton"><div class="spinner" aria-label="Loading settings"></div></div></div>
          <p class="settings-section-copy" id="cto-heartbeat-line"></p>
        </section>
        <section class="settings-section" id="settings-safety" aria-labelledby="safety-title">
          <div><h2 id="safety-title">Safety nets</h2><p class="settings-section-copy">Used once, silently, when a task gets stuck. If the retry also fails, the task says it could not finish and nothing ships; you are never asked at that moment.</p></div>
          <div class="settings-cards" id="recovery-fields"></div>
        </section>
        <section class="settings-section" id="settings-costs" aria-labelledby="costs-title">
          <h2 id="costs-title">Costs</h2>
          <p class="settings-section-copy" id="costs-settings-copy">Costs are shown as what the same work would cost at the programs' published prices. It is a yardstick, not a bill: you pay by subscription. Gemini is not measured yet.</p>
          <div><button class="button secondary" type="button" data-page="costs">See what each project cost</button></div>
        </section>
        <section class="settings-section openai-card" id="openai-card" aria-labelledby="openai-title">
          <div><h2 id="openai-title">Project chat key</h2><p class="settings-card-copy">Project chat ("Ask about this project") answers questions about the project you have open, using your own OpenAI account. Chat stays switched off until this key connects.</p></div>
          <div class="openai-state"><span class="badge idle" id="openai-badge">Checking</span><span id="openai-detail"></span></div>
          <div class="field"><label for="openai-key">OpenAI API key</label><input id="openai-key" type="password" autocomplete="off" spellcheck="false" placeholder="sk-…" aria-describedby="openai-result"></div>
          <div class="openai-actions"><button class="button" type="button" id="openai-save">Save and connect</button><button class="button secondary" type="button" id="openai-test" hidden>Test connection</button><button class="button secondary" type="button" id="openai-remove" hidden>Remove key</button></div>
          <div class="connection-result" id="openai-result" role="status" aria-live="polite"></div>
        </section>
        <section class="settings-section openai-card" id="email-card" aria-labelledby="email-title">
          <div><h2 id="email-title">Warning email</h2><p class="settings-card-copy">NoMoreHappyPath emails you when a project is blocked and paused, so you know it is waiting for you. It is on once your address and a mail server are saved. Fill in the fields and press Save first; Send a test email uses only what is saved. Gmail and Outlook need an app password, not your normal one. The password is stored on this computer in a file only you can read, and is never shown again.</p></div>
          <div class="openai-state"><span class="badge idle" id="email-badge">Off</span><span id="email-detail"></span></div>
          <div class="email-grid">
            <div class="field"><label for="email-to">Your email address (where warnings go)</label><input id="email-to" type="text" autocomplete="off" spellcheck="false" placeholder="you@example.com"></div>
            <div class="field"><label for="email-host">Mail server</label><input id="email-host" type="text" autocomplete="off" spellcheck="false" placeholder="smtp.gmail.com"></div>
            <div class="field"><label for="email-port">Port</label><input id="email-port" type="text" inputmode="numeric" autocomplete="off" value="587"></div>
            <div class="field"><label for="email-user">User name</label><input id="email-user" type="text" autocomplete="off" spellcheck="false" placeholder="usually your email address"></div>
            <div class="field"><label for="email-password">Password</label><input id="email-password" type="password" autocomplete="new-password" spellcheck="false" aria-describedby="email-result"></div>
          </div>
          <div class="openai-actions"><button class="button" type="button" id="email-save">Save</button><button class="button secondary" type="button" id="email-test">Send a test email</button></div>
          <div class="connection-result" id="email-result" role="status" aria-live="polite">Press Save first, then Send a test email. To switch warning emails off, clear the address and the mail server and press Save.</div>
        </section>
        <details class="settings-section" id="settings-advanced">
          <summary>Advanced (time limits, review input limits, check-in timing)</summary>
          <p class="settings-section-copy" id="plumbing-where">These limits are read-only here.</p>
          <div id="plumbing-view"></div>
        </details>
        <p class="settings-notice" id="settings-notices" role="status" aria-live="polite" hidden></p>
        <div class="settings-footer"><p class="settings-error" id="settings-error" role="alert" aria-live="polite"></p><button class="button" type="submit" id="settings-save">Save agent settings</button></div>
      </form>
    </section>

    <section id="help-page" hidden>
      <div class="hero"><div><div class="eyebrow">Owner guide</div><h1>Help</h1><p class="hero-copy">A practical walkthrough for creating or adopting a project, giving useful direction, reading progress, and accepting completed work.</p></div></div>
      <div class="help-shell">
        <section class="help-how" id="help-how" data-help-item aria-labelledby="help-how-title">
          <h2 id="help-how-title">How a task works</h2>
          <p>You decide what to build and you accept the result. In between, a builder and an independent reviewer from a different AI company prove the work, and you are only asked when it is your decision. Mission Control shows the same 26 steps on every task, on its Story tab.</p>
          <ol class="help-phases">__HELP_PHASES__</ol>
        </section>

        <section class="help-find" aria-label="Search help">
          <label for="help-search"><strong>Search help</strong></label>
          <input id="help-search" type="search" placeholder="e.g. connect a Windows test machine" autocomplete="off">
          <p class="help-search-status" id="help-search-status" role="status" aria-live="polite"></p>
        </section>

        <nav class="help-topics" id="help-topics" aria-label="Help topics">
          <a href="#help-group-getting-started"><strong>Getting started</strong><span>Install, sign in, your first project and how to read it.</span></a>
          <a href="#help-group-who-does-the-work"><strong>Who does the work</strong><span>Builder, reviewer and CTO, and why the reviewer is from another company.</span></a>
          <a href="#help-group-talking-to-agents"><strong>Talking to agents</strong><span>Say go ahead, message an agent, view its screen, ask about your project.</span></a>
          <a href="#help-group-skill-library"><strong>Skill Library</strong><span>Shared guides for Claude and Codex, agreed on the Go ahead card.</span></a>
          <a href="#help-group-windows-programs"><strong>Windows programs</strong><span>Connect a test machine and download the tested build.</span></a>
          <a href="#help-group-phone-apps"><strong>Phone apps</strong><span>The mobile question, iPhone setup, and what Yes and No mean.</span></a>
          <a href="#help-group-costs-and-limits"><strong>Costs and limits</strong><span>What happens when Claude or Codex runs out of allowance.</span></a>
          <a href="#help-group-when-stuck"><strong>When something is stuck</strong><span>What the app does by itself, and the rare times it needs you.</span></a>
          <a href="#help-group-legal"><strong>Legal</strong><span>Licence, disclaimer, and what is your responsibility.</span></a>
        </nav>

        <div class="help-group" id="help-group-getting-started" data-help-group>
          <h2 class="help-group-title">Getting started</h2>
          <section class="help-section" data-help-item aria-labelledby="help-start-title">
            <h2 id="help-start-title">Create Or Adopt A Project</h2>
            <ol class="help-steps">
              <li><strong>Use New project</strong> when NoMoreHappyPath should create a fresh project folder for new work. Choose a parent folder, name the project, and add a short description that explains the purpose.</li>
              <li><strong>Use Adopt existing</strong> when the code already exists. Choose the exact repository or project folder you want agents to work on. NoMoreHappyPath keeps its board, evidence, and workspaces outside the adopted repository.</li>
              <li><strong>Open project</strong> restores Mission Control for that project. A paused project opens from the saved board state instead of starting over.</li>
              <li><strong>Repair project folder</strong> is only for a moved folder. It reconnects NoMoreHappyPath history to the new location and does not delete the old folder.</li>
            </ol>
            <p class="help-callout">Best practice: one NoMoreHappyPath project should map to one real code folder and one clear product objective. Create a separate project when the code, audience, or release path is different.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-setup-title">
            <h2 id="help-setup-title">What This App Needs To Run</h2>
            <ul class="help-list">
              <li>The app runs on your Mac or Linux machine and lives at <strong>http://127.0.0.1:8740</strong>. Nothing is sent to a server of ours; projects, boards, and settings stay in your home folder.</li>
              <li>The AI agents run on <strong>your own accounts</strong> through up to three CLIs: the Codex CLI (OpenAI account), the Claude Code CLI (Anthropic account) and Google's Antigravity CLI, <code>agy</code>, for <strong>Gemini</strong> (Google account, free or on a Google AI plan). In <strong>Settings you choose which vendor plays each role</strong> — Delivery, Reviewer, and CTO can each use any installed CLI. Install at least two and sign each in once from a terminal; the platform's core guarantee — a competing vendor reviews the work — needs the builder and the reviewer on different vendors. Gemini shows in Settings once <code>agy</code> is installed and the app's own checks of that CLI pass; a successful Test Gemini connection only confirms the sign-in and the model, it does not switch Gemini on. Until the checks pass it is listed greyed out with the reason, and an updated <code>agy</code> may need to be checked again. Gemini asks for its own sign-in once inside the agent's window (the app tells you when), because the agent's sandbox keeps its own copy of that sign-in.</li>
              <li><strong>Linux, including a VM on Windows:</strong> install and sign in to the CLIs you use (<strong>Codex CLI</strong>, <strong>Claude Code CLI</strong>, optionally <strong>Antigravity CLI</strong> for Gemini) inside Linux. Make <code>codex</code>, <code>claude</code> and <code>agy</code> available in <code>PATH</code> for all shells used by this account, including login shells, non-interactive shells, tmux, and the app's systemd service. An alias or a PATH change in just one terminal is insufficient. Check <code>codex --version</code> and <code>claude --version</code> from a fresh shell. Run <code>bash install.sh --check</code> under the same Linux account to confirm the app can find both CLIs for its service.</li>
              <li><strong>Setting up Gemini (optional):</strong> install Google's Antigravity CLI with <code>curl -fsSL https://antigravity.google/cli | bash</code> (it installs <code>agy</code> into <code>~/.local/bin</code>), run <code>agy</code> once in your own terminal, choose <em>Google OAuth</em>, open the link, approve and paste the code back. It then shows a <em>Terms of Service &amp; Data Use</em> checkbox about letting Google use your interactions data; that choice is yours, the app never makes it for you. A Gemini agent's CLI can send what the agent reaches (prompts, files it reads, command output, not only your project folder) to Google under Google's terms and that choice. A free Google account runs out of quota quickly; a Google AI Pro or Ultra plan is recommended. In <strong>Settings</strong> pick <em>Gemini (Antigravity CLI)</em> for a role and click <strong>Test Gemini connection</strong>. The app records folder trust for you, and each agent window may ask for its own sign-in once because the agent's sandbox keeps its own copy.</li>
              <li><strong>Linux sandbox:</strong> Bubblewrap must actually run, not just be installed. If Ubuntu reports <code>setting up uid map: Permission denied</code>, run <code>sudo apt install apparmor-profiles</code>, then <code>sudo install -m 644 /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/bwrap-userns-restrict</code> and <code>sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict</code>. Retry <code>bash install.sh --check</code>. Keep AppArmor and the system user namespace restriction enabled.</li>
              <li><strong>Linux project folders:</strong> press <strong>Choose folder</strong> to browse the Linux machine. Pick a place on the left (Home, Computer, or a connected drive), open folders, use <strong>New Folder</strong> if you need one, then press <strong>Choose</strong>. You can also type a path in the box at the top and press Enter. These are Linux paths, even when your browser is on Windows.</li>
              <li><strong>Screen checks and rendered tests need a headless browser.</strong> Without one, only those two are switched off; all other work runs. On a Mac, run <code>npx playwright install chromium-headless-shell</code> once in your own terminal (it needs Node.js). The app finds it by itself, so there is nothing to set. The install check (<code>bash install.sh --check</code>) tells you if it is still missing.</li>
              <li><strong>Linux Claude sign-in and browser:</strong> in your own terminal run <code>claude setup-token</code> and then <code>python3 -m harness.claude_auth store-token</code> (a hidden prompt). The token is kept in <code>~/.config/nmhp-harness/claude-setup-token</code>, owner-only, and survives a reboot; press <strong>Test Claude connection</strong> in Settings. On Ubuntu where Chromium is a snap, set <code>HARNESS_BROWSER_BIN</code> to a native browser such as <code>/usr/bin/google-chrome</code> for screen checks.</li>
              <li><strong>A project is slow to open, or still shows an old red warning:</strong> the app waits while the board makes progress (set <code>HARNESS_WORKER_START_TIMEOUT</code> in seconds, or <code>--worker-start-timeout</code>, to change it). To clear an old warning yourself, with the project resumed, run in your terminal <code>python3 -m harness.board --root PROJECT --data-root DATA --workspace-root WORKSPACE clear-hold --task TASK --source SOURCE</code>; it refuses a wrong source and never changes a result the reviewers already confirmed.</li>
              <li>Project chat uses your own <strong>OpenAI API key</strong> (pay-per-use, fractions of a cent per question) — see the next section.</li>
              <li>Updating is built in — see <strong>Check Your Version And Update</strong> just below.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-version-title">
            <h2 id="help-version-title">Check Your Version And Update</h2>
            <ol class="help-steps">
              <li>Your installed version is always visible in the <strong>top bar</strong> — the small pill next to "Manager connected" (for example <strong>v0.1.7</strong>).</li>
              <li><strong>Click the version pill.</strong> The Software Update dialog opens and checks automatically — it asks only the GitHub page this copy was installed from; nothing is sent anywhere else. It answers plainly: you are up to date, or a newer version exists, with a <strong>What changed</strong> link to the release notes.</li>
              <li>When a newer version exists and no project is running (<strong>paused is fine</strong>), click <strong>Update now</strong>. The update is fast-forward only, never touches your projects, boards, or settings, and the app restarts itself — the page reloads on the new version.</li>
            </ol>
            <p class="help-callout">If <strong>Update now</strong> does not appear: a project is running — pause or close it and check again. If the dialog reports local changes, your installation folder was edited by hand; the update refuses to overwrite anything and shows the manual command instead.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-direction-title">
            <h2 id="help-direction-title">Frame A Good Task</h2>
            <p>Give Delivery enough context to make the right tradeoffs before it starts writing code.</p>
            <ul class="help-list">
              <li><strong>Choose the kind of work first.</strong> When you start the Delivery agent, the first question is <strong>What kind of work is this?</strong>
                <ul class="help-list">
                  <li><strong>Write code:</strong> build or change code with the full process: tests first, an independent review, end to end.</li>
                  <li><strong>Analyze code:</strong> find issues and refactoring ideas across all the code and change nothing. After you press Go ahead, the builder and the reviewer each read all the code and make their own list, without seeing each other's. Then each checks the other's list for false alarms and wrong findings, once (each side can also add a problem it notices while checking); the CTO removes the duplicates; and the result is one clean list that the builder writes into the report and the reviewer checks. Tell it only the facts about your project: the code folder, what the product is and who uses it, where its tests run and which test database is allowed, and what is out of scope. The builder finds the languages and the setup itself. The result is one report, <code>FINDINGS.md</code>: it opens with a table of every issue, and each issue has a level (1: the app cannot work or customer data or money is at risk; 2: an important function fails; 3: an annoyance with a simple workaround), where it is, the proof, how it fails, what it costs you, what to do, and how sure the builder is. Ideas that are not bugs (level 4) are listed apart. The report ends with what was checked and what could not be.</li>
                  <li><strong>Write specs:</strong> a spec, a deck or text. The reviewer always reads and judges the text before it is finished. For an app spec (type "not an app spec" to skip this and keep the old free-form text): after you describe the app, you answer one card of questions — a few written just for this app, plus the same fixed questions every app spec asks — and press Continue; anything you skip gets written into the plan as its own "Assumed: ..." line instead of being guessed silently. NMHP then writes the full plan itself: the functional part as before, plus fixed technical chapters (back end, front end, networking, Latency, Load, Security, Error handling, backup and recovery, maintainability, documentation, and a Support plan when this app gets Support), each ending in a short Targets list — a number, a yes/no, or a named test, never an adjective. Once you accept the plan, its Targets become real requirements on every later Write-code task for this app: Security and Error handling always apply, and the task's hand-in must say, for each Target that applies to what it touched, whether it was met and by which test.</li>
                </ul>
                If you start with <strong>Give direction</strong> and did not choose at launch, the same three choices are at the top of that box. The Story tab shows what the task is running as.</li>
              <li>State the outcome you want in plain language: what the user should be able to do when the task is done.</li>
              <li>Name the target app, screen, folder, platform, or command when it matters.</li>
              <li>List constraints: what must stay unchanged, what is out of scope, and what quality checks are mandatory.</li>
              <li>Include visual acceptance checks for UI work: screen sizes, buttons to click, data to enter, and what should appear.</li>
              <li>Keep unrelated goals separate. A smaller task with clear acceptance usually finishes faster and reviews more cleanly.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-progress-title">
            <h2 id="help-progress-title">Read The Progress Bars</h2>
            <ul class="help-list">
              <li><strong>Whole task</strong> shows the required steps done so far: your direction, the building and its checks, the independent review, the final checks, your test, and your acceptance.</li>
              <li><strong>Current stage</strong> shows progress inside the active phase. It can move while the whole-task bar stays flat.</li>
              <li>On the <strong>Story</strong> tab each finished step turns green, and a line under the task says what it is <strong>Running as</strong> (the kind of work you chose).</li>
              <li>The bars are not a timer. Review, repair, release checks, or owner validation can add time without meaning the code is being rewritten.</li>
              <li>Only a product problem holds a release: a failed review or test, a deliverable you cannot open, a copy that is not the reviewed one, or a failed health check. Missing paperwork (a builder's proof file or sign-off, a record or list format) never does; it shows as one line on the task's Story.</li>
              <li>Red or repair-colored progress means a gate needs attention or a repair cycle. Open the task or agent status and read <strong>What happens next</strong>.</li>
              <li>If progress appears stuck, check the CTO status first. It should say whether work is active, waiting for review, waiting for release checks, or waiting for you.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-tabs-title">
            <h2 id="help-tabs-title">The Project Page: Story, Proof And Advanced</h2>
            <p>When you open a project, three tabs sit at the top of the page.</p>
            <ul class="help-list">
              <li><strong>Story</strong> is where you normally stay. It shows the current task as its 26 steps (finished steps turn green), what is happening now and when you are needed, the cost so far, the work in progress with <strong>Accepted</strong> and <strong>Not accepted</strong> when it is ready for your test, the task history, and the box to ask about the project.</li>
              <li><strong>Proof</strong> answers "how do we know it works" for the current task. The tiles at the top count the requirements covered by a test, the tests that failed before the work (so they can really catch the problem), the tests passing now, and the changed files a test notices. The table below lists each requirement with the same three answers. Under it: any test the builder questioned, and the reviewer's code-quality notes, which need nothing from you.</li>
              <li><strong>Advanced</strong> is for running the agents by hand, and nothing in it is needed for a normal task. It starts Delivery, the Reviewer and the CTO, gives direction, stops or relaunches all agents, shows each agent's terminal (<strong>View agent</strong>) and the review queue, and shows where this project's AI access permissions live.</li>
              <li><strong>Wish list</strong>, right after Advanced, holds your own ideas for this project. Press <strong>Add to wish list</strong> to open a box like Give direction: give it a short title (shown in the list), write the whole wish, and attach documents or screenshots if that helps explain it (up to 5 files, 10 MB each — choosing files more than once adds to the list instead of replacing it). The list itself shows only the title; press <strong>Edit</strong> to open the same kind of box again, pre-filled, where you see and can rewrite the whole wish, change its title, and add or remove its attachments. Mark it done (or un-done) without losing it; drag to reorder the list; or remove a wish after an "Are you sure?" check (this also removes anything attached to it). Press <strong>Build this</strong> on any wish to open Give direction with its words, and any of its attachments, already filled in. The list stays with the project across a reload and a restart.</li>
            </ul>
            <p class="help-callout">The <strong>Advanced</strong> at the bottom of a project card on the Projects page is a different menu: it holds <strong>Test machine</strong>, <strong>Folder and GitHub upload</strong> and <strong>Delete</strong>.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-accept-title">
            <h2 id="help-accept-title">Accept Or Reject Completed Work</h2>
            <ol class="help-steps">
              <li>Wait until Mission Control explicitly says the reviewed release is ready for your test. Delivery saying it is done is not enough.</li>
              <li>Open the app from the release panel when a button is provided: <strong>View app</strong> opens it in a browser tab; a Flutter phone app on a Mac has <strong>Open on iPhone</strong> instead (see Phone apps).</li>
              <li>Run the visible checklist shown under <strong>What to test before accepting</strong>. Add your own checks when the task needs them.</li>
              <li>If the card lists anything under <strong>Not tested for real</strong>, the reviewer could not try it for real (for example no Linux machine, or a loading screen too quick to capture). Only a real problem in the app fails a review, so the work still came to you; the CTO is getting those items tried. You can try them yourself.</li>
              <li><strong>When the app&rsquo;s own process gets stuck, your app is still handed to you.</strong> Delivery can always send work to the Reviewer: a new review request replaces one that is still open. A final review counts as passed if NoMoreHappyPath itself cancels it for a reason that is not a bug in your app, or if every check the Reviewer ran passed but no verdict was recorded within 20 minutes. This applies only when Delivery&rsquo;s own certified tests passed on that version and no check of the app ran and failed. The card then says so under <strong>Not tested for real</strong>. The other release checks still apply, and you still decide.</li>
              <li>Click <strong>Accepted</strong> only when the reviewed version works for you. Click <strong>Not accepted</strong> when something is wrong and write the reason in ordinary language.</li>
              <li>A local acceptance records the exact reviewed commit. Any remote push is a separate confirmation, unless you turned on upload on accept (below).</li>
            </ol>
            <p><strong>When an update changes your saved data.</strong> If a task changes how your app keeps its data (its database, data files, uploads or settings files), the builder must say so and write <code>UPGRADING.md</code> in your project: what changes in your data, where your data is, how to back it up before you update, and how to go back if something goes wrong. Before you see the release, the reviewer from the other company tests this on a test copy: the version you accepted last saves some data, the new version is started on that same data and must still show it, then the backup is restored and the previous version must show the data exactly as it was.</p>
            <ul class="help-list">
              <li>The release card then shows a <strong>Saved data</strong> box above the buttons, with those four parts and the result of that test: kept and restored, failed, or not tested here (with the reason).</li>
              <li><strong>Accepted</strong> stays greyed out until you tick <strong>I have made the backup described above</strong>, and the app asks once more before it records your Accept.</li>
              <li>If your app's accepted version moved on after that test ran, Accept is refused and the CTO arranges another test.</li>
              <li>A task that does not touch saved data looks the same as before: no box, nothing extra to do.</li>
              <li>This protects the apps NoMoreHappyPath builds for you. It does not cover updating NoMoreHappyPath itself, which never touches your projects, boards or settings.</li>
            </ul>
            <p><strong>Upload to GitHub when you accept (optional).</strong> On the Projects page, open the project's <strong>Advanced</strong> and click <strong>Folder and GitHub upload</strong>. Under <strong>GitHub (or other Git) repository to upload to</strong>, enter the repository address (for example <code>https://github.com/you/your-app.git</code> or <code>git@github.com:you/your-app.git</code>) and the <strong>Branch</strong>, then save. Leave both empty to turn it off.</p>
            <ul class="help-list">
              <li>From then on, each time you click <strong>Accepted</strong>, the approved version is uploaded to that branch with this computer's own git sign-in. Sign in to GitHub with git on this computer first; never put a password or token in the address.</li>
              <li>The card says <strong>Uploading</strong>, then <strong>Accepted and uploaded</strong>. Each Accept uploads once; if the branch already has that version, nothing is sent twice.</li>
              <li>Nothing is ever forced. If the branch already holds work this project does not have, nothing is uploaded and nothing there is changed.</li>
              <li>If the upload fails (no sign-in, no internet, wrong address), your approval still stands. The card says why in plain words; fix it and press <strong>Upload again</strong>. An upload cut off by a pause or restart finishes on its own when the project runs again.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-history-title">
            <h2 id="help-history-title">Use Task History</h2>
            <p>Completed tasks move into Task history after release and owner response. History keeps the full user directive, final agreed requirements, owner-readable Delivery checks, reviewer checks, failed attempts, repairs, and final outcomes.</p>
            <ul class="help-list">
              <li>Use search with normal words from the task, requirement, or test description.</li>
              <li>Open older entries to see what was accepted, what was rejected, and what was tested.</li>
              <li>History is evidence for the project assistant. If the board has no data for a question, the assistant should say it does not know.</li>
            </ul>
          </section>

        </div>

        <div class="help-group" id="help-group-who-does-the-work" data-help-group>
          <h2 class="help-group-title">Who does the work</h2>
          <section class="help-section" data-help-item aria-labelledby="help-settings-title">
            <h2 id="help-settings-title">Configure The Agents (Settings)</h2>
            <ul class="help-list">
              <li>Settings has one card per role — <strong>Delivery Agent</strong>, <strong>Independent Reviewer</strong>, and <strong>CTO</strong>. Each picks a CLI provider, a model, and a reasoning effort.</li>
              <li>Keep Delivery and Reviewer on <strong>different providers</strong>; that separation is the point of independent review.</li>
              <li>Bigger models and higher effort cost more on your provider plans and think longer. A common setup: strong models for Delivery and Reviewer, a medium setting for the CTO.</li>
              <li><strong>Test connection</strong> on a card sends one tiny real request to the AI service, the way an agent would, to check that its program is installed, signed in and accepts the model you chose. It starts no agent and does not touch your projects, but it does count against your plan (Gemini uses a little of its quota). A stored result is history: it shows when and with what it was made, and asks you to test again if the model, the effort or the CLI has changed. For Gemini the thinking level is part of the model name (<code>-low</code>, <code>-medium</code>, <code>-high</code>), so the effort you choose selects it, and Settings tells you when it changed one.</li>
              <li>Saving applies to <strong>new agent sessions only</strong>; running terminals keep the model and effort they started with.</li>
              <li><strong>Obsolete models.</strong> The model lists show only the current models. When a newer model replaces one, the old one leaves the list. If Settings, or an agent the open project has already started, still names an old model, that project&rsquo;s tile on the Projects page turns <strong>red</strong> with an <strong>Obsolete model</strong> label and a notice that names each old model and the one to use instead; Settings shows the same line at the top for the choices saved there. The app never changes your choice by itself: pick the new model in Settings and save. An agent already started keeps its old model until you stop it and start a new one. A project that is not open is not checked.</li>
              <li><strong>Choosing a model for one launch.</strong> The Delivery button in Mission Control opens a small dialog pre-filled with the Delivery card's provider, model and effort. The Model list shows the same models as the Settings card, each with what it is for; pick <strong>Custom model ID…</strong> to type any other id. Change them there and the choice applies to <strong>that launch only</strong>: Settings is not changed, and the next launch is pre-filled from Settings again. Use it to write a spec with a strong model and code with a cheaper one without editing Settings each time. The Independent Reviewer and the CTO always use their Settings values. The provider list offers only providers that keep review independent (never the Reviewer's provider). A replacement the harness opens for a stopped agent, and a project resume, keep the choice. Typing <code>/model</code> inside an agent's terminal is not recorded by the harness, and a relaunch uses the saved model. If the model you typed makes the CLI quit or keep printing an error, the harness does not yet explain it: read the error in that agent's terminal, then Stop it and start again with a corrected model.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-buttons-title">
            <h2 id="help-buttons-title">Main Buttons And What They Show</h2>
            <p class="help-callout"><strong>A task needs all three roles running: at least one Delivery agent, one Independent Reviewer, and the CTO.</strong> Delivery builds, the Reviewer verifies, and the CTO routes work and watches the gates. With any of them missing, the task stalls at that role's stage — direction with no builder, a finished build with no verdict, or a passed review that never reaches release. Pressing <strong>Give direction</strong> in Mission Control when nothing is running starts all three for you (your terminal may ask you to trust the folder once: choose the Yes option it shows); you can also start them one by one with the buttons.</p>
            <table class="help-table">
              <thead><tr><th>Button or area</th><th>What it does</th></tr></thead>
              <tbody>
                <tr><td>Open Mission Control</td><td>Opens the live board for the selected project.</td></tr>
                <tr><td>Pause project</td><td>Stops active work after board writes finish and preserves tasks, reviews, and evidence.</td></tr>
                <tr><td>CODEX CLI - Delivery Agent</td><td>Opens <strong>Start a Delivery Agent</strong>: choose the kind of work (Write code, Analyze code or Write specs), then the provider, model and reasoning effort for this launch, then a terminal color (it starts on the agent's colour from Settings). It starts or attaches the implementation agent for owner direction, planning, coding, and Delivery evidence.</td></tr>
                <tr><td>CLAUDE CLI - Reviewer</td><td>Starts or attaches the independent reviewer. It tests the finished work with its own checks instead of repeating Delivery's.</td></tr>
                <tr><td>CTO</td><td>Starts or attaches the monitoring role that keeps tasks routed, watches release gates, and reports owner action.</td></tr>
                <tr><td>View status</td><td>Shows the selected agent's current task, stage, last update, next step, and whether you need to act.</td></tr>
                <tr><td>Stop terminal / Stop all agents</td><td>Stops visible terminals. Use it when you intentionally want work to stop; saved board records remain.</td></tr>
                <tr><td>Enhanced security (checkbox on a task card)</td><td>Off by default. Tick it to make that task's app also ship a short threat model, a security test pass and a controls register, which the Reviewer then checks. Choose before Delivery's first review request: the choice locks at that moment and shows "locked at review". Every app gets the central error catch-all regardless.</td></tr>
                <tr><td>This app gets Support (checkbox in New project, or the line in Give direction for an existing project)</td><td>Off by default. Tick it so a dedicated Support installation (see the <strong>Support</strong> chapter in the README) can watch this app: the build then includes <code>SUPPORT_PLAN.md</code> and sends the app's version and an <code>nmhp.support.check</code> event through its error module. In Support settings, save the app's address to be emailed when the app stops answering. An error that returns after Deploy shows as <strong>Came back after Deploy</strong>.</td></tr>
                <tr><td>Settings</td><td>Changes default provider, model, effort, and connection tests for new agent sessions.</td></tr>
                <tr><td>Help</td><td>Opens this guide.</td></tr>
              </tbody>
            </table>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-reviewer-first-title">
            <h2 id="help-reviewer-first-title">Before Work Starts: The Reviewer Reads Your Requirements</h2>
            <ul class="help-list">
              <li><strong>What happens:</strong> when Delivery writes down the final requirements, the Reviewer reads them first, before any work starts. It works out how each requirement can be tested and writes those tests. You do not have to wait for it: <strong>Go ahead without waiting</strong> is always there, and <strong>Wait for the review</strong> just leaves the card as it is until the review is in.</li>
              <li><strong>Questions from the Reviewer:</strong> if it cannot write a test without guessing, it asks you, once, at most four questions on one card in Mission Control. Every question has a recommended answer already chosen, a few other choices, and <strong>Other</strong> for your own words. Press <strong>Answer the questions</strong>, or <strong>Go ahead using the recommended answers</strong>. After you answer, the Reviewer updates its tests for anything your answers changed; the card then asks whether you want to go ahead without waiting or wait for the review.</li>
              <li><strong>Decided before coding:</strong> your answers are added to the end of the requirements under that heading, so the agreement itself says them, and your Go ahead covers them.</li>
              <li><strong>What was checked:</strong> when the work is ready, each requirement says <strong>checked</strong>, <strong>partly checked</strong> or <strong>not checked in advance</strong>. This is information only; there is nothing for you to do.</li>
              <li><strong>Where questions appear:</strong> an agent's questions about your product always appear in Mission Control, under a banner at the top that says how many questions need your answer. Agents never ask them in their own terminal windows. Signing in to an account and one-time setup steps are different and keep their own instructions.</li>
              <li><strong>A passing flag is not proof:</strong> when a project runs its own final check before it is called done, it prints one <code>FINAL CHECK</code> line saying passed, failed, not run, warnings only or skipped. The board reads those lines. Anything other than passed stops the project from being called done, even if the program itself exited cleanly, and the Reviewer reads the same lines instead of trusting a status flag.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-nohappy-title">
            <h2 id="help-nohappy-title">Why It Takes Its Time (No Happy Path)</h2>
            <p>The happy path is the demo where everything goes right on the first try. This app is built on the opposite assumption: an agent saying "done" proves nothing. So it deliberately spends time other tools skip:</p>
            <ul class="help-list">
              <li><strong>Cross-checking by a competing vendor.</strong> The agent that wrote the code never judges it; a reviewer from the other company runs the work itself and can fail it.</li>
              <li><strong>Scenario tests, not just the sunny case.</strong> Agents are required to build and run tests for the failure paths — wrong input, missing files, things breaking mid-way — before claiming success.</li>
              <li><strong>Ledgers.</strong> Every claim is written down with the command that proves it and its output, so "it works" is always traceable to evidence you can reread later.</li>
              <li><strong>Simulations.</strong> Risky changes are rehearsed against realistic conditions before they are allowed to land.</li>
            </ul>
            <p class="help-callout">This is why a task can look slow while the bars barely move: the time is going into checks designed to catch what a quick demo would hide. Slower to say done — far less likely to be wrong when it does.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-reach-title">
            <h2 id="help-reach-title">What The Agents Can Reach</h2>
            <p>These agents run on your own machine, as you. Here is exactly where that stops, without softening:</p>
            <ul class="help-list">
              <li><strong>An agent can change files outside your project on this machine.</strong> On macOS and Linux every agent (Delivery, Reviewer and CTO), and every test command the app runs for them, can create, change and delete files anywhere in your <strong>home folder</strong>: your documents, your other projects, shell start-up files and ssh keys included. It can also write to temporary folders, to the package folders <code>/opt/homebrew</code>, <code>/usr/local</code> and <code>/home/linuxbrew/.linuxbrew</code> when your account can write them, and on a Mac to the folders Flutter, Xcode and the iPhone simulator use. This is deliberate, so that the builder and the Reviewer can install and repair the tools a test needs. Something changed there, such as a start-up file or a login item, can run later outside the sandbox. On a Mac, if a test command is refused another folder that your account can write, the app opens that folder for the project&rsquo;s later test commands.</li>
              <li><strong>What the operating system still refuses.</strong> No agent can write to NoMoreHappyPath&rsquo;s own records (boards, contracts, reviews, evidence, backups, settings and the skill library) or to the app&rsquo;s own install folder (except in a project that is NoMoreHappyPath&rsquo;s own source code). Claude and Gemini agents also cannot read or write the Claude sign-in file (<code>~/.claude/.credentials.json</code>) or, on a Mac, your Keychain. On Linux the saved Claude token folder is hidden from every agent. Gemini agents cannot change Gemini&rsquo;s own settings files. These limits do not follow a command onto a test machine you name (below).</li>
              <li><strong>Claude and Gemini agents on Linux (and the test commands the app runs for them) see a smaller part of the machine.</strong> They are launched in a sandbox that holds the system programs and settings (<code>/usr</code>, <code>/etc</code>, the libraries), your whole home folder, the project and the app&rsquo;s working folders, the temporary and package folders named above, the tools they run with and anything you list below. So your other projects, ssh keys and tokens kept in your home folder can be read and changed. Other places, such as other users&rsquo; home folders or other disks, are not there at all &mdash; a read fails as &ldquo;no such file&rdquo;. If an agent needs to read one of them, list it in <code>HARNESS_AGENT_READ_PATHS</code> (folders separated by a colon) before starting the app. This applies to agents started after an update: an agent that was already running keeps the access it started with until you restart it.</li>
              <li><strong>On macOS, and for Codex agents on any system, an agent can still READ anything you can,</strong> apart from the sign-in items named above. That is a real limit of the tooling, not a choice. Anything it reads can travel to OpenAI, Anthropic or Google (for a Gemini agent) as part of doing the work.</li>
              <li><strong>The app&rsquo;s own Git work is sandboxed too</strong>, to the paths that operation needs.</li>
              <li><strong>An agent can reach the network, including a test machine you name.</strong> If you tell the agents to build here and test on another machine (for example a Windows VM), you do one thing: press <em>Connect</em> on the project&rsquo;s <em>Test machine</em> card in this list and enter the machine&rsquo;s address, account name and password. Mission Control itself (not an agent) reads the machine&rsquo;s identity (its host key, shown to you and saved), makes a key for this project, signs in once with the password, installs the key, and proves the key works. The password is used for that one connection and forgotten: it is never saved, logged or shown to an agent, and it is only accepted on the computer that runs Mission Control. Whenever the project stops for any reason (pause, close, restart), or the key stops working, the card asks for the password again (a connection you make while the project is paused stays valid when you resume it), and any test result that depends on the machine waits for it; everything else keeps going. If an agent needs the machine and it is not connected, the card appears here by itself with what the agent said it needs it for; you never have to look in a terminal window. Use a throwaway machine and a password that exists only for it: the agents hold a key with the same power over it as the password gives, so keep it away from your files and the other machines on your network, and use one machine per project. You create it and destroy it when you are done; Delivery tells you what size to make it, and the agents install what they need on it themselves and clean up what their runs leave. The board keeps a passed result for an unchanged test command, unchanged code and an unchanged machine; reconnecting, restarting or changing the machine makes those results stale and the agents re-run them. What Mission Control cannot detect: an agent&rsquo;s own ssh with its key (the reviewer rejects a test that reaches the machine without the machine&rsquo;s test form). Each test command the board certifies must finish within five minutes, copying included, so long batteries are split. The first connection trusts the identity Mission Control reads from the machine at that moment; if it later changes, the card stops before any password is sent and asks you to confirm that you rebuilt the VM.</li>
            </ul>
            <p class="help-callout">In practice: <strong>the sandbox does not protect your files.</strong> It protects NoMoreHappyPath&rsquo;s own records, so that agents cannot pass their own work. Treat every agent as able to read, change and delete what you can in your home folder; only the items named above are held back. Keep backups. If there are files you cannot afford to lose, or would not hand to OpenAI, Anthropic or Google, keep them off this machine, put them under an account these agents do not run as, or run NoMoreHappyPath inside a virtual machine that only has the code you are willing to share. Judge the app on what it does now, not on what may come.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-helper-agents-title">
            <h2 id="help-helper-agents-title">Helper Agents: Small Side Jobs For The Builder And The Reviewer</h2>
            <p>Your builder and your reviewer may hand small side jobs to <strong>helper agents</strong>: short-lived extra agents that Claude or Codex starts by itself, does one job with, and closes. You decide for each project whether they may.</p>
            <ul class="help-list">
              <li><strong>The builder</strong> may use helpers to explore the code, to search, and to run separate groups of tests. Before it asks for review it sends one helper to try to break its work. All writing stays with the builder itself. Its review summary carries a line starting <strong>Helper check:</strong> that says what the helper covered.</li>
              <li><strong>The reviewer</strong> may split its reading among helpers and says so in a line starting <strong>Helpers:</strong>. The verdict stays the reviewer&rsquo;s own.</li>
              <li><strong>The CTO</strong> is never given helpers.</li>
              <li><strong>Small changes need no helper.</strong> A line that says none was used on a small task is normal, and a missing line is never a reason to refuse work.</li>
            </ul>
            <ol class="help-steps">
              <li>Open the project and choose the <strong>Advanced</strong> tab.</li>
              <li>Open the <strong>Helper agents</strong> panel. The box <strong>Let the agents use helper agents</strong> is ticked for every project unless you untick it.</li>
              <li>Untick it to have the agents do all the work themselves and start no helper. The choice is saved with the project, and each agent is told the next time it looks at the board.</li>
            </ol>
            <p class="help-callout">Helpers use more of your Claude or Codex usage limit: in one trial the same question used about three times as much with helpers on. Untick the box if you are close to your limit.</p>
          </section>
        </div>

        <div class="help-group" id="help-group-talking-to-agents" data-help-group>
          <h2 class="help-group-title">Talking to agents</h2>
          <section class="help-section" data-help-item aria-labelledby="help-go-title">
            <h2 id="help-go-title">Agree The Requirements And Say Go Ahead</h2>
            <ol class="help-steps">
              <li><strong>The first time an agent opens a project folder, its CLI asks whether you trust that folder.</strong> This comes from Codex and Claude themselves, not from this app — read it and answer deliberately: it is your confirmation that these agents may work in that exact folder. Each role (Delivery, Reviewer, CTO) asks once. Gemini does not ask: the project you open in this app is recorded as trusted for it. If Gemini ever shows that question anyway, the app says so and waits for you to answer it in its window.</li>
              <li>Send the initial direction from the Delivery agent row with <strong>Give direction</strong>, or upload a .md or .txt file when the instruction is long. Choose the kind of work (Write code, Analyze code or Write specs) when you start the Delivery agent; if you did not, the Give direction box asks. Delivery never splits a task into parts that are reviewed one by one unless you tick <strong>Allow Delivery to split this task</strong> in that box: one task is one build and one review.</li>
              <li>Delivery may ask clarifying questions in its terminal window — answer there; that conversation shapes the requirements.</li>
              <li>When the requirements are agreed, Delivery <strong>files them on the board</strong>. The task card then shows <strong>"Final agreed requirements — your decision"</strong> with the full text and two buttons. Nothing is built before your decision.</li>
              <li>Before that card reaches you, NoMoreHappyPath checks that the builder, the reviewer and the CTO can each really sign in and use what the project needs. If something is missing, a card says what, before you are asked to decide.</li>
              <li>When the work builds or changes screens, the card has a <strong>See the screens</strong> button: one design for each screen and its important states (empty, working, error). They are pictures of the plan, not the working app. If the builder later finds a screen the contract did not show, a <strong>New screens</strong> card asks you to approve it before anything is reviewed.</li>
              <li>Read the text as the task contract it is. Click <strong>Go ahead — this is the contract</strong> when it matches what you want built; click <strong>Modify…</strong> to describe changes — Delivery revises and files a new version for your decision. Every click is recorded with a timestamp; typing "go ahead" in the terminal is not authorization.</li>
              <li>After work starts, use <strong>Send clarification</strong> for necessary corrections. New feature ideas should usually become a new task after the current one is accepted.</li>
            </ol>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-direct-title">
            <h2 id="help-direct-title">Talking To The Agents Directly</h2>
            <p>Click <strong>View agent</strong> beside any agent: Linux opens its existing live session in your browser; macOS focuses its Terminal window or reopens a closed window for that same session. Closing the view or CLI window leaves the agent running. You can type to any agent at any time — ask what they are doing, why a decision was made, or for a plain-language summary.</p>
            <p class="help-callout"><strong>First time an agent opens in a project, stay at your computer.</strong> Claude may ask <em>Do you trust this folder?</em> &mdash; choose <strong>Yes, I trust this folder</strong>. Codex may ask the same &mdash; choose <strong>Trust and continue</strong>. Open the agent with <strong>View agent</strong> to answer. Mission Control shows the agent as waiting for you until you do, and nothing else moves on that agent until then.</p>
            <p class="help-callout"><strong>Be careful while work is running.</strong> A message typed into a busy agent is not a side conversation — the agent stops to handle it. Interrupting a build, a review, or a release check inserts your request into the middle of that work and can slow it down or derail it. If it can wait, let the current stage finish and read the agent's status first; if you must redirect running work, use <strong>Send clarification</strong> so the change is recorded on the task, not lost in scrollback. New ideas belong in a new task after this one is accepted.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-chat-title">
            <h2 id="help-chat-title">Ask About This Project</h2>
            <p>The project assistant is read-only. Ask about anything in the project's history — what has been finished so far, whether something was already done ("did we upgrade the SEO agent?"), current status, remaining work, blockers, reviews, releases, timing, or what you should do next. Answers cover every task the project has recorded, in plain sentences. It answers from project records only and refuses unrelated general questions or requests to build code. It needs your OpenAI key from Settings (see "Switch On Project Chat") and costs a fraction of a cent per question.</p>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-key-title">
            <h2 id="help-key-title">Switch On Project Chat (OpenAI Key)</h2>
            <ol class="help-steps">
              <li>The chat box on every project board stays <strong>greyed off until a working key is saved</strong>. The notice above the box says exactly this.</li>
              <li>Open <strong>Settings</strong> and find the <strong>Project chat key</strong> card. Paste the key from your OpenAI account (platform.openai.com → API keys) and click <strong>Save and connect</strong>.</li>
              <li>The key is checked with OpenAI <strong>before</strong> it is stored. A key OpenAI rejects is never saved, and the card tells you why in plain words.</li>
              <li>When the badge shows <strong>Connected</strong>, chat is on everywhere. The key is kept on this Mac in a file only you can read, shown on screen only as its last 4 characters.</li>
              <li>Use <strong>Test connection</strong> any time to re-check the saved key, <strong>Replace and connect</strong> to change it, and <strong>Remove key</strong> to switch chat off.</li>
            </ol>
          </section>

        </div>

        <div class="help-group" id="help-group-skill-library" data-help-group>
          <h2 class="help-group-title">Skill Library</h2>
          <section class="help-section" data-help-item aria-labelledby="help-skill-library-title">
            <h2 id="help-skill-library-title">The Twelve Guides, Agreeing Them, And The Off Switch</h2>
            <p>One shared <strong>Skill Library</strong> lives inside NoMoreHappyPath itself: twelve written guides for the kinds of work that come up in almost every app. Both <strong>Claude</strong> and <strong>Codex</strong> builders and reviewers can use it; Gemini and the CTO are never given a guide.</p>
            <ul>
              <li><strong>Requirements and architecture</strong> — turns the idea into clear requirements and a design sized to the job.</li>
              <li><strong>Screen and experience design</strong> — decides what the user sees and does, in every state of every screen.</li>
              <li><strong>Screens (front end)</strong> — builds screens that work on phone and desktop, with real data.</li>
              <li><strong>Server (back end)</strong> — builds the server side: rules, checks on input, clear errors.</li>
              <li><strong>Data and databases</strong> — stores data safely and changes it without losing any.</li>
              <li><strong>Outside services</strong> — connects to other services so that slowness or failure does no harm.</li>
              <li><strong>Payments and subscriptions</strong> — takes money safely: no double charge, access follows payment.</li>
              <li><strong>Security and sign-in</strong> — sign-in, permissions, private data, and trying to break them.</li>
              <li><strong>QA and testing</strong> — proves it works and looks for where it does not.</li>
              <li><strong>Cloud and deployment</strong> — gets the app deployed, watched, backed up and able to roll back.</li>
              <li><strong>Code review and upkeep</strong> — reviews changes and keeps existing code healthy.</li>
              <li><strong>Troubleshooting</strong> — finds the true cause of a reported problem and resolves it.</li>
            </ul>
            <ol class="help-steps">
              <li>While preparing its requirements proposal, your Delivery agent is given every guide's real name and full description and proposes only the ones this task needs, each with one short reason — never every guide "to be safe".</li>
              <li>The Go ahead card shows what was proposed, already ticked on, and the rest of the library in a closed fold you can open; tick or untick any guide before you press Go ahead.</li>
              <li>Whatever is ticked the moment you press Go ahead is frozen for the whole task and named, by its full file path, in every later message to the builder and the reviewer — a repair, a replacement agent, a resumed task all get the same list.</li>
              <li>The task's details show two lines: <strong>Skills agreed</strong> (what you ticked) and <strong>Skills used</strong> (what each agent's own real Claude or Codex session record shows it actually opened — never an agent's own claim).</li>
              <li>A guide steers the work; it does not guarantee the result. Turn the whole feature off in Settings with the <strong>Use the skill library</strong> switch (on by default) — it takes effect for the next task you propose, and a task you already agreed to keeps its list to the end.</li>
            </ol>
            <p class="help-callout">The library is NoMoreHappyPath's own: it is never copied into the app being built, never part of what Upload to GitHub sends, and never written into either program's own skill folders or your home folders.</p>
          </section>
        </div>

        <div class="help-group" id="help-group-windows-programs" data-help-group>
          <h2 class="help-group-title">Windows programs</h2>
          <section class="help-section" data-help-item id="help-windows-vm" aria-labelledby="help-windows-vm-title">
            <h2 id="help-windows-vm-title">Create The Windows Test Machine</h2>
            <p><strong>Why.</strong> Some programs only prove themselves on real Windows. The agents build the program (here, or on the machine, whichever works) and run its tests on a Windows machine that you give them. Make it a disposable one, with none of your personal files, no shared folders, no disks of yours attached, and no access to anything on your network you care about: the agents run commands there with the account you give them. Use one machine per project. You create it and, when the project is finished, you destroy it; NoMoreHappyPath never creates, resets or deletes it.</p>
            <p><strong>Where it runs does not matter.</strong> A virtual machine on a Mac, a Linux computer or a PC, or a spare Windows computer: Windows is Windows. You do four things.</p>
            <ol class="help-steps">
              <li><strong>Create it and size it.</strong> In your virtual machine software (or on the spare computer), install Windows 10 or 11 (or Windows Server 2019 or newer) from Microsoft&rsquo;s own installer (<a href="https://www.microsoft.com/software-download/windows11" target="_blank" rel="noopener">Microsoft&rsquo;s Windows 11 download</a>; on a Mac with Apple silicon, <a href="https://docs.getutm.app/guides/windows/" target="_blank" rel="noopener">UTM&rsquo;s Windows guide</a> shows how to get and install the right image; any virtual machine software has a similar guide), make a local account with a password you use nowhere else, and get to its desktop. Give it at least 2 processor cores, 4 GB of memory and 64 GB of disk; comfortable is 4 cores, 8 GB and 100 GB. Delivery restates the exact needs for your project before its first test, so a small machine now can still be enlarged.</li>
              <li><strong>Turn on the ssh server.</strong> On the Windows machine, open PowerShell as Administrator and run these three lines once (Microsoft&rsquo;s own steps: <a href="https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse" target="_blank" rel="noopener">Get started with OpenSSH Server for Windows</a>; Windows Server 2025 already has it installed):
                <pre class="help-code">Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
  Set-Service -Name sshd -StartupType Automatic
  Start-Service sshd</pre>
                Password sign-in is on by default. The installer also opens port 22 in the Windows firewall; to check, run <code>Get-NetFirewallRule -Name OpenSSH-Server-In-TCP</code>.</li>
              <li><strong>Make sure this computer can reach it.</strong> On the Windows machine run <code>ipconfig</code> and note the &ldquo;IPv4 Address&rdquo;. In the Terminal of the computer that runs Mission Control, run <code>ssh -F /dev/null -o PubkeyAuthentication=no account@address</code> (the same plain password sign-in Mission Control uses) (add <code>-p port</code> if you changed the port) and type the password: a Windows prompt means it works (type <code>exit</code>). &ldquo;Connection refused&rdquo; or a timeout means the machine is off, the address is wrong, the ssh service is not running, or its network is not shared or bridged with this computer. &ldquo;Permission denied&rdquo; means it is reachable but the account or password is wrong, or the server has password sign-in turned off. A warning that the host key changed means this address now answers with a different identity: stop, and go on only if you know you rebuilt the machine.</li>
              <li><strong>Give NoMoreHappyPath access.</strong> In Mission Control, on the <strong>Projects</strong> page, press <strong>Test machine</strong> on the project (or <strong>Connect</strong> on the orange card an agent raised; the same <strong>Test machine</strong> button is also in the project&rsquo;s own Mission Control header), type the address, the account name and the password, and press <strong>Connect</strong>. The first connection trusts the machine&rsquo;s identity as it finds it at that moment, which is why it should be a machine on your own network that you just made; the window then shows the machine&rsquo;s host key, and on the Windows machine <code>ssh-keygen -lf C:\ProgramData\ssh\ssh_host_ed25519_key.pub</code> prints the same one if you want to compare. The password is used for that one sign-in and forgotten.</li>
            </ol>
            <p><strong>Everything else is the agents&rsquo; job.</strong> They find out which Windows it is (including whether it is the ARM or the x86-64 kind), choose the matching toolchain, install the tools they need, and clean up after every test. Some projects need an Administrator account (for example to test changes to the registry) or extra tools; Delivery tells you before its first test, so you never have to guess.</p>
            <ul class="help-list">
              <li><strong>Snapshot.</strong> Right after step 3, take a snapshot of the clean machine if your virtual machine software offers it. It is the easy way to start over.</li>
              <li><strong>After you restore a snapshot, rebuild or change the machine,</strong> press <strong>Test machine</strong> and <strong>Connect</strong> again (the card does not know the machine was swapped under it) and tell Delivery. Connecting again makes every earlier result that depended on the machine stale; Delivery then sends the work for review again and the reviewer runs the tests again. A pause, a close, an app restart or a key that stops working makes the card ask for the password by itself; if you press Connect while the project is paused, the Resume keeps it.</li>
              <li><strong>If Windows asks to restart</strong> (for example after an update), let it restart: the ssh server starts again by itself. Because an update changes the machine, press <strong>Connect</strong> again afterwards and tell Delivery, as for a restored snapshot.</li>
              <li><strong>If the address changes,</strong> press Connect with the new address. To avoid it, give the machine a fixed address in your router or virtual machine software.</li>
              <li><strong>When the project is finished,</strong> press <strong>Release this machine</strong> in the Test machine window (that frees it for another project; the key the agents installed stays on the machine), then destroy the virtual machine in your software, or, for a spare computer, wipe and reinstall Windows (or at least turn the ssh server off with <code>Stop-Service sshd</code> and <code>Set-Service sshd -StartupType Disabled</code>).</li>
              <li><strong>Optional:</strong> on a Mac with Apple silicon, virtual machine software such as UTM runs the ARM version of Windows 11; on a PC, VMware, VirtualBox or Hyper-V run the usual x86-64 one. Either is fine.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item id="help-windows-tools" aria-labelledby="help-windows-tools-title">
            <h2 id="help-windows-tools-title">Windows Programs: What To Expect</h2>
            <p>Once your Windows test machine is connected (above), this is what happens, in plain words. You do not need to know how the program is built.</p>
            <ol class="help-steps">
              <li><strong>You say what you want.</strong> For example &ldquo;a small Windows tool that tells me which program is using a port&rdquo;. Delivery says which Windows machine it needs and builds the program.</li>
              <li><strong>The agents set up the machine themselves.</strong> After the one-time setup above, they connect to it over ssh and install the build and test tools they need there; you do not install those or type commands into the machine to get the work done.</li>
              <li><strong>The program is tested on the real Windows machine</strong>, and the independent reviewer (from the other AI company) runs the tests again on the same machine in its own folder.</li>
              <li><strong>You are asked for the password again after any stop.</strong> Pausing, closing or restarting the project, or a key that stops working, makes the <strong>Test machine</strong> card ask for the password again. Enter it and press Connect; the agents carry on. The same <strong>Test machine</strong> button is in the project&rsquo;s own header.</li>
              <li><strong>If part of the work could not be tested, you are told.</strong> The project says <strong>Not fully tested</strong> as soon as a review ends that way, and the agents settle it themselves; you are not asked to wait or to choose. If it still cannot be completed after the safety nets chosen in Settings, the task says <strong>could not finish</strong> and nothing ships. Security, the independent review itself and the integrity of the code cannot be waived.</li>
              <li><strong>When it passes, you get the program: Get the build.</strong> For a new task whose Delivery declared a program build, the acceptance card shows <strong>Get the build</strong> instead of <strong>View app</strong> (a Windows program has nothing to open in a browser; a task that also delivers a web app keeps View app). Projects accepted before this existed keep their old card; a new task is needed to get a program this way. It lists each file with its size and its SHA-256 fingerprint, which machine it was built and tested on, and from which version of the code; it says which Windows it is for, what you need (for example Administrator rights), the steps to try it and what you should see; a line under each file says whether it was started on the test machine before it was collected.</li>
            </ol>
            <p><strong>How to try the program.</strong> Press <strong>Download</strong>, then check that the file is the one that was tested: on Windows run <code>Get-FileHash file.exe</code> in PowerShell (on a Mac <code>shasum -a 256 file</code>, on Linux <code>sha256sum file</code>) and compare it with the SHA-256 on the card; they must match. If they do not, stop and report it: do not run the file. Then follow the steps on the card on a compatible Windows machine (the program is for Windows even when Mission Control runs on a Mac or Linux computer). Windows may warn you that the program is from an unknown publisher: the programs are not code-signed, so run one only because you asked for it. The download keeps working after you accept the work and after you destroy the test machine.</p>
            <ul class="help-list">
              <li><strong>What the app does not do.</strong> It never creates, resets or deletes your Windows machine; one machine serves one project; keep it a throwaway; it does not run on Windows itself (only the machine under test is Windows); it does not sign or publish your program; it does not run the program for you.</li>
              <li><strong>What a test can and cannot show.</strong> The tests only prove what that one machine can show. Only a real problem in the app fails a review. When an agreed requirement could not be tried for real there, the work still comes to your test, its card lists it as <strong>Not tested for real</strong>, and the CTO works on getting it tried. You can try it yourself; nothing else is asked of you.</li>
            </ul>
          </section>

        </div>

        <div class="help-group" id="help-group-phone-apps" data-help-group>
          <h2 class="help-group-title">Phone apps</h2>
          <section class="help-section" data-help-item id="help-phone-apps" aria-labelledby="help-phone-apps-title">
            <h2 id="help-phone-apps-title">Phone Apps</h2>
            <p>Phone apps are built in Flutter. When you give a task its direction, you are asked <strong>&ldquo;Does this task need a mobile build or test environment?&rdquo;</strong> next to the question of what kind of work it is.</p>
            <ul class="help-list">
              <li><strong>No</strong> &mdash; nothing is built or run on a phone. Right for writing a spec, or reading and reviewing the code of a phone app, on any computer.</li>
              <li><strong>Yes</strong> &mdash; NMHP builds the Flutter app and runs it on a simulated phone on this computer; a further box then lets you choose <strong>iPhone</strong>. Choosing Yes without it is refused.</li>
            </ul>
            <p>No is the default the first time; after that, your last answer for this project is remembered and given to Delivery. A task answered Yes shows a &ldquo;Phone: iPhone&rdquo; chip on its header.</p>
            <p><strong>iPhone needs a Mac with Xcode.</strong> On any other computer the iPhone box is shown disabled, with &ldquo;Running an iPhone app needs a Mac with Xcode. Specs and code reviews for iPhone apps work here: choose No.&rdquo; beside it. Before the contract for a Yes task is shown, NMHP itself (never an agent) proves this Mac is ready: Xcode and Flutter both answer, a simulated iPhone exists and starts, a small starter app builds for it, installs and opens on it with one picture kept, and then NMHP cleans up everything it made (a simulator you already had open is left open; NMHP never creates or deletes a simulated phone). Any step that fails shows its own &ldquo;Blocked, needs you&rdquo; card with <strong>Check again</strong>.</p>
            <p><strong>Trying the finished app: Open on iPhone.</strong> On a Mac, when a Flutter app with an iOS folder is ready for your test, the test card shows <strong>Open on iPhone</strong>. It builds the reviewed version, uses the simulated iPhone that is already running (or starts the newest one available), installs and opens the app, and shows the iPhone window (in Device Hub with Xcode 27 and later, in the Simulator app before that). A first build can take several minutes. If anything fails, the card says why and gives a command to run the app yourself.</p>
            <p><strong>Publishing to the App Store, and app signing, stay with you.</strong> NMHP never signs or publishes a phone app.</p>
            <p>To make this Mac ready for iPhone work, each step saying how you know it worked:</p>
            <ol class="help-steps">
              <li>Install Homebrew if <code>brew</code> is not already found (<code>brew -v</code> answers).</li>
              <li><code>brew install --cask flutter</code> (<code>flutter --version</code> answers).</li>
              <li><code>brew install cocoapods</code> (<code>pod --version</code> answers).</li>
              <li>Install Xcode from the App Store and open it once to accept its terms (<code>xcodebuild -version</code> answers).</li>
              <li>In Xcode, Settings, Components, add an iOS simulator (it appears in Xcode&rsquo;s device list).</li>
              <li>Run <code>flutter doctor</code>: it shows a tick beside Flutter and beside Xcode.</li>
            </ol>
          </section>
        </div>

        <div class="help-group" id="help-group-costs-and-limits" data-help-group>
          <h2 class="help-group-title">Costs and limits</h2>
          <section class="help-section" data-help-item aria-labelledby="help-limit-title">
            <h2 id="help-limit-title">When Claude Or Codex Runs Out Of Allowance</h2>
            <p>Claude and Codex work on your own accounts, and an account has a usage allowance. When one runs out, the program stops and prints its own message ("You've hit your session limit &middot; resets 9:43pm" for Claude, "You've hit your usage limit ... try again at 9:45 PM" for Codex). The harness reads that message and waits with it instead of treating the silence as a crash.</p>
            <ul class="help-list">
              <li><strong>What you see:</strong> one amber note on the project page (and on the Projects page) in plain words, for example <em>"The Delivery agent (Codex) shows Codex's usage-limit message; it announced 10:06 PM. Nothing is sent to it until the message goes; it continues then."</em> That agent's row reads <strong>WAITING: USAGE LIMIT</strong>. If the program printed no usable time, the note says <strong>(estimated)</strong> and the harness looks again about an hour later. A time on another day shows its date. There is no red alarm, because nothing is needed from you.</li>
              <li><strong>What the harness does:</strong> it holds <strong>that one agent</strong>. Nothing is typed into its window, it is not restarted and not replaced, and its messages wait in line. The other agents keep working. Claude Code continues by itself at the announced time. If the message is still on the screen a minute after the announced time, the harness types <strong>one</strong> short line ("Please continue where you stopped"; a Reviewer is asked to check the board for its current assignment). If it is still there a minute after that, the note says so and the agent keeps waiting.</li>
              <li><strong>When the message goes away</strong> (the program answered, or the line left the screen) the waiting ends, the queued messages are delivered, and for two minutes the harness will not treat the agent as stuck while it picks up again.</li>
              <li><strong>Reviews stay independent.</strong> If the Reviewer is the one waiting, the review waits for it. The harness does not start a second Reviewer against the same allowance, and it never hands a review to the company that wrote the work. A review that was waiting for a long time may be reopened and picked up again; an obsolete assignment is never typed.</li>
              <li><strong>What it does not do:</strong> it does not switch an agent to another company mid-task, use a different account, or use an API key to get around a limit. Gemini's own quota message is handled as before: the banner asks you to choose another provider for that role in Settings.</li>
            </ul>
            <p class="help-callout">If the note is wrong (for example the agent only quoted the message in its own text), <strong>type any message into that agent's terminal window</strong>. When the program answers, the harness continues by itself. Usually you only wait: the note tells you the time.</p>
          </section>

        </div>

        <div class="help-group" id="help-group-when-stuck" data-help-group>
          <h2 class="help-group-title">When something is stuck</h2>
          <section class="help-section" data-help-item aria-labelledby="help-trouble-title">
            <h2 id="help-trouble-title">When Something Looks Wrong</h2>
            <table class="help-table">
              <thead><tr><th>What you see</th><th>What it means and what to do</th></tr></thead>
              <tbody>
                <tr><td>Chat box is greyed with a notice</td><td>No working OpenAI key. Open Settings → Project chat key and save one; the notice names the exact problem when a key exists but cannot be used.</td></tr>
                <tr><td>The computer goes to sleep</td><td>Keep this computer awake and plugged in for as long as a task is working. When the computer sleeps, the agents and the test that is running stop, and the project can break or close. On a Mac: System Settings, Lock Screen, and Battery (or Energy) Options, turn on "Prevent automatic sleeping on power adapter when the display is off", and keep the lid open. On Linux: Settings, Power, Automatic suspend Off. If you leave for a long time, press <strong>Pause project</strong> first.</td></tr>
                <tr><td>A red card says "Blocked, needs you"</td><td>An agent got stuck, the CTO could not clear it, and the project paused itself so nothing more is spent. The card says the problem and what to do. Fix it, then press Resume. The same red card (and the same email) also comes when a part of a task stopped after repeated failed reviews (the card lists the reviewer's open findings, each with <strong>Does not apply — close it</strong>, and has the buttons <strong>Fix once more</strong>, <strong>Take what you have</strong> and <strong>Stop</strong>: close the findings that do not apply and the part is released on your decision; Take what you have releases the last reviewed version as it is; a finding marked safety, data loss or leak asks for a sentence in your own words instead of a click), when the board refused a builder's command three times, and when nobody has worked on a task for ten minutes. Every task's requirements carry a <strong>Users:</strong> line (yours, or "solo owner on his own machine" by default) and the reviewer judges security against it, so a solo app is never failed for an outsider that does not exist. If you saved an address in Settings → Warning email, the app also sends you one email the first time this happens, so you do not have to be watching the screen. Fill in the card and press <strong>Save</strong> first, then <strong>Send a test email</strong> to check that it reaches you. For Gmail: mail server smtp.gmail.com, port 587, your address as the user name, and an app password (not your normal one).</td></tr>
                <tr><td>View app says the app could not start</td><td>View app starts your project by its own <strong>start.sh</strong> when it has one, a Streamlit page with Streamlit, and otherwise <strong>python3 app.py</strong>, <strong>server.py</strong> or <strong>main.py</strong>, or <strong>npm start</strong>, on a free port it passes in <strong>PORT</strong>. If your app starts another way, ask the builder to add a <strong>start.sh</strong> at the top of the project; the card also shows the command to run it yourself. A Flutter phone app on a Mac uses <strong>Open on iPhone</strong> instead (see Phone apps).</td></tr>
                <tr><td>A screen check lists something as "not shown in this capture"</td><td>The reviewer's browser loads nothing from outside your computer, so map tiles, fonts or pictures from other sites are left out. What your app draws itself, maps and charts included, is drawn and checked. This is the browser's limit, not a problem with your app, and it does not fail the review.</td></tr>
                <tr><td>An agent launch button is greyed</td><td>That role is at its session limit. Stop one of its running terminals first.</td></tr>
                <tr><td>"This project is closed" over the board</td><td>The board is not running. Go to Projects and click Open.</td></tr>
                <tr><td>Buttons disabled and a paused banner</td><td>The project is paused. Resume it from the Projects page to make changes. <strong>Cancel this task</strong> still works while paused.</td></tr>
                <tr><td>An agent was refused the same thing three times</td><td>The app logs it as a defect and wakes the CTO to fix it or hand the agent the exact workaround. The task is not put on hold and you do not need to do anything.</td></tr>
                <tr><td>A change you expected has not appeared</td><td>An update is waiting for the open project to close. Close or pause it and the app restarts itself within seconds.</td></tr>
                <tr><td>A red blinking banner says an agent is waiting for you</td><td>That agent's Terminal window has stopped at a question — usually a "Do you want to proceed?" permission prompt, or a line that says it needs you to act — and nothing moves until it is answered. Switch to that Terminal window and answer it. Managed agents are launched so this should not happen; if it keeps happening, note which prompt you saw and tell your developer.</td></tr>
                <tr><td>An agent stops with quota, credit, or billing errors — or just stalls</td><td>Your OpenAI, Anthropic or Google account ran out of credit or hit its usage limit (Gemini: your Google AI plan's quota, billing at one.google.com). <strong>The app does not crash</strong> — the agent's terminal shows the provider's error, and Settings → Test connection names the account that needs attention. Top up or upgrade on the provider's site (OpenAI: platform.openai.com/billing · Anthropic: your Claude plan), then continue the task; nothing on the board is lost.</td></tr>
                <tr><td>An agent dies with "requires a newer version" or a 400 error about the model</td><td>The installed CLI is older than the model you chose, or your account has no access to it. Update that CLI (Codex: <strong>npm install -g @openai/codex</strong>; Claude: reinstall from claude.com/claude-code), or pick a different model in Settings. <strong>Test connection</strong> now makes a real one-word request, so it catches this before a task starts.</td></tr>
                <tr><td>The console runs a CLI but the app says it is not found</td><td>The app does not read your shell profile. It searches the standard install locations itself (including ~/.local/bin); click Test connection again after installing. If the CLI lives somewhere unusual, move or link it into ~/.local/bin.</td></tr>
                <tr><td>"Update now" does not appear although a newer version exists</td><td>A project is running. Pause or close it and check again — the app never restarts under running work. If the dialog reports local changes instead, your installation folder was edited by hand; the update refuses to overwrite anything and shows the manual command.</td></tr>
                <tr><td>Leftover app processes ("ghost shells")</td><td>Run <strong>bash scripts/stop_all.sh</strong> from the installation folder — it stops only that installation's processes and its auto-start service; --list previews first.</td></tr>
                <tr><td>Something else</td><td>The app's log is at ~/Library/Logs/harness-next.log — its last lines usually name the problem.</td></tr>
              </tbody>
            </table>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-lifecycle-title">
            <h2 id="help-lifecycle-title">Pause, Close, Or Delete A Project</h2>
            <table class="help-table">
              <thead><tr><th>Action</th><th>What it means</th></tr></thead>
              <tbody>
                <tr><td>Pause project</td><td>Stops agent work safely and freezes the board. Open it later and everything resumes from the saved state. You can still cancel a task while the project is paused.</td></tr>
                <tr><td>Close project (on the board)</td><td>Parks the board and returns to Projects. Nothing is lost; Open brings it right back. Closing also lets a waiting app update apply.</td></tr>
                <tr><td>Projects list</td><td>Only the project that is open is loaded. Every other project shows <em>Not open. Open or resume it to see its progress.</em> Its Open, Resume, Delete and Test machine buttons still work, and its Test machine window shows that project's saved machine when you open it.</td></tr>
                <tr><td>Delete</td><td>Takes the project off this list, including the one that is open (it is closed first). Your code folder on disk is never deleted; delete it in Finder if you want it gone.</td></tr>
              </tbody>
            </table>
          </section>

        </div>

        <div class="help-group" id="help-group-legal" data-help-group>
          <h2 class="help-group-title">Legal</h2>
          <section class="help-section" data-help-item aria-labelledby="help-limits-title">
            <h2 id="help-limits-title">Your Responsibility, And What The Agents Can Do</h2>
            <p class="help-callout"><strong>Using this software is entirely your own responsibility.</strong> It is provided as-is, with no warranty of any kind — see the LICENSE. You decide what the agents work on, you review the results, and you own what you accept and where you deploy it. Bugs and defects in the app, or in what its agents build, are not the responsibility of KpiMinds LLC to the extent applicable law allows; the license covers this software, not the projects you build with it.</p>
            <ul class="help-list">
              <li><strong>The agents can do whatever they need to do inside the project folder you choose</strong> — create, edit, delete, and run code there — <strong>and they can also change and delete files elsewhere in your home folder</strong> (see What The Agents Can Reach). That power is what makes them useful, and it is real.</li>
              <li>Never run the agents on an account holding things you cannot afford to lose without a backup. Keep the project in version control (git) or back it up first; adopt the exact project folder, not a parent folder that contains unrelated work.</li>
              <li>Agents spend money on <strong>your</strong> OpenAI, Anthropic and Google accounts while they work. Their usage is your bill; the Stop buttons exist for a reason.</li>
              <li>Everything runs and stays on your Mac. Nothing is sent to us — which also means we cannot see, restore, or recover anything for you.</li>
              <li>Clicking <strong>Accepted</strong> is your decision. The platform gates and collects evidence, but the final judgment — especially before anything reaches real users — is yours.</li>
            </ul>
          </section>

          <section class="help-section" data-help-item aria-labelledby="help-legal-title">
            <h2 id="help-legal-title">Legal — Apache 2.0, and a Safety Notice</h2>
            <p class="help-callout"><strong>This software is open source under the Apache License, Version 2.0.</strong> It is provided as-is, without warranty, and the license limits liability (sections 7 and 8). The AI agents act autonomously and can create, change, delete, execute and spend on the accounts you connect; the <strong>Legal</strong> page carries an informational safety notice about that. The notice adds no conditions to the license.</p>
            <p>The full license ships as the LICENSE file with the software; the safety notice ships as the DISCLAIMER file beside it and is repeated on the <strong>Legal</strong> page in the top menu.</p>
          </section>

        </div>
      </div>
    </section>

    <section id="legal-page" hidden>
      <div class="hero"><div><div class="eyebrow">Open-source licensing and safety</div><h1>Apache 2.0 and Operational Safety</h1><p class="hero-copy">NoMoreHappyPath is licensed under Apache License 2.0. This page summarizes the license and provides informational safety guidance about autonomous agents; it does not modify the license or add conditions.</p></div></div>
      <div class="help-shell">
        <section class="help-section" aria-labelledby="legal-license-title">
          <h2 id="legal-license-title">1. License — Apache License, Version 2.0</h2>
          <p>This software is open source under the <strong>Apache License, Version 2.0</strong>, copyright holder <strong>KpiMinds LLC</strong>. You may use, modify and distribute it, including commercially, under that license's terms; it is provided without warranty, and the license's own disclaimer of warranty and limitation of liability (sections 7 and 8) are the only terms that apply. The full text ships as the LICENSE file with the software. Contact: license@kpiminds.com.</p>
          <p>This software, and any code or other output that AI agents produce while using it, is provided as is. As sections 7 and 8 of the license state, and to the extent applicable law allows, unless a law or a written agreement says otherwise, KpiMinds LLC gives no warranty for and is not liable for bugs, defects, security flaws or lost data in this software or in what the agents produce. The license covers this software, not the projects you build with it: you review, own and are responsible for what you build and deploy.</p>
        </section>

        <section class="help-section" aria-labelledby="legal-notice-title">
          <h2 id="legal-notice-title">2. Safety Notice (informational)</h2>
          <p><strong>This notice is informational. It does not modify, and adds no conditions to, the Apache License, Version 2.0.</strong> The license's own disclaimer of warranty (section 7) and limitation of liability (section 8) are the only terms that apply.</p>
          <p>This software orchestrates third-party AI agents that are non-deterministic and act autonomously. They are not limited to the folders you designate. There and elsewhere on your computer, including in your home folder, they can create, modify, delete and execute files and commands, and they can incur charges or use up quota on the third-party accounts you connect (including OpenAI, Anthropic and Google accounts and API keys). Things that have happened with tools like this include loss or deletion of data or code, defective or insecure output, unintended command execution and unexpected charges. Choose the folder carefully, but do not count on that choice to protect your other files. Keep the project in version control, keep backups of anything you cannot afford to lose, consider a separate account or a virtual machine, review output before you rely on it, and decide for yourself what to accept or deploy.</p>
        </section>
        <section class="help-section" aria-labelledby="legal-thirdparty-title">
          <h2 id="legal-thirdparty-title">3. Third-Party Services</h2>
          <p>The Codex CLI, Claude Code CLI, the OpenAI API and, optionally, Google's Antigravity CLI (which runs Gemini models) are third-party services governed by their own terms and billed or quota-limited on your own accounts. KpiMinds LLC is not a party to those relationships and does not operate those services.</p>
          <p>Gemini through the Antigravity CLI uses your own Google account. The CLI shows Google's Terms of Service and Data Use choice (including whether Google may use your interactions) when you first sign in; that choice is yours, and this software never makes it for you. Whatever a Gemini agent can reach in any role (Delivery, Reviewer or CTO): its prompts, the files it reads, command output and other content its sandbox lets it read, not only your project folder, can be sent to Google by that CLI under Google's terms and your choice. A free Google account has a small usage quota; Google's plans and billing are between you and Google. This software accepts no API key for Gemini.</p>
          <p>NoMoreHappyPath is an independent project. It is not affiliated with, sponsored by or endorsed by OpenAI, Anthropic or Google. OpenAI, Codex, Anthropic, Claude, Google, Gemini and Antigravity are names or trademarks of their respective owners and are used here only to say which tools the software can work with.</p>
        </section>
        <section class="help-section" aria-labelledby="legal-general-title">
          <h2 id="legal-general-title">4. Build Attribution</h2>
          <p><strong>Build attribution:</strong> projects created ("scaffolded") by this software include a visible BUILT_WITH.md file identifying NoMoreHappyPath as the build tool, with the creation time and a non-personal installation identifier. Adopted repositories are never written to. The project's code belongs to its owner; the stamp records only the tool.</p>
          <p>The same notice ships as the DISCLAIMER file beside the LICENSE. Contact: license@kpiminds.com.</p>
        </section>
      </div>
    </section>
  </main>

  <div id="status" class="notice" role="status" aria-live="polite" hidden></div>

  <dialog id="update-dialog" aria-labelledby="update-dialog-title"><div class="modal"><h2 id="update-dialog-title">Software update</h2><p>Version <strong id="update-installed">…</strong>. The check asks only the GitHub page this copy was installed from; nothing is sent anywhere else.</p><p class="notice" id="update-status" role="status" aria-live="polite"></p><p id="update-consent" hidden>Updating fast-forwards this installation and restarts the app. Your projects, boards, and settings are not touched.</p><div class="modal-actions"><a id="update-notes" class="button secondary" href="https://github.com/nomorehappypath/nomorehappypath/releases" target="_blank" rel="noopener" hidden>What changed</a><button type="button" class="button secondary" id="update-check">Check again</button><button type="button" class="button" id="update-apply" hidden>Update now</button><button type="button" class="button secondary" id="update-close">Close</button></div></div></dialog>

  <dialog id="create-dialog" aria-labelledby="create-title">
    <form class="modal" id="create-form" novalidate>
      <h2 id="create-title">New project</h2>
      <p class="modal-copy" id="create-copy">Create a dedicated workspace for your next idea.</p>
      <div class="field"><label for="project-name">Name</label><input id="project-name" name="name" required autocomplete="off"></div>
      <div class="field"><label for="project-description">Description</label><textarea id="project-description" name="description" rows="4" autocomplete="off" placeholder="Describe what this project is for and what matters about it."></textarea><p class="field-hint">This appears on the project card, so a short paragraph works well.</p></div>
      <div class="field">
        <label id="project-folder-label" for="project-folder-typed">Parent folder</label>
        <div class="folder-control"><button class="button secondary" type="button" id="project-folder-browse">Choose folder</button><input class="typed-path" type="text" id="project-folder-typed" placeholder="/home/you/projects" spellcheck="false" hidden><output class="selected-path empty" id="project-folder-path">No folder selected</output></div>
        <p class="field-hint" id="project-folder-hint">Your project folder will be created inside the selected location.</p>
        <div class="folder-preview" id="project-folder-preview" hidden></div>
      </div>
      <div class="field"><label class="checkbox-field"><input type="checkbox" id="project-support-plan"> This app gets Support</label><p class="field-hint">A dedicated Support installation can watch this app: writes <code>SUPPORT_PLAN.md</code> into the build and makes the app send its version and an <code>nmhp.support.check</code> event. Off by default; an existing project can turn it on later with the line in Give direction.</p></div>
      <p class="form-error" id="create-error" role="alert" aria-live="polite"></p>
      <div class="dialog-actions"><button class="button secondary" type="button" id="create-cancel">Cancel</button><button class="button" type="submit" id="create-save">Save project</button></div>
    </form>
  </dialog>

  <dialog id="repair-dialog" aria-labelledby="repair-title">
    <form class="modal" id="repair-form" novalidate>
      <h2 id="repair-title">Project folder and GitHub upload</h2>
      <p class="modal-copy">If the project moved, choose the folder where it lives now. Saved harness data and project history will be preserved.</p>
      <div class="field"><label>Current folder</label><div class="selected-path" id="repair-current-path"></div></div>
      <div class="field"><label for="repair-folder-typed">New folder</label><div class="folder-control"><button class="button secondary" type="button" id="repair-folder-browse">Choose folder</button><input class="typed-path" type="text" id="repair-folder-typed" placeholder="/home/you/projects/thing" spellcheck="false" hidden><output class="selected-path empty" id="repair-folder-path">No folder selected</output></div></div>
      <p class="modal-copy">Upload on accept (optional): when you accept a task, the approved version is also uploaded to the repository and branch below, using this computer's own git sign-in. Leave both empty to turn it off.</p>
      <div class="field"><label for="repair-upload-url">GitHub (or other Git) repository to upload to</label><input type="text" id="repair-upload-url" placeholder="git@github.com:you/project.git" spellcheck="false" autocomplete="off"></div>
      <div class="field"><label for="repair-upload-branch">Branch</label><input type="text" id="repair-upload-branch" placeholder="main" spellcheck="false" autocomplete="off"></div>
      <p class="form-error" id="repair-error" role="alert" aria-live="polite"></p>
      <div class="dialog-actions"><button class="button secondary" type="button" id="repair-cancel">Cancel</button><button class="button" type="submit" id="repair-save">Save</button></div>
    </form>
  </dialog>

  <dialog id="folder-browser" aria-labelledby="folder-browser-title">
    <div class="modal fb-modal">
      <h2 id="folder-browser-title">Choose folder</h2>
      <p class="modal-copy" id="folder-browser-prompt">Folders on the computer running NoMoreHappyPath.</p>
      <div class="fb-bar">
        <button class="button secondary" type="button" id="folder-browser-up" aria-label="Parent folder">&#8593; Parent</button>
        <input type="text" id="folder-browser-path" aria-label="Folder path (type a path and press Enter)" spellcheck="false" autocomplete="off">
      </div>
      <div class="fb-body">
        <nav class="fb-places" id="folder-browser-places" aria-label="Places"></nav>
        <div class="fb-list" id="folder-browser-list" role="listbox" aria-label="Folders" tabindex="0"></div>
      </div>
      <p class="fb-status" id="folder-browser-status" role="status" aria-live="polite"></p>
      <p class="form-error" id="folder-browser-error" role="alert" aria-live="polite"></p>
      <div class="fb-actions">
        <button class="button secondary" type="button" id="folder-browser-new">New Folder</button>
        <span class="fb-spacer"></span>
        <button class="button secondary" type="button" id="folder-browser-cancel">Cancel</button>
        <button class="button" type="button" id="folder-browser-select">Choose</button>
      </div>
    </div>
  </dialog>

  <dialog id="machine-dialog" aria-labelledby="machine-title">
    <form class="modal" id="machine-form" novalidate autocomplete="off">
      <h2 id="machine-title">Test machine</h2>
      <p class="modal-copy" id="machine-copy">A machine you name (for example a Windows VM) where the agents test what they build. You type its password here once; the agents never see it.</p>
      <div class="machine-card" id="machine-state" role="status" aria-live="polite"></div>
      <p class="field-hint"><a href="?page=help#help-windows-vm" data-help-link>How to create the Windows test machine, why, and what to enter</a></p>
      <details class="machine-prereq"><summary>What the machine needs before you press Connect</summary><ul id="machine-prereq"></ul></details>
      <div class="field"><label for="machine-address">Address</label><input id="machine-address" autocomplete="off" spellcheck="false" placeholder="192.168.64.5"></div>
      <div class="field"><label for="machine-user">Account name on the machine</label><input id="machine-user" autocomplete="off" spellcheck="false" placeholder="WindowsVM"></div>
      <div class="field"><label for="machine-port">Port</label><input id="machine-port" inputmode="numeric" autocomplete="off" value="22" spellcheck="false"></div>
      <div class="field"><label for="machine-password">Password for that account</label><input id="machine-password" type="password" autocomplete="new-password" spellcheck="false" aria-describedby="machine-password-hint"><p class="field-hint" id="machine-password-hint">Used for this one connection and then forgotten: it is never saved, logged or shown to an agent. Use a password that exists only for this throwaway machine.</p></div>
      <p class="machine-warning" id="machine-warning" role="status" hidden></p>
      <div class="machine-identity" id="machine-identity" hidden></div>
      <div class="machine-busy" id="machine-busy" hidden><div class="spinner" aria-hidden="true"></div><span id="machine-busy-text"></span></div>
      <p class="form-error" id="machine-error" role="alert" aria-live="polite"></p>
      <div class="dialog-actions"><button class="button ghost" type="button" id="machine-release" hidden>Release this machine</button><button class="button secondary" type="button" id="machine-finish" hidden>Mark setup finished</button><button class="button secondary" type="button" id="machine-check" hidden>Check the machine</button><button class="button secondary" type="button" id="machine-close">Close</button><button class="button" type="submit" id="machine-connect">Connect</button></div>
    </form>
  </dialog>

  <dialog id="remove-dialog" aria-labelledby="remove-title">
    <form class="modal" id="remove-form">
      <h2 id="remove-title">Delete project?</h2>
      <p class="modal-copy">Delete <strong id="remove-project-name"></strong>? This removes it from your list.</p>
      <p class="danger-copy">Your folder <strong id="remove-project-folder"></strong> is not deleted; delete it in Finder if you want it gone.</p>
      <p class="form-error" id="remove-error" role="alert" aria-live="polite"></p>
      <div class="dialog-actions"><button class="button secondary" type="button" id="remove-cancel">Cancel</button><button class="button danger" type="submit" id="remove-confirm">Delete</button></div>
    </form>
  </dialog>

  <script>
    const q = (selector) => document.querySelector(selector);
    const esc = (value = '') => String(value).replace(/[&<>'"]/g, (char) => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
    const status = (message, tone = '') => {
      const node = q('#status');
      node.textContent = message || '';
      node.className = `notice ${tone}`.trim();
      node.hidden = !message;
    };
    const api = async (path, options) => {
      const response = await fetch(path, options);
      const value = await response.json();
      if (!response.ok) throw new Error(value.error || response.statusText);
      return value;
    };
    const postAction = (path) => api(path, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: '{}',
    });
    const when = (value) => {
      if (!value) return 'No activity yet';
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return 'Activity recorded';
      return new Intl.DateTimeFormat(undefined, {month:'short', day:'numeric', hour:'numeric', minute:'2-digit'}).format(date);
    };
    const machineParts = (project) => {
      const m = project.test_machine || {};
      if (!m.state || m.state === 'unknown') return {html: '', needs: false};
      const needsWork = Boolean(m.request && m.request.reason) || (m.connected && !m.usable) || ['damaged', 'reauth_required', 'manager_down', 'baseline_incomplete'].includes(m.state);
      const where = m.connected ? `${esc(m.user)}@${esc(m.address)}` : '';
      let text;
      if (m.request && m.request.reason && !m.usable) text = `<strong>An agent needs the test machine.</strong> ${esc(m.request.by || 'An agent')} said: ${esc(m.request.reason)}`;
      else if (m.connected && !m.usable && m.state === 'baseline_incomplete') text = `<strong>Test machine ${where}: a setup was left unfinished.</strong> A running task finishes it by itself. If nothing is running, open this machine and press Mark setup finished.`;
      else if (m.connected && !m.usable) text = `<strong>Test machine ${where} needs you.</strong> ${esc(m.cause_text || m.message)}`;
      else if (m.connected) text = `<strong>Test machine connected: ${where}</strong>, ${m.ready ? 'ready for testing' : 'agents are still setting it up'}.`;
      else if (m.state === 'not_connected' && !(m.request && m.request.reason)) return {html: '', needs: false};
      else text = `<strong>Test machine not connected.</strong> ${esc(m.message || '')}`;
      const recovering = (m.recovering || []).length ? `<small>Recovering ${(m.recovering || []).length} request${(m.recovering || []).length === 1 ? '' : 's'}: the agents are re-running work that depended on the old connection.</small>` : '';
      const fingerprint = m.connected && m.fingerprint ? `<small>Machine identity ${esc(m.fingerprint)}</small>` : '';
      const helpLink = m.connected && m.usable ? '' : '<small><a href="?page=help#help-windows-vm" data-help-link>How to create the Windows test machine</a></small>';
      return {needs: needsWork, html: `<div class="machine-card ${needsWork ? 'needs' : m.usable ? 'ok' : ''}" data-machine-card="${esc(project.id)}"><div class="machine-line"><span>${text}</span><button class="button ${needsWork ? '' : 'secondary'}" data-act="machine" data-id="${esc(project.id)}">${m.connected && m.usable ? 'Manage' : 'Connect'}</button></div>${fingerprint}${recovering}${helpLink}</div>`};
    };
    const machineStrip = (project) => machineParts(project).html;
    // ---- Mission Control story (2026-10-27): the Now card. Every sentence comes from the manager's project_now (story.py) and is escaped here. ----
    const stepPercent = (now) => Math.max(0, Math.min(100, Math.round(100 * Number(now.step || 0) / Number(now.of || 26))));
    const nowBlock = (project, held) => {
      const pn = project.project_now || null;
      const text = held ? 'Needs repair: ' + project.control_plane_hold : pn ? pn.now : project.latest_progress;
      const next = !held && pn && pn.next ? `<div class="now-next">${esc(pn.next)}</div>` : '';
      const need = !held && pn && pn.needs_you ? `<div class="now-needs" role="status">Needs you: ${esc(pn.needs_you.action)}</div>` : '';
      const stepped = pn && pn.has_task && Number(pn.step) > 0;
      const bar = stepped
        ? `<div class="step-line"><span>Step ${Number(pn.step)} of ${Number(pn.of)} · ${esc(pn.step_title)}</span><span>${esc(pn.elapsed || '')}</span></div><div class="bar" role="progressbar" aria-label="Step ${Number(pn.step)} of ${Number(pn.of)}" aria-valuemin="0" aria-valuemax="${Number(pn.of)}" aria-valuenow="${Number(pn.step)}"><i style="width:${stepPercent(pn)}%"></i></div>`
        : '';
      const task = project.control_plane_hold ? project.control_plane_hold_task : project.latest_task;
      const label = task ? `<div class="now-task">Task: ${esc(task)}</div>` : '';
      return `<div class="now-block"><div class="now-label">Now</div><div class="now-sentence" data-now-sentence>${esc(text)}</div>${next}${need}${bar}${label}</div>`;
    };
    const pillRow = (project, counts) => {
      const pn = project.project_now || {};
      const companies = pn.companies || {};
      const pills = [];
      if (companies.builder) pills.push(`Builder · ${esc(companies.builder)}`);
      if (companies.reviewer) pills.push(`Reviewer · ${esc(companies.reviewer)}`);
      if (pn.has_task && pn.cost) pills.push(esc(pn.cost));
      if (pn.has_task && pn.codex_window) pills.push(esc(pn.codex_window));
      const spans = pills.map((text) => `<span class="pill">${text}</span>`);
      if (counts.awaiting_owner) spans.push(`<span class="pill metric waiting-you"><strong>${counts.awaiting_owner}</strong> waiting for you</span>`);
      return spans.length ? `<div class="pills">${spans.join('')}</div>` : '';
    };
    const row = (project) => {
      const starting = Boolean(project.starting);
      const workerStopped = Boolean(project.worker_error);
      const held = Boolean(project.control_plane_hold);
      const state = !project.health.ok || held ? 'unhealthy' : project.paused ? 'paused' : starting ? 'running' : workerStopped ? 'stopped' : project.active ? 'active' : project.running ? 'running' : 'idle';
      const stateLabel = !project.health.ok ? 'Needs repair' : held ? 'Needs repair' : project.paused ? (project.active ? 'Paused · open' : 'Paused') : starting ? 'Starting' : workerStopped ? 'Board stopped' : project.active ? 'Open' : project.running ? 'Running' : 'Idle';
      const health = project.health.ok ? '' : `<span class="badge bad" title="${esc(project.health.reasons.join('; '))}">Needs repair</span>`;
      // A paused open project looked identical to the closed paused ones, so it says it is the open one.
      const pausedOpen = project.health.ok && !held && project.paused && project.active;
      const stateTitle = pausedOpen ? ' title="Still your open project. Delete closes it first, then takes it off the list."'
        : workerStopped ? ` title="${esc(project.worker_error)}"` : '';
      const counts = project.task_counts;
      const agents = project.agent_counts || {total: 0};
      const pn = project.project_now || {};
      const description = project.description
        ? `<p class="description">${esc(project.description)}</p>`
        : '<p class="description empty-copy">No description added yet.</p>';
      // The owner's rule: ANY project opens at ANY time - paused, stopped,
      // active, or unhealthy - unless it was deleted. One button, one verb.
      // A paused project's Open resumes it; an active unpaused project's
      // Open goes straight to its board.
      const primary = starting
        ? `<button class="button" disabled data-starting="1">Starting · loading the board${project.starting_seconds ? ' (' + project.starting_seconds + 's)' : ''}</button>`
        : project.active && !project.paused
        ? `<button class="button" data-act="view" data-id="${esc(project.id)}">Open Mission Control</button><button class="button secondary" data-act="pause" data-id="${esc(project.id)}">Pause project</button>`
        : `<button class="button" data-act="open" data-id="${esc(project.id)}">${project.paused ? 'Resume project' : 'Open project'}</button>`;
      const reopen = project.reopen_restores
        ? '<p class="description" data-reopen-restores="1">Open it and your agents come back with their saved work.</p>' : '';
      const machine = machineParts(project);
      const machineBtn = machine.html ? '' : `<button class="button secondary" data-act="machine" data-id="${esc(project.id)}">Test machine</button>`;
      const remove = `<button class="button danger" data-act="remove" data-id="${esc(project.id)}">Delete</button>`;
      // Where each link goes: an open, running project goes straight to its board; any other opens (or resumes) it first.
      const goAct = project.active && !project.paused ? 'view' : 'open';
      const link = (label, hash) => starting ? '' : `<button type="button" data-act="${goAct}" data-id="${esc(project.id)}" data-go="${hash}">${label}</button>`;
      const links = project.paused ? '' : `<div class="card-links">${link('Open the story →', '')}${counts.total ? link(`History (${Number(counts.total)} ${counts.total === 1 ? 'task' : 'tasks'})`, '#history') : ''}${link('Ask about it', '#project-chat')}</div>`;
      const tell = pn.tell_builder && !starting && !project.paused && project.health.ok
        ? `<button type="button" class="button tell-builder" data-act="${goAct}" data-id="${esc(project.id)}" data-go="#start-direction">Tell the builder what to build</button>` : '';
      const needsYou = (pn.needs_you || (project.waiting_sessions || []).length) ? ' needs-you' : '';
      // Owner 2026-12-24: a project that uses a model that is no longer current turns red and says what to change.
      const obsolete = project.obsolete_models || [];
      const obsoleteClass = obsolete.length ? ' obsolete-model' : '';
      const obsoleteBadge = obsolete.length ? '<span class="badge bad" data-obsolete-badge="1">Obsolete model</span>' : '';
      const obsoleteNotice = obsolete.length ? `<div class="obsolete-notice" data-obsolete-notice="1" role="status"><strong>This project uses ${obsolete.length === 1 ? 'a model that is' : 'models that are'} no longer current.</strong><ul>${obsolete.map((use) => `<li>${esc(use.where)}: <code>${esc(use.model)}</code> — use <code>${esc(use.replacement)}</code> instead.</li>`).join('')}</ul>Change it in Settings. An agent already started keeps its old model until you stop it and start a new one.<div><button class="button secondary" type="button" data-page="settings" data-obsolete-settings="1">Open Settings</button></div></div>` : '';
      // Everything operational sits in this project's Advanced menu (same ids and data-act values as before). A test machine that
      // needs the owner is the one exception: it stays out in the open, because something is waiting on him.
      return `<article class="project ${state}${needsYou}${obsoleteClass}" data-project-id="${esc(project.id)}">
        <div>
          <div class="project-top"><h3>${esc(project.name)}</h3><span class="badges"><span class="badge ${state}"${stateTitle}>${stateLabel}</span><span class="badge kind">${esc(project.kind)}</span>${obsoleteBadge}${(project.waiting_sessions||[]).length ? `<span class="badge waiting">${(project.waiting_sessions||[]).length === 1 ? "Waiting for you" : (project.waiting_sessions||[]).length + " waiting for you"}</span>` : ""}${health}</span></div>
          ${description}
          ${obsoleteNotice}
          ${nowBlock(project, held)}
          ${pillRow(project, counts)}
          ${tell}
          ${links}
          ${reopen}
          ${machine.needs ? machine.html : ''}
          <details class="adv" data-adv="${esc(project.id)}"><summary>Advanced</summary><div class="adv-body">
            ${project.board_loaded === false ? '' : `<div class="metrics">
              <span class="metric"><strong>${counts.total}</strong> tasks</span>
              <span class="metric"><strong>${counts.passed}</strong> accepted</span>
              <span class="metric"><strong>${counts.open}</strong> in progress</span>
              <span class="metric"><strong>${agents.total || 0}</strong> active agents</span>
            </div>`}
            ${machine.needs ? '' : machine.html}
            <div class="path" title="${esc(project.code_root)}"><span aria-hidden="true">⌁</span><span>${esc(project.code_root)}</span></div>
            <div class="last-active">Last activity <strong>${when(project.last_board_activity || project.last_active_at)}</strong></div>
            <div class="adv-actions">${machineBtn}<button class="button secondary" data-act="repair" data-id="${esc(project.id)}">Folder and GitHub upload</button>${remove}</div>
          </div></details>
        </div>
        <div class="project-side">
          <div class="actions">${primary}</div>
        </div>
      </article>`;
    };
    const waitingSince = (iso) => {
      const started = new Date(iso); if (Number.isNaN(started.getTime())) return '';
      const minutes = Math.max(0, Math.round((Date.now() - started.getTime()) / 60000));
      return minutes < 1 ? 'just now' : minutes === 1 ? 'for 1 minute' : `for ${minutes} minutes`;
    };
    const renderWaiting = (projects) => {
      const banner = q('#waiting-banner'); if (!banner) return;
      const waiting = [];
      for (const project of projects) for (const session of project.waiting_sessions || []) waiting.push({project, session});
      if (!waiting.length) { banner.hidden = true; banner.replaceChildren(); return; }
      banner.hidden = false;
      banner.innerHTML = `<div>${waiting.length === 1 ? 'An agent is waiting for you' : `${waiting.length} agents are waiting for you`} — nothing moves until you answer in its Terminal window.</div>`
        + waiting.map(({project, session}) => `<p>${esc(project.name)}: ${esc(session.role || session.label)} (${esc(session.label)}) ${esc(session.reason)} — waiting ${esc(waitingSince(session.since))}.</p>`).join('')
        + '<small>Switch to that Terminal window and answer the prompt. Managed agents are launched so this should not happen; if it keeps happening, tell your developer which prompt you saw.</small>';
    };
    const renderLimitNotice = (projects) => {
      const box = q('#limit-notice'); if (!box) return;
      const notices = [];
      for (const project of projects) for (const item of project.limit_notices || []) notices.push({project, item});
      if (!notices.length) { box.hidden = true; box.replaceChildren(); return; }
      box.hidden = false;
      box.innerHTML = notices.map(({project, item}) => `<p><strong>${esc(project.name)}:</strong> ${esc(item.notice)}</p>`).join('');
    };
    const greeting = () => { const hour = new Date().getHours(); return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'; };
    const needsYouRows = (projects) => projects.filter((project) => !project.paused && project.project_now && project.project_now.needs_you);
    const renderSummary = (projects) => {
      const running = projects.filter((project) => (project.active || project.running) && !project.paused).length;
      const needing = new Set(needsYouRows(projects).map((project) => project.id));
      for (const project of projects) if ((project.waiting_sessions || []).length) needing.add(project.id);
      const broken = projects.filter((project) => !project.health.ok).length;
      const parts = [`${running} ${running === 1 ? 'project' : 'projects'} running`, needing.size ? `${needing.size} needs you` : 'nothing needs you'];
      if (broken) parts.push(`${broken} ${broken === 1 ? 'needs' : 'need'} repair`);
      q('#hero-sentence').textContent = `${greeting()}. ${projects.length ? parts.join(' · ') + (needing.size ? '.' : ' right now.') : 'Create a project or adopt an existing folder to begin.'}`;
    };
    const renderNeeds = (projects) => {
      const box = q('#needs-banner'); if (!box) return;
      const rows = needsYouRows(projects);
      if (!rows.length) { box.hidden = true; box.replaceChildren(); return; }
      const html = `<h2>${rows.length === 1 ? 'One thing needs you' : rows.length + ' things need you'}</h2>` + rows.map((project) => {
        const need = project.project_now.needs_you;
        const go = need.kind === 'ready' || need.kind === 'go_ahead' || need.kind === 'accept_retry' ? '#tasks' : '';
        const act = project.active && !project.paused ? 'view' : 'open';
        const label = need.kind === 'ready' ? 'Review and accept' : need.kind === 'go_ahead' ? 'Read and say Go ahead' : 'Open the project';
        return `<div class="need-row" data-need-project="${esc(project.id)}"><div><div class="need-title">${esc(project.name)}: ${esc(need.title)}</div>${need.detail ? `<div class="need-detail">${esc(need.detail)}</div>` : ''}<div class="need-action">What to do: ${esc(need.action)}</div></div>${project.starting ? '' : `<button type="button" class="button" data-act="${act}" data-id="${esc(project.id)}" data-go="${go}">${label}</button>`}</div>`;
      }).join('');
      if (box.dataset.html === html && !box.hidden) return;
      box.dataset.html = html; box.hidden = false; box.innerHTML = html;
    };
    const settingRoles = [
      {id: 'delivery', label: 'Builder', copy: 'Builds, designs, tests, and prepares your work.'},
      {id: 'reviewer', label: 'Independent reviewer', copy: 'Checks the finished work using a different AI company from the builder.'},
      {id: 'cto', label: 'CTO', copy: 'Keeps the work moving and checks it is ready for your test.'},
    ];
    let settingsCatalog = null;
    const settingValue = (role) => {
      const choice = q(`[data-setting-model-choice="${role}"]`).value;
      return {
        provider: q(`[data-setting-provider="${role}"]`).value,
        model: choice === '__custom__' ? q(`[data-setting-model="${role}"]`).value.trim() : choice,
        effort: q(`[data-setting-effort="${role}"]`).value,
      };
    };
    // Issue #92: each role's Mission Control colour, from the fixed list the server keeps; the role's default is marked.
    const colorOptions = (role) => {
      const chosen = settingsCatalog?.role_colors?.[role] || settingsCatalog?.role_color_defaults?.[role] || '';
      const fallback = settingsCatalog?.role_color_defaults?.[role] || '';
      return Object.entries(settingsCatalog?.role_color_choices || {}).map(([id, color]) => `<option value="${esc(id)}"${id === chosen ? ' selected' : ''}>${esc(color.label)}${id === fallback ? ' (default)' : ''}</option>`).join('');
    };
    const modelOptions = (provider, selected = '') => {
      const models = settingsCatalog?.provider_models?.[provider] || [];
      const current = models.includes(selected) ? selected : '__custom__';
      const describe = (model) => settingsCatalog?.provider_model_descriptions?.[provider]?.[model];
      return models.map((model) => `<option value="${esc(model)}"${current === model ? ' selected' : ''}>${esc(model)}${describe(model) ? ' — ' + esc(describe(model)) : ''}</option>`).join('')
        + `<option value="__custom__"${current === '__custom__' ? ' selected' : ''}>Custom model ID…</option>`;
    };
    const syncCustomModel = (role) => {
      const custom = q(`[data-setting-model-choice="${role}"]`).value === '__custom__';
      q(`[data-setting-custom="${role}"]`).hidden = !custom;
      if (!custom) q(`[data-setting-model="${role}"]`).value = '';
    };
    const effortOptions = (provider, selected = '') => Object.entries(settingsCatalog?.provider_efforts?.[provider] || {})
      .map(([value, label]) => `<option value="${esc(value)}"${value === selected ? ' selected' : ''}>${esc(label)}</option>`).join('');
    function renderOpenAI(value) {
      const state = value.openai || {};
      const badge = q('#openai-badge'), detail = q('#openai-detail'), result = q('#openai-result');
      const connected = Boolean(state.connected);
      badge.className = `badge ${connected ? 'running' : 'bad'}`;
      badge.textContent = connected ? 'Connected' : 'Not connected';
      detail.textContent = state.unusable
        ? 'The key on this computer cannot be used. Save it again below to replace it.'
        : (state.configured
            ? `Key ${state.masked}${state.source === 'environment' ? ' (from this computer’s environment)' : ''}${connected && state.verified_at ? ` · checked ${new Date(state.verified_at).toLocaleString()}` : ''}`
            : 'No key saved yet. Chat is switched off until you add one.');
      q('#openai-test').hidden = !state.configured;
      q('#openai-remove').hidden = !(state.source === 'manager_secret' || state.unusable);
      q('#openai-save').textContent = state.configured || state.unusable ? 'Replace and connect' : 'Save and connect';
      result.className = `connection-result ${connected ? 'ok' : (state.configured || state.unusable ? 'bad' : '')}`;
      result.textContent = connected
        ? state.message
        : (state.configured || state.unusable
            ? `${state.message} Chat stays switched off until this key connects.`
            : `Paste the key from your OpenAI account. It is checked against ${value.chat_model || 'the chat model'} before it is saved, and is stored on this computer only, readable by you alone.`);
    }
    function renderWarningEmail(value) {
      const state = value.warning_email || {};
      if (!q('#email-card')) return;
      const badge = q('#email-badge');
      badge.className = `badge ${state.on ? 'running' : 'idle'}`;
      badge.textContent = state.on ? 'On' : 'Off';
      q('#email-detail').textContent = state.on
        ? `Warnings go to ${state.to}.${state.password_saved ? ' A password is saved.' : ' No password is saved.'}`
        : 'No warning emails will be sent.';
      q('#email-to').value = state.to || '';
      q('#email-host').value = state.host || '';
      q('#email-port').value = state.port || 587;
      q('#email-user').value = state.user || '';
      q('#email-password').value = '';
      q('#email-password').placeholder = state.password_saved ? 'A password is saved. Leave empty to keep it.' : '';
    }
    async function emailAction(button, work) {
      const buttons = ['#email-save', '#email-test'].map(q), result = q('#email-result');
      buttons.forEach((item) => item.disabled = true);
      result.className = 'connection-result';
      result.textContent = button === 'test' ? 'Sending a test email…' : 'Saving…';
      try {
        await work(result);
      } catch (error) {
        result.className = 'connection-result bad';
        result.textContent = error.message;
      } finally {
        buttons.forEach((item) => item.disabled = false);
      }
    }
    async function openaiAction(button, work) {
      const buttons = ['#openai-save', '#openai-test', '#openai-remove'].map(q);
      const result = q('#openai-result');
      buttons.forEach((item) => item.disabled = true);
      result.className = 'connection-result';
      result.textContent = button === 'remove' ? 'Removing the key…' : 'Checking this key with OpenAI…';
      try {
        renderSettings(await work());
        if (button === 'remove') { status('OpenAI API key removed. Project chat is switched off.'); }
      } catch (error) {
        q('#openai-result').className = 'connection-result bad';
        q('#openai-result').textContent = error.message;
      } finally {
        ['#openai-save', '#openai-test', '#openai-remove'].forEach((selector) => q(selector).disabled = false);
      }
    }
    const plumbingWords = {
      hook_gate_timeout_seconds: ['Longest a safety-gate check may take', 's'],
      hook_gate_latency_budget_ms: ['Slowest a safety-gate check may be before it is reported', 'ms'],
      app_server_start_timeout_seconds: ['Longest to wait for the Codex helper to start', 's'],
      delivery_receipt_timeout_seconds: ['Longest to wait for an agent to confirm a message arrived', 's'],
      delivery_busy_wait_seconds: ['Longest a message may wait while an agent is busy', 's'],
      gemini_conversation_wait_seconds: ['Longest to wait for a Gemini conversation to start', 's'],
      review_input_max_files: ['Most changed files the reviewer reads in full', 'files'],
      review_input_max_bytes: ['Most change the reviewer reads in full', 'bytes'],
      review_input_measure_seconds: ['Longest spent measuring the size of a change', 's'],
      difficulty_note_max_chars: ['Longest note an agent can leave about what slowed it', 'characters'],
      contract_check_wait_seconds: ['Longest the reviewer’s early look at the requirements may take', 's'],
      project_brief_max_chars: ['Longest summary of the project a new task starts from', 'characters'],
      revert_proof_max_files: ['Most changed files put back one at a time at the final review', 'files'],
      revert_proof_budget_seconds: ['Longest spent putting changed files back', 's'],
      cto_heartbeat_seconds: ['How often the CTO checks in while a task is live', 's'],
      cto_no_progress_seconds: ['How long a task may go without progress before the CTO is woken', 's'],
      cost_collect_max_bytes: ['Most a single cost check reads', 'bytes'],
      cost_collect_seconds: ['Longest a single cost check takes', 's'],
    };
    // The plumbing limits and stage switches are not editable on this page (settings file only): show each value and its range, read-only.
    function renderPlumbing(value) {
      const view = value.plumbing_view || {};
      q('#plumbing-where').textContent = view.file
        ? `These limits are read-only here. To change one, edit the settings file on this computer (${view.file}) while the app is closed.`
        : 'These limits are read-only here.';
      const limits = (view.limits || []).map((item) => {
        const words = plumbingWords[item.name] || [item.name, ''];
        return `<tr><td>${esc(words[0])}</td><td data-plumbing-value="${esc(item.name)}">${esc(item.value)} ${esc(words[1])}</td><td>${esc(item.low)} to ${esc(item.high)} ${esc(words[1])} (standard ${esc(item.default)})</td></tr>`;
      }).join('');
      const stages = (view.stages || []).map((item) => `<tr><td>${esc(item.label)}</td><td>${item.enabled ? 'On' : 'Off'}</td><td>${esc(item.reason || '')}</td></tr>`).join('');
      q('#plumbing-view').innerHTML = `<table class="plumbing-table" aria-label="Limits"><thead><tr><th scope="col">Limit</th><th scope="col">Now</th><th scope="col">Allowed</th></tr></thead><tbody>${limits}</tbody></table>`
        + (stages ? `<table class="plumbing-table" aria-label="Plumbing stages"><thead><tr><th scope="col">Plumbing stage</th><th scope="col">Now</th><th scope="col">Note</th></tr></thead><tbody>${stages}</tbody></table>` : '');
    }
    function renderSettings(value) {
      settingsCatalog = value;
      renderOpenAI(value);
      renderWarningEmail(value);
      const providers = Object.entries(value.providers || {});
      q('#settings-error').textContent = value.error || '';
      const noticeBox = q('#settings-notices');
      noticeBox.textContent = (value.notices || []).join(' ');
      noticeBox.hidden = !(value.notices || []).length;
      const beat = Number(value.plumbing?.cto_heartbeat_seconds || 0);
      q('#cto-heartbeat-line').textContent = beat ? `The CTO wakes only for judgment calls and for a task with no progress, plus a check-in every ${beat >= 7200 ? Math.round(beat / 3600) + ' hours' : beat >= 120 ? Math.round(beat / 60) + ' min' : beat + ' s'} while a task is live.` : '';
      renderPlumbing(value);
      q('#settings-fields').innerHTML = settingRoles.map((role) => {
        const selected = value.agent_settings?.[role.id] || {};
        const result = value.connectivity?.[selected.provider];
        // A stored test is history, not a promise: show when and with what it was made, and say so when this
        // role now uses another model or effort, or the CLI has changed since.
        // A result without the model/effort it was made with (an older build's) is unverified history, not a match.
        // Claude and Codex records carry the CLI identity but not a pair: for them the CLI comparison below decides.
        const hasPair = !!(result && (result.effective_model || result.model) && (result.effective_effort || result.effort));
        const hasCli = !!(result && (result.cli_version || result.cli_path));
        const sameSetting = !result || (hasPair
          ? (result.effective_model || result.model) === selected.model && (result.effective_effort || result.effort) === selected.effort
          : hasCli);
        const availability = value.provider_availability?.[selected.provider] || {};
        // Versions only: the same CLI can be spelled by two paths (/tmp and /private/tmp), a version change is what matters.
        const cliChanged = !!result && !!(result.cli_version && availability.version) && String(availability.version) !== String(result.cli_version);
        const legacyClaude = !!result && selected.provider === 'claude' && result.method !== 'agent-token';
        const stale = !!result && (!sameSetting || cliChanged || legacyClaude);
        const resultClass = result && !stale ? (result.ok ? 'ok' : 'bad') : '';
        const when = result?.tested_at ? ` (tested ${String(result.tested_at).slice(0, 16).replace('T', ' ')} with ${result.effective_model || result.model || 'its default'}${result.cli_version ? `, CLI ${result.cli_version}` : ''})` : '';
        const resultText = !result ? 'Not tested yet. The test makes a real request to the provider (Gemini uses a little of your plan quota) from inside the agents\' sandbox.'
          : stale ? `The last test was made ${legacyClaude && sameSetting && !cliChanged ? 'with an older check that did not use the agent Claude sign-in' : `with another ${!sameSetting ? 'model or effort' : 'CLI version'}`}${when}. Press Test to check this setting.`
          : `${result.message || ''}${when}`;
        return `<section class="settings-card" data-settings-role="${role.id}">
          <div><h2>${esc(role.label)}</h2><p class="settings-card-copy">${esc(role.copy)}</p></div>
          <div class="field"><label for="provider-${role.id}">AI company</label><select id="provider-${role.id}" data-setting-provider="${role.id}">${providers.map(([id, provider]) => { const availability = value.provider_availability?.[id] || {available: true}; return `<option value="${esc(id)}"${id === selected.provider ? ' selected' : ''}${availability.available || id === selected.provider ? '' : ' disabled'}>${esc(availability.available ? provider.label : availability.reason)}</option>`; }).join('')}</select></div>
          <div class="field"><label for="model-${role.id}">Model</label><select id="model-${role.id}" data-setting-model-choice="${role.id}">${modelOptions(selected.provider, selected.model)}</select></div>
          <div class="field" data-setting-custom="${role.id}"${(value.provider_models?.[selected.provider] || []).includes(selected.model) ? ' hidden' : ''}><label for="custom-model-${role.id}">Custom model ID</label><input id="custom-model-${role.id}" data-setting-model="${role.id}" value="${(value.provider_models?.[selected.provider] || []).includes(selected.model) ? '' : esc(selected.model || '')}" autocomplete="off" placeholder="Provider model ID"></div>
          <div class="field"><label for="effort-${role.id}">Effort</label><select id="effort-${role.id}" data-setting-effort="${role.id}">${effortOptions(selected.provider, selected.effort)}</select></div>
          <div class="field"><label for="color-${role.id}"><i class="role-color-swatch" data-setting-color-swatch="${role.id}" aria-hidden="true"></i>Color (its CLI window and Mission Control)</label><select id="color-${role.id}" data-setting-color="${role.id}">${colorOptions(role.id)}</select></div>
          <button class="button secondary" type="button" data-settings-test="${role.id}">Test ${esc(value.providers?.[selected.provider]?.short || 'the')} connection</button>
          <div class="connection-result ${resultClass}" data-settings-result="${role.id}" role="status" aria-live="polite">${esc(resultText)}</div>
          <p class="settings-card-copy settings-switch" data-settings-switch="${role.id}" role="status" hidden></p>
        </section>`;
      }).join('');
      // "If repairs keep failing, retry once with": one choice per vendor, saved with the rest; the harness reads it silently when it is needed.
      q('#recovery-fields').innerHTML = `<section class="settings-card" data-recovery-card>
          <div><h2>If repairs keep failing</h2><p class="settings-card-copy">When the same part of your project fails its independent check three times, the harness tries once more with a fresh Delivery agent on the model chosen here. If that also fails, it stops working on that part and tells you plainly; it never asks you at that moment. Leave a vendor on its default to use the strongest model in its list.</p>
          <p class="settings-card-copy">When a review cannot be completed (the Reviewer says a part could not be tested), the harness starts one fresh Reviewer on the model chosen below, from the other AI company than the one writing the work. If that also cannot complete it, that part is reported as not finished and nothing from it is released.</p></div>
          ${[['recovery', 'If repairs keep failing, retry once with', 'recovery_models'], ['reviewer-retry', "If the review can't be completed, retry once with", 'reviewer_retry_models']].map(([kind, words, field]) => providers.map(([id, provider]) => { const models = value.provider_models?.[id] || []; const chosen = value[field]?.[id] || ''; const fallback = value.recovery_defaults?.[id] || ''; const known = !chosen || models.includes(chosen);
            return `<div class="field"><label for="${kind}-${esc(id)}">${esc(words)} (${esc(provider.short || provider.label)})</label><select id="${kind}-${esc(id)}" data-${kind}-model="${esc(id)}"><option value=""${chosen ? '' : ' selected'}>Default: ${esc(fallback)}</option>${known ? '' : `<option value="${esc(chosen)}" selected>${esc(chosen)}</option>`}${models.map((model) => `<option value="${esc(model)}"${model === chosen ? ' selected' : ''}>${esc(model)}</option>`).join('')}</select></div>`; }).join('')).join('')}
        </section>
        <section class="settings-card" data-app-test-card>
          <div><h2>Model for testing apps</h2><p class="settings-card-copy">When your app uses an AI tool, NoMoreHappyPath runs it for real before each review and before release. Those test runs use the model chosen here, so they cost little. Your app's own code is never changed for testing.</p></div>
          ${providers.map(([id, provider]) => { const models = value.provider_models?.[id] || []; const chosen = value.app_test_models?.[id] || value.app_test_defaults?.[id] || ''; const known = !chosen || models.includes(chosen);
            return `<div class="field"><label for="app-test-${esc(id)}">Model for testing apps (${esc(provider.short || provider.label)})</label><select id="app-test-${esc(id)}" data-app-test-model="${esc(id)}">${known ? '' : `<option value="${esc(chosen)}" selected>${esc(chosen)}</option>`}${models.map((model) => `<option value="${esc(model)}"${model === chosen ? ' selected' : ''}>${esc(model)}</option>`).join('')}</select></div>`; }).join('')}
        </section>`;
      const markRetest = (role) => {
        const box = q(`[data-settings-result="${role}"]`);
        box.className = 'connection-result';
        box.textContent = 'Settings changed. Press Test to check this setting.';
      };
      document.querySelectorAll('[data-setting-model-choice]').forEach((select) => select.onchange = () => { syncCustomModel(select.dataset.settingModelChoice); markRetest(select.dataset.settingModelChoice); });
      document.querySelectorAll('[data-setting-effort]').forEach((select) => select.addEventListener('change', () => markRetest(select.dataset.settingEffort)));
      // Issue #92: the colour is display only, so changing it never asks for a new connection test.
      document.querySelectorAll('[data-setting-color]').forEach((select) => { const paint = () => { q(`[data-setting-color-swatch="${select.dataset.settingColor}"]`).style.background = settingsCatalog.role_color_choices?.[select.value]?.hex || 'transparent'; }; select.onchange = paint; paint(); });
      document.querySelectorAll('[data-setting-custom] input').forEach((input) => input.addEventListener('input', () => markRetest(input.closest('[data-setting-custom]').dataset.settingCustom)));
      // Delivery and Reviewer must be different AI companies. Picking the other one's company moves the other one aside
      // at once (to the company this role just left when possible) and says so, so a refused Save never surprises.
      const roleLabels = {delivery: 'Builder', reviewer: 'Independent reviewer'};
      const applyProvider = (role, provider) => {
        const models = settingsCatalog.provider_models?.[provider] || [];
        q(`[data-setting-model-choice="${role}"]`).innerHTML = modelOptions(provider, models[0] || '');
        syncCustomModel(role);
        q(`[data-setting-effort="${role}"]`).innerHTML = effortOptions(provider);
        q(`[data-settings-test="${role}"]`).textContent = `Test ${settingsCatalog.providers?.[provider]?.short || 'the'} connection`;
        const result = q(`[data-settings-result="${role}"]`);
        result.className = 'connection-result';
        result.textContent = 'Settings changed. Test this provider before saving if you want to verify local access.';
        const note = q(`[data-settings-switch="${role}"]`);
        if (note) note.hidden = true;
      };
      document.querySelectorAll('[data-setting-provider]').forEach((select) => {
        select.dataset.previous = select.value;
        select.onchange = () => {
          const role = select.dataset.settingProvider;
          const previous = select.dataset.previous;
          select.dataset.previous = select.value;
          applyProvider(role, select.value);
          const other = {delivery: 'reviewer', reviewer: 'delivery'}[role];
          const otherSelect = other && q(`[data-setting-provider="${other}"]`);
          if (!otherSelect || otherSelect.value !== select.value) return;
          const usable = [...otherSelect.options].filter((option) => !option.disabled && option.value !== select.value).map((option) => option.value);
          const target = usable.includes(previous) ? previous : usable[0];
          if (!target) return;
          otherSelect.value = target;
          otherSelect.dataset.previous = target;
          applyProvider(other, target);
          const note = q(`[data-settings-switch="${other}"]`);
          note.textContent = `${roleLabels[other]} switched to ${settingsCatalog.providers?.[target]?.short || settingsCatalog.providers?.[target]?.label || target}, so your work is always checked by a different AI company. Save to keep it.`;
          note.hidden = false;
        };
      });
      document.querySelectorAll('[data-settings-test]').forEach((button) => button.onclick = async () => {
        const role = button.dataset.settingsTest;
        const result = q(`[data-settings-result="${role}"]`);
        button.disabled = true;
        result.className = 'connection-result';
        result.textContent = 'Checking the selected AI service…';
        const sent = JSON.stringify(settingValue(role));
        try {
          const tested = await api('/api/settings/connect', {method: 'POST', headers: {'Content-Type':'application/json'}, body: sent});
          if (JSON.stringify(settingValue(role)) !== sent) {
            result.className = 'connection-result';
            result.textContent = 'You changed this setting while the test ran, so its result is not shown. Press Test again.';
          } else {
            result.className = 'connection-result ok';
            result.textContent = tested.message;
            if (tested.effective_model) {
              const choice = q(`[data-setting-model-choice="${role}"]`);
              if ([...choice.options].some((option) => option.value === tested.effective_model)) choice.value = tested.effective_model;
              else { choice.value = '__custom__'; const custom = q(`[data-setting-custom="${role}"] input`); if (custom) custom.value = tested.effective_model; syncCustomModel(role); }
            }
          }
        } catch (error) {
          result.className = 'connection-result bad';
          result.textContent = error.message;
        } finally {
          button.disabled = false;
        }
      });
    }
    async function loadSettings() {
      try { renderSettings(await api('/api/settings')); }
      catch (error) { q('#settings-error').textContent = `Could not load settings: ${error.message}`; }
    }
    q('#settings-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const save = q('#settings-save');
      const agentSettings = Object.fromEntries(settingRoles.map((role) => [role.id, settingValue(role.id)]));
      q('#settings-error').textContent = '';
      save.disabled = true;
      try {
        renderSettings(await api('/api/settings', {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({agent_settings: agentSettings, recovery_models: Object.fromEntries([...document.querySelectorAll('[data-recovery-model]')].map((select) => [select.dataset.recoveryModel, select.value])), reviewer_retry_models: Object.fromEntries([...document.querySelectorAll('[data-reviewer-retry-model]')].map((select) => [select.dataset.reviewerRetryModel, select.value])), app_test_models: Object.fromEntries([...document.querySelectorAll('[data-app-test-model]')].map((select) => [select.dataset.appTestModel, select.value])), role_colors: Object.fromEntries([...document.querySelectorAll('[data-setting-color]')].map((select) => [select.dataset.settingColor, select.value]))})}));
        status('Global agent settings saved. They will apply to new sessions in every project.');
      } catch (error) {
        const plain = /different providers/.test(error.message) ? 'The builder and the independent reviewer must be different AI companies. Change one of them, then press Save again.' : error.message;
        q('#settings-error').textContent = `Not saved. ${plain}`;
        status(`Agent settings were not saved. ${plain}`, 'error');
      } finally {
        save.disabled = false;
      }
    });
    if (q('#openai-card')) {
      q('#openai-save').onclick = () => openaiAction('save', async () => {
        const input = q('#openai-key'), key = input.value.trim();
        if (!key) throw Error('Paste your OpenAI API key first.');
        const updated = await api('/api/settings/openai-key', {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({key})});
        input.value = '';
        status('OpenAI API key saved and connected. Project chat is available.');
        return updated;
      });
      q('#openai-test').onclick = () => openaiAction('test', () => api('/api/settings/openai-key/test', {method: 'POST', headers: {'Content-Type':'application/json'}, body: '{}'}));
      q('#openai-remove').onclick = () => openaiAction('remove', () => api('/api/settings/openai-key', {method: 'DELETE'}));
    }
    if (q('#email-card')) {
      q('#email-save').onclick = () => emailAction('save', async (result) => {
        const fields = {to: q('#email-to').value, host: q('#email-host').value, port: q('#email-port').value, user: q('#email-user').value, password: q('#email-password').value};
        renderSettings(await api('/api/settings/warning-email', {method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(fields)}));
        result.className = 'connection-result ok';
        result.textContent = fields.to.trim() || fields.host.trim() ? 'Saved. Use Send a test email to check that it reaches you.' : 'Saved. Warning emails are off.';
      });
      q('#email-test').onclick = () => emailAction('test', async (result) => {
        const outcome = await api('/api/settings/warning-email/test', {method: 'POST', headers: {'Content-Type':'application/json'}, body: '{}'});
        result.className = `connection-result ${outcome.sent ? 'ok' : 'bad'}`;
        result.textContent = outcome.sent ? 'Test email sent. Check your inbox (and your spam folder).' : `Not sent. ${outcome.error}`;
      });
    }
    async function loadVersion() {
      try {
        const version = (await api('/api/version')).version;
        q('#app-version').textContent = version;
        q('#update-installed').textContent = version;
      } catch (error) { q('#app-version').textContent = 'version'; }
    }
    loadVersion();
    let pendingUpdate = null;
    async function runUpdateCheck() {
      const status = q('#update-status'), apply = q('#update-apply'), notes = q('#update-notes'), consent = q('#update-consent');
      status.textContent = 'Checking this installation\u2019s origin\u2026';
      apply.hidden = true; notes.hidden = true; consent.hidden = true; pendingUpdate = null;
      try {
        const result = await api('/api/update/check', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
        status.textContent = result.message;
        if (result.update_available) {
          pendingUpdate = result;
          notes.href = result.release_notes_url; notes.hidden = false;
          const anyOpen = [...projectsById.values()].some((project) => project.active && !project.paused);
          if (anyOpen) status.textContent = result.message + ' Close or pause your open project to apply it.';
          else { apply.hidden = false; consent.hidden = false; }
        }
      } catch (error) { status.textContent = error.message; }
    }
    q('#update-open').onclick = () => { q('#update-dialog').showModal(); runUpdateCheck(); };
    q('#update-close').onclick = () => q('#update-dialog').close();
    q('#update-check').onclick = runUpdateCheck;
    q('#update-apply').onclick = async () => {
      if (!pendingUpdate) return;
      const status = q('#update-status');
      q('#update-apply').disabled = true;
      status.textContent = 'Updating and restarting\u2026 this page reloads when the app is back.';
      try {
        await api('/api/update/apply', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({version: pendingUpdate.latest, commit: pendingUpdate.latest_commit})});
        const poll = setInterval(async () => {
          try { await api('/api/version'); clearInterval(poll); window.location.reload(); } catch (error) {}
        }, 1500);
      } catch (error) { status.textContent = error.message; q('#update-apply').disabled = false; }
    };
    let projectsById = new Map();
    const openAdvanced = new Set();
    let lastProjectsHtml = '';
    document.addEventListener('toggle', (event) => { const node = event.target; if (node && node.dataset && node.dataset.adv) { if (node.open) openAdvanced.add(node.dataset.adv); else openAdvanced.delete(node.dataset.adv); } }, true);
    let pendingMachineProject = new URLSearchParams(window.location.search).get('machine') || '';
    const loadedPageVersion = '__PAGE_VERSION__';
    async function refresh() {
      try {
        const value = await api('/api/projects');
        if (value.page_version && value.page_version !== loadedPageVersion) { window.location.reload(); return; }
        projectsById = new Map(value.projects.map((project) => [project.id, project]));
        if (pendingMachineProject && projectsById.has(pendingMachineProject)) {
          // arriving from the project's board card ("Connect the test machine"): open the form for that project once
          const wanted = projectsById.get(pendingMachineProject); pendingMachineProject = '';
          setTimeout(() => openMachine(wanted), 0);
        }
        if (machineDialog.open && machineProject && !q('#machine-connect').disabled) {   // the open window follows the machine: an install that finishes, a pause that asks again
          machinePost('status').then((fresh) => { if (machineDialog.open) { machineProject.test_machine = fresh; renderMachineDialog(fresh); } }).catch(() => {});
        }
        const container = q('#projects');
        container.setAttribute('aria-busy', 'false');
        const html = value.projects.length
          ? value.projects.map(row).join('')
          : '<div class="empty"><strong>No projects yet</strong>Create a new project or adopt an existing folder to get started.</div>';
        // The page is rewritten only when something changed, and then the owner's place is put back: scroll, which Advanced menus
        // are open, and the keyboard focus (a button by its project and action, a menu summary by its project).
        if (lastProjectsHtml !== html) {
          const scroll = container.scrollTop;
          const active = document.activeElement;
          const focusKey = active && container.contains(active) ? (active.dataset.act ? `act:${active.dataset.act}:${active.dataset.id}:${active.dataset.go || ''}` : active.tagName === 'SUMMARY' && active.parentElement.dataset.adv ? `adv:${active.parentElement.dataset.adv}` : '') : '';
          lastProjectsHtml = html;
          container.innerHTML = html;
          container.querySelectorAll('details[data-adv]').forEach((node) => { if (openAdvanced.has(node.dataset.adv)) node.open = true; });
          container.scrollTop = scroll;
          if (focusKey) {
            const again = focusKey.startsWith('adv:')
              ? container.querySelector(`details[data-adv="${CSS.escape(focusKey.slice(4))}"] > summary`)
              : [...container.querySelectorAll('button[data-act]')].find((node) => `act:${node.dataset.act}:${node.dataset.id}:${node.dataset.go || ''}` === focusKey);
            if (again) again.focus({preventScroll: true});
          }
        }
        renderSummary(value.projects);
        renderNeeds(value.projects);
        renderWaiting(value.projects);
        renderLimitNotice(value.projects);
        if (typeof value.native_folder_picker === 'boolean') {
          nativeFolderPicker = value.native_folder_picker;
          applyFolderPickerMode();
        }
      } catch (error) {
        lastProjectsHtml = '';
        q('#projects').innerHTML = '<div class="empty"><strong>Projects could not be loaded</strong>The manager will keep trying. Check the connection and try again.</div>';
        status(`Could not load projects: ${error.message}`, 'error');
      }
    }

    async function showPage(requestedPage, updateUrl = false) {
      const page = ['projects', 'costs', 'settings', 'help', 'legal'].includes(requestedPage) ? requestedPage : 'projects';
      document.querySelectorAll('button[data-page]').forEach((button) => {
        if (button.dataset.page === page) button.setAttribute('aria-current', 'page');
        else button.removeAttribute('aria-current');
      });
      q('#projects-page').hidden = page !== 'projects';
      q('#costs-page').hidden = page !== 'costs';
      q('#settings-page').hidden = page !== 'settings';
      q('#help-page').hidden = page !== 'help';
      q('#legal-page').hidden = page !== 'legal';
      if (updateUrl) {
        const target = page === 'projects' ? window.location.pathname : `${window.location.pathname}?page=${page}`;
        window.history.replaceState({page}, '', target);
      }
      if (page === 'settings') await loadSettings();
      if (page === 'costs') await loadCosts();
    }

    let costsShown = '';
    function costCell(text, extra = '') {
      return `<td class="${extra}${text === 'not measured' ? ' unmeasured' : ''}">${esc(text)}</td>`;
    }
    function costRows(project) {
      const notes = (items) => (items || []).map((note) => `<span class="cost-sub">${esc(note)}</span>`).join('');
      if (!project.available) {
        return `<tr class="cost-project" data-cost-project="${esc(project.id)}"><th scope="row">${esc(project.name)}<span class="cost-sub">Nothing counted yet for this project.</span></th>${costCell('not measured')}${costCell('not measured')}${costCell('not measured')}${costCell('not measured', 'cost-total')}<td></td></tr>`;
      }
      const head = `<tr class="cost-project" data-cost-project="${esc(project.id)}"><th scope="row">${esc(project.name)}<span class="cost-sub" data-cost-line>${esc(project.line)}</span>${notes(project.notes)}</th>`
        + `${costCell(project.builder)}${costCell(project.reviewer)}${costCell(project.cto)}${costCell(project.total, 'cost-total')}<td></td></tr>`;
      return head + (project.tasks || []).map((item) => `<tr class="cost-task" data-cost-task="${esc(item.task)}"><th scope="row">${esc(item.task)}${notes(item.notes)}</th>`
        + `${costCell(item.builder)}${costCell(item.reviewer)}<td><span aria-label="The CTO works for the whole project">on the project row</span></td>${costCell(item.total, 'cost-total')}<td>${esc(item.window || '–')}</td></tr>`).join('');
    }
    async function loadCosts() {
      const target = q('#costs-list');
      try {
        const value = await (await fetch('/api/costs')).json();
        const projects = value.projects || [];
        const tiles = value.tiles || {};
        const tile = (label, item) => item ? `<div class="cost-tile" data-cost-tile="${esc(label)}"><div class="cost-tile-label">${esc(label)}</div><div class="cost-tile-value${item.value === 'not measured yet' ? ' unmeasured' : ''}">${esc(item.value)}</div><div class="cost-tile-note">${esc(item.note || '')}</div></div>` : '';
        const tilesHtml = projects.length ? tile('This week', tiles.week) + tile('Average per task', tiles.average) + tile('Split', tiles.split) : '';
        const tableHtml = projects.length
          ? `<div class="cost-box" tabindex="0" role="region" aria-label="Costs per project and task"><table class="cost-table"><thead><tr><th scope="col">Project / task</th><th scope="col">Builder</th><th scope="col">Reviewer</th><th scope="col">CTO</th><th scope="col">Total</th><th scope="col">Codex window</th></tr></thead><tbody>${projects.map(costRows).join('')}</tbody></table></div>`
          : '<div class="empty">No projects yet.</div>';
        const foot = value.prices ? `${value.prices} Gemini sessions show as "not measured yet".` : '';
        const html = tilesHtml + '|' + tableHtml + '|' + foot;
        if (html !== costsShown) {   // an unchanged answer leaves the page (scroll, focus, the table's own scroll) untouched
          costsShown = html;
          q('#costs-tiles').innerHTML = tilesHtml;
          target.innerHTML = tableHtml;
          q('#costs-foot').textContent = foot;
        }
      } catch (error) {
        if (!costsShown) target.innerHTML = '<div class="empty"><strong>Costs could not be loaded</strong>Try again in a moment.</div>';   // a refresh that fails keeps what is already shown
      }
    }

    document.addEventListener('click', async (event) => {
      const helpLink = event.target.closest('a[data-help-link]');
      if (helpLink) {
        event.preventDefault();
        if (machineDialog.open) machineDialog.close();
        await showPage('help', true);
        const target = q('#help-windows-vm');
        if (target) target.scrollIntoView({block: 'start'});
        return;
      }
      const nav = event.target.closest('button[data-page]');
      if (nav) {
        await showPage(nav.dataset.page, true);
        return;
      }
      const button = event.target.closest('button[data-act]');
      if (!button) return;
      const id = button.dataset.id;
      try {
        button.disabled = true;
        if (button.dataset.act === 'open') {
          status('Opening the project and restoring its saved board…');
          const value = await postAction(`/api/projects/${id}/open`);
          status('Project ready. Opening Mission Control…');
          setTimeout(() => { window.location = value.board_url + (button.dataset.go || ''); }, 800);
        }
        if (button.dataset.act === 'view') {
          const boardUrl = projectsById.get(id)?.board_url;
          if (!boardUrl) throw new Error('The open project does not have a verified Mission Control route.');
          window.location = boardUrl + (button.dataset.go || '');
        }
        if (button.dataset.act === 'resume') {
          status('Resuming from the exact saved gate…');
          const value = await postAction(`/api/projects/${id}/resume`);
          status('Project resumed. Opening Mission Control…');
          setTimeout(() => { window.location = value.board_url + (button.dataset.go || ''); }, 800);
        }
        if (button.dataset.act === 'pause') {
          status('Pausing agents after their in-flight board writes finish…');
          await postAction(`/api/projects/${id}/pause`);
          status('Project paused safely. Saved work is now read-only.');
          await refresh();
        }
        if (button.dataset.act === 'repair') {
          openRepair(projectsById.get(id));
        }
        if (button.dataset.act === 'machine') {
          openMachine(projectsById.get(id));
        }
        if (button.dataset.act === 'remove') {
          openRemove(projectsById.get(id));
        }
      } catch (error) {
        status(error.message, 'error');
      } finally {
        button.disabled = false;
      }
    });

    const createDialog = q('#create-dialog');
    const repairDialog = q('#repair-dialog');
    const removeDialog = q('#remove-dialog');
    let adopting = false;
    let createFolder = '';
    let repairProject = null;
    let repairFolder = '';
    let removeProject = null;

    const folderName = (name) => String(name).trim().replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^[-._]+|[-._]+$/g, '').toLowerCase();
    const setPath = (selector, value) => {
      const output = q(selector);
      output.textContent = value || 'No folder selected';
      output.classList.toggle('empty', !value);
      output.title = value || '';
    };
    const updateFolderPreview = () => {
      const preview = q('#project-folder-preview');
      if (adopting || !createFolder || !folderName(q('#project-name').value)) {
        preview.hidden = true;
        preview.textContent = '';
        return;
      }
      preview.hidden = false;
      preview.textContent = `New project folder: ${createFolder.replace(/\/$/, '')}/${folderName(q('#project-name').value)}`;
    };
    let nativeFolderPicker = true;
    const FOLDER_PROMPTS = {
      'new-parent': 'Choose where the new project folder will be created',
      'adopt-project': 'Choose the existing project folder to adopt',
      'repair-project': "Choose the project's current folder",
    };
    const fb = q('#folder-browser');
    let fbPurpose = '', fbCurrent = '', fbParent = '', fbSelected = '', fbRequest = 0, fbResolve = null, fbPlaces = null, fbHome = '';
    const fbPost = (url, data) => api(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
    const fbFinish = (path) => { const done = fbResolve; fbResolve = null; if (done) done(path); };
    function fbRenderPlaces() {
      const box = q('#folder-browser-places');
      box.replaceChildren();
      const title = document.createElement('div');
      title.className = 'fb-places-title';
      title.textContent = 'Places';
      box.append(title);
      // The place that contains the current folder most closely is the current one.
      let best = null;
      fbPlaces.forEach(place => {
        const inside = fbCurrent === place.path || fbCurrent.startsWith(place.path.replace(/\/$/, '') + '/');
        if (inside && (!best || place.path.length > best.path.length)) best = place;
      });
      fbPlaces.forEach(place => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'fb-place';
        button.textContent = place.kind === 'drive' ? '\u{1F4BF} ' + place.name : place.name;
        button.title = place.path;
        if (place === best) button.setAttribute('aria-current', 'true');
        button.onclick = () => fbLoad(place.path);
        box.append(button);
      });
    }
    function fbSelect(path) {
      fbSelected = path;
      q('#folder-browser-list').querySelectorAll('.fb-item').forEach(item => {
        const on = item.dataset.path === path;
        item.setAttribute('aria-selected', on ? 'true' : 'false');
        if (on) item.scrollIntoView({block: 'nearest'});
      });
    }
    const fbVisible = (folders) => folders.filter(folder => !folder.name.startsWith('.'));
    function fbRenderFolders(folders) {
      const list = q('#folder-browser-list');
      list.querySelectorAll('.fb-item').forEach(node => node.remove());
      folders.forEach(folder => {
        const item = document.createElement('div');
        item.className = 'fb-item';
        item.setAttribute('role', 'option');
        item.setAttribute('aria-selected', 'false');
        item.dataset.path = folder.path;
        item.textContent = '\u{1F4C1} ' + folder.name;
        item.onclick = () => { fbSelect(folder.path); list.focus(); };
        item.ondblclick = () => fbLoad(folder.path);
        list.append(item);
      });
    }
    async function fbLoad(path, keepOnError) {
      const request = ++fbRequest;
      q('#folder-browser-error').textContent = '';
      q('#folder-browser-status').textContent = 'Loading folders…';
      try {
        const value = await fbPost('/api/folders/list', {path});
        if (request !== fbRequest || !fb.open) return false;
        fbCurrent = value.path;
        fbParent = value.parent;
        fbSelected = '';
        q('#folder-browser-path').value = value.path;
        q('#folder-browser-up').disabled = value.parent === value.path;
        const shown = fbVisible(value.folders);
        fbRenderFolders(shown);
        fbRenderPlaces();
        q('#folder-browser-status').textContent = shown.length
          ? shown.length + (shown.length === 1 ? ' folder' : ' folders')
          : 'No folders in here. Choose selects this folder.';
        return true;
      } catch (problem) {
        if (request !== fbRequest || !fb.open) return false;
        q('#folder-browser-status').textContent = '';
        q('#folder-browser-error').textContent = problem.message;
        if (!keepOnError) q('#folder-browser-path').value = path;
        return false;
      }
    }
    function fbCloseNewRow() { const row = q('#folder-browser-newrow'); if (row) row.remove(); }
    function fbOpenNewRow() {
      if (q('#folder-browser-newrow') || !fbCurrent) { const input = q('#folder-browser-newname'); if (input) input.focus(); return; }
      const row = document.createElement('div');
      row.className = 'fb-newrow';
      row.id = 'folder-browser-newrow';
      const input = document.createElement('input');
      input.type = 'text'; input.id = 'folder-browser-newname'; input.placeholder = 'Name of the new folder';
      input.setAttribute('aria-label', 'Name of the new folder'); input.autocomplete = 'off';
      const create = document.createElement('button');
      create.type = 'button'; create.className = 'button'; create.textContent = 'Create'; create.id = 'folder-browser-create';
      const cancel = document.createElement('button');
      cancel.type = 'button'; cancel.className = 'button secondary'; cancel.textContent = 'Cancel'; cancel.onclick = fbCloseNewRow;
      const submit = async () => {
        q('#folder-browser-error').textContent = '';
        try {
          const value = await fbPost('/api/folders/create', {path: fbCurrent, name: input.value});
          fbCloseNewRow();
          fbCurrent = value.path; fbParent = value.parent;
          fbRenderFolders(fbVisible(value.folders));
          fbSelect(value.created);
          q('#folder-browser-status').textContent = 'Created ' + value.created.split('/').pop();
        } catch (problem) {
          q('#folder-browser-error').textContent = problem.message;
          input.focus();
        }
      };
      create.onclick = submit;
      input.onkeydown = (event) => {
        if (event.key === 'Enter') { event.preventDefault(); event.stopPropagation(); submit(); }
        if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); fbCloseNewRow(); q('#folder-browser-list').focus(); }
      };
      row.append(input, create, cancel);
      q('#folder-browser-list').prepend(row);
      input.focus();
    }
    async function fbChoose() {
      // What Choose takes is what the dialog shows: the highlighted folder, else the path in the path bar
      // (the loaded folder, or a path typed there that could not be opened - which the server then refuses
      // in words and the dialog stays open, instead of quietly taking the previous folder).
      const target = fbSelected || q('#folder-browser-path').value.trim() || fbCurrent;
      if (!target) return;
      q('#folder-browser-error').textContent = '';
      try {
        // The same server-side checks as every other way of choosing a folder.
        const value = await fbPost('/api/folders/browse', {purpose: fbPurpose, path: target});
        const path = value.path || '';
        fbResolve && fb.close();
        fbFinish(path);
      } catch (problem) {
        q('#folder-browser-error').textContent = problem.message;
      }
    }
    q('#folder-browser-up').onclick = () => fbLoad(fbParent);
    q('#folder-browser-new').onclick = fbOpenNewRow;
    q('#folder-browser-cancel').onclick = () => fb.close();
    q('#folder-browser-select').onclick = fbChoose;
    fb.addEventListener('close', () => { fbCloseNewRow(); fbFinish(''); });
    q('#folder-browser-path').oninput = () => fbSelect('');   // typing a path replaces any highlighted folder
    q('#folder-browser-path').onkeydown = (event) => {
      if (event.key === 'Enter') { event.preventDefault(); fbLoad(q('#folder-browser-path').value.trim(), true); }
    };
    q('#folder-browser-list').onkeydown = (event) => {
      if (event.target !== event.currentTarget && !event.target.classList.contains('fb-item')) return;   // the New Folder box has its own keys
      const items = Array.from(q('#folder-browser-list').querySelectorAll('.fb-item'));
      const at = items.findIndex(item => item.dataset.path === fbSelected);
      const move = (index) => { if (items.length) fbSelect(items[Math.max(0, Math.min(items.length - 1, index))].dataset.path); };
      if (event.key === 'ArrowDown') { event.preventDefault(); move(at < 0 ? 0 : at + 1); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); move(at < 0 ? items.length - 1 : at - 1); }
      else if (event.key === 'Home') { event.preventDefault(); move(0); }
      else if (event.key === 'End') { event.preventDefault(); move(items.length - 1); }
      else if (event.key === 'Enter') { event.preventDefault(); if (fbSelected) fbLoad(fbSelected); else fbChoose(); }
      else if (event.key === 'Backspace' && fbParent && fbParent !== fbCurrent) { event.preventDefault(); fbLoad(fbParent); }
    };
    async function openFolderDialog(purpose, start) {
      fbPurpose = purpose;
      q('#folder-browser-prompt').textContent = FOLDER_PROMPTS[purpose] || 'Choose a folder';
      q('#folder-browser-error').textContent = '';
      q('#folder-browser-status').textContent = 'Loading folders…';
      q('#folder-browser-list').querySelectorAll('.fb-item').forEach(node => node.remove());
      fbCloseNewRow();
      const answer = new Promise(resolve => { fbResolve = resolve; });
      fb.showModal();
      try {
        fbPlaces = (await fbPost('/api/folders/places', {})).places;
      } catch (problem) {
        fbPlaces = [];
        q('#folder-browser-error').textContent = problem.message;
      }
      fbHome = (fbPlaces.find(place => place.kind === 'home') || {}).path || '/';
      fbCurrent = '';
      fbRenderPlaces();
      if (!(start && await fbLoad(start))) await fbLoad(fbHome);
      q('#folder-browser-list').focus();
      return answer;
    }
    async function browseFolder(purpose, errorSelector, inputSelector, start) {
      const error = q(errorSelector);
      error.textContent = '';
      // Where the system has no folder dialog (Linux, or any headless machine)
      // the product's own dialog opens: places and drives on the left, the
      // folders inside the current one, New Folder, Cancel, Choose - the same
      // shape as the macOS dialog. The literal browser-dialog calls are not
      // written even in a comment: the page guard scans this file, as it should.
      if (!nativeFolderPicker) return openFolderDialog(purpose, start);
      try {
        const value = await api('/api/folders/browse', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({purpose})});
        return value.path || '';
      } catch (problem) {
        error.textContent = problem.message;
        return '';
      }
    }
    function applyFolderPickerMode() {
      // The typed-path fields belonged to the interim Linux answer. The dialog
      // has its own path bar, so the form looks the same on every platform.
      ['#project-folder-typed', '#repair-folder-typed'].forEach(field => { const f = q(field); if (f) f.hidden = true; });
    }

    function openCreate(mode) {
      adopting = mode === 'adopted';
      createFolder = '';
      q('#create-form').reset();
      q('#create-error').textContent = '';
      setPath('#project-folder-path', '');
      q('#create-title').textContent = adopting ? 'Adopt existing project' : 'New project';
      q('#create-copy').textContent = adopting
        ? 'Connect an existing repository while keeping all harness data safely outside it.'
        : 'Create a self-contained project with its own saved board and history.';
      q('#project-folder-label').textContent = adopting ? 'Existing project folder' : 'Parent folder';
      q('#project-folder-hint').textContent = adopting
        ? 'The repository stays untouched; NoMoreHappyPath stores its board and workspaces in manager-owned folders.'
        : 'NoMoreHappyPath creates a folder from the project name inside the selected location.';
      q('#project-folder-browse').textContent = adopting ? 'Choose project folder' : 'Choose parent folder';
      if (!nativeFolderPicker) applyFolderPickerMode();
      updateFolderPreview();
      createDialog.showModal();
      q('#project-name').focus();
    }
    q('#new-btn').onclick = () => openCreate('scaffold');
    q('#adopt-btn').onclick = () => openCreate('adopted');
    q('#create-cancel').onclick = () => createDialog.close();
    q('#project-name').addEventListener('input', updateFolderPreview);
    q('#project-folder-browse').onclick = async () => {
      const selected = await browseFolder(adopting ? 'adopt-project' : 'new-parent', '#create-error', '#project-folder-typed', createFolder);
      if (!selected) return;
      createFolder = selected;
      setPath('#project-folder-path', selected);
      if (adopting && !q('#project-name').value.trim()) {
        q('#project-name').value = selected.split('/').filter(Boolean).pop() || '';
      }
      updateFolderPreview();
    };
    q('#create-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const error = q('#create-error');
      const save = q('#create-save');
      const name = q('#project-name').value.trim();
      error.textContent = '';
      if (!name) { error.textContent = 'Add a project name.'; q('#project-name').focus(); return; }
      if (!createFolder) { error.textContent = adopting ? 'Choose the existing project folder.' : 'Choose a parent folder.'; q('#project-folder-browse').focus(); return; }
      const data = {name, description: q('#project-description').value.trim(), kind: adopting ? 'adopted' : 'scaffold', support_plan: q('#project-support-plan').checked};
      if (adopting) data.code_root = createFolder;
      else data.parent_root = createFolder;
      save.disabled = true;
      try {
        await api('/api/projects', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
        createDialog.close();
        status(adopting ? 'Existing project adopted. Its repository was not changed.' : 'New project saved.');
        await refresh();
      } catch (problem) {
        error.textContent = problem.message;
      } finally {
        save.disabled = false;
      }
    });

    function openRepair(project) {
      if (!project) return;
      repairProject = project;
      repairFolder = '';
      q('#repair-error').textContent = '';
      q('#repair-current-path').textContent = project.code_root;
      q('#repair-current-path').title = project.code_root;
      setPath('#repair-folder-path', '');
      q('#repair-upload-url').value = (project.upload_destination || {}).url || '';
      q('#repair-upload-branch').value = (project.upload_destination || {}).branch || '';
      repairDialog.showModal();
      q('#repair-folder-browse').focus();
    }
    q('#repair-cancel').onclick = () => repairDialog.close();
    q('#repair-folder-browse').onclick = async () => {
      const selected = await browseFolder('repair-project', '#repair-error', '#repair-folder-typed');
      if (!selected) return;
      repairFolder = selected;
      setPath('#repair-folder-path', selected);
    };
    q('#repair-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const error = q('#repair-error');
      // The folder is sent only when a new one was chosen; the upload fields are always sent (both empty clears them).
      const payload = {upload_destination: {url: q('#repair-upload-url').value, branch: q('#repair-upload-branch').value}};
      if (repairFolder) payload.code_root = repairFolder;
      q('#repair-save').disabled = true;
      try {
        await api(`/api/projects/${repairProject.id}/repair`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
        repairDialog.close();
        status(repairFolder ? 'Project settings saved. Saved work is still connected.' : 'Project settings saved.');
        await refresh();
      } catch (problem) {
        error.textContent = problem.message;
      } finally {
        q('#repair-save').disabled = false;
      }
    });

    function openRemove(project) {
      if (!project) return;
      removeProject = project;
      q('#remove-error').textContent = '';
      q('#remove-project-name').textContent = project.name;
      q('#remove-project-folder').textContent = project.code_root;
      removeDialog.showModal();
      q('#remove-cancel').focus();
    }
    q('#remove-cancel').onclick = () => removeDialog.close();
    q('#remove-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      q('#remove-confirm').disabled = true;
      q('#remove-error').textContent = '';
      try {
        await api(`/api/projects/${removeProject.id}`, {method: 'DELETE'});
        removeDialog.close();
        status('Project deleted from the list. Its folders were not changed.');
        await refresh();
      } catch (problem) {
        q('#remove-error').textContent = problem.message;
      } finally {
        q('#remove-confirm').disabled = false;
      }
    });

    // ---- Test machine (2026-10-20): the owner types address, user and password here, once; the manager does the rest ----
    const machineDialog = q('#machine-dialog');
    let machineProject = null, machineBusyTimer = null, machineChallenge = null;
    const onThisComputer = ['127.0.0.1', 'localhost', '[::1]', '::1'].includes(window.location.hostname);
    const machineStepText = {confirmed: 'confirmed', unknown: 'not confirmed', failed: 'failed'};
    function machineBusy(on, text) {
      q('#machine-busy').hidden = !on;
      clearInterval(machineBusyTimer);
      if (!on) return;
      const started = Date.now();
      const tick = () => { q('#machine-busy-text').textContent = `${text} (${Math.round((Date.now() - started) / 1000)}s; usually well under a minute)`; };
      tick(); machineBusyTimer = setInterval(tick, 1000);
    }
    // What happens next, in plain words, for a machine that is connected and usable. The project row says whether the agents
    // are running or the project is paused, so the sentence is the truthful one for this project right now.
    function machineNextStep(project) {
      const row = (project && projectsById.get(project.id)) || project || {};
      const tasks = row.task_counts || {};
      if (row.paused) return 'This project is paused. When you Resume it, Delivery will start testing on this machine; nothing else to do here.';
      if (!((row.agent_counts || {}).delivery > 0)) return 'The project’s agents are not running yet. When you give direction in the project they start by themselves, and then Delivery will start testing on this machine; nothing else to do here.';
      if (!(tasks.total > 0)) return 'Delivery is running but has not been given anything to build yet. Give direction in the project; Delivery will then test on this machine and nothing else is needed here.';
      if (tasks.awaiting_owner > 0) return 'Delivery is waiting for your answer in the project. After you answer, it will test on this machine; nothing else to do here.';
      return 'Delivery will start testing on this machine; nothing else to do.';
    }
    function renderMachineDialog(m) {
      m = m || {};
      const box = q('#machine-state');
      const steps = m.steps || {};
      const stepList = Object.keys(steps).some((k) => steps[k] !== 'unknown') || (m.last_attempt && m.last_attempt.ok === false)
        ? `<ul class="machine-steps">${[['scanned', 'Machine identity read'], ['key_published', 'Automatic sign-in set up'], ['verified', 'Automatic sign-in checked']].map(([k, label]) => `<li class="${esc(steps[k] || 'unknown')}">${label}: ${machineStepText[steps[k] || 'unknown']}</li>`).join('')}</ul>` : '';
      let html;
      if (m.connected && m.usable) html = `<strong>Connected: ${esc(m.user)}@${esc(m.address)}</strong>${m.os ? ' (' + esc(m.os) + (m.account_kind ? ', ' + esc(m.account_kind) + ' account' : '') + ')' : ''}.<small>Machine identity ${esc(m.fingerprint)}. ${m.ready ? 'Ready: ' + esc(m.ready_note) : 'Not ready yet: the agents install the tools they need and record them.'}</small><small class="machine-next" id="machine-next">${esc(machineNextStep(machineProject))}</small>`;
      else if (m.connected && m.state === 'baseline_incomplete') html = `<strong>A setup on this machine was left unfinished.</strong><small>An agent started installing or changing tools here and did not mark it finished. If a task is running in the project, it finishes this by itself. If nothing is running, for example because the project is paused, press "Mark setup finished": the tools already on the machine are used as they are. Do not press Connect: it would not fix this and the earlier tests would have to be run again.</small>`;
      else if (m.connected) html = `<strong>${esc(m.cause_text || m.message || 'This machine needs you.')}</strong><small>Enter the password again below and press Connect. Everything else keeps running meanwhile.</small>`;
      else html = `<strong>No machine connected yet.</strong><small>${m.request && m.request.reason ? esc((m.request.by || 'An agent') + ' needs it: ' + m.request.reason) : 'Fill in the three fields below and press Connect.'}</small>`;
      const failed = m.last_attempt && m.last_attempt.ok === false ? `<small><strong>Last attempt:</strong> ${esc(m.last_attempt.message || '')}</small>` : '';
      const recovering = (m.recovering || []).length ? `<small>Recovering ${(m.recovering || []).length} request(s) that used the old connection.</small>` : '';
      box.className = `machine-card ${m.connected && m.usable ? 'ok' : 'needs'}`;
      box.innerHTML = html + failed + stepList + recovering;
      q('#machine-prereq').innerHTML = (m.prerequisites || []).map((item) => `<li>${esc(item)}</li>`).join('');
      q('#machine-release').hidden = !(m.connected || m.reserved);   // a machine held for this project can always be let go, connected or not
      q('#machine-check').hidden = !m.connected;
      q('#machine-finish').hidden = !(m.connected && m.state === 'baseline_incomplete');
      q('#machine-connect').textContent = m.connected ? 'Connect again' : 'Connect';
      if (!onThisComputer) {
        q('#machine-password').disabled = true; q('#machine-connect').disabled = true;
        q('#machine-error').textContent = 'The password can only be typed on the computer that runs Mission Control. Open Mission Control there (or through an ssh tunnel to 127.0.0.1) and try again.';
      }
    }
    let machineEdited = false;
    for (const id of ['#machine-address', '#machine-user', '#machine-port']) q(id).addEventListener('input', () => { machineEdited = true; });
    async function openMachine(project) {
      if (!project) return;
      machineProject = project; machineChallenge = null; machineEdited = false;
      const m = project.test_machine || {};
      q('#machine-title').textContent = `Test machine — ${project.name}`;
      q('#machine-address').value = m.address || ''; q('#machine-user').value = m.user || ''; q('#machine-port').value = m.port || 22;
      q('#machine-password').value = ''; q('#machine-identity').hidden = true; q('#machine-warning').hidden = true; q('#machine-error').textContent = '';
      machineBusy(false); renderMachineDialog(m); machineReleaseDisarm();
      machineDialog.showModal();
      (m.address ? q('#machine-password') : q('#machine-address')).focus();
      // A project that is not open is listed without its machine details (only one project is loaded at a time):
      // opening this window is an explicit machine operation, so ask for THIS project's saved target now.
      if (project.board_loaded === false) {
        try {
          const fresh = await machinePost('status');
          if (machineProject !== project || !machineDialog.open) return;
          project.test_machine = fresh;
          if (!machineEdited) {
            q('#machine-address').value = fresh.address || ''; q('#machine-user').value = fresh.user || ''; q('#machine-port').value = fresh.port || 22;
          }
          renderMachineDialog(fresh);
          if (fresh.address && !machineEdited) q('#machine-password').focus();
        } catch (ignored) { /* the empty form still lets the owner type the target */ }
      }
    }
    async function machinePost(action, body) {
      return api(`/api/projects/${machineProject.id}/test-machine/${action}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
    }
    q('#machine-close').onclick = () => { q('#machine-password').value = ''; machineBusy(false); machineDialog.close(); };
    machineDialog.addEventListener('close', () => { q('#machine-password').value = ''; machineBusy(false); });
    async function machineConnect(confirmChanged, confirmedRunning) {
      const error = q('#machine-error'); error.textContent = '';
      let password = q('#machine-password').value;
      let keepPassword = false;   // the changed-identity Confirm needs the password typed once, so it stays in the field while the identity is shown
      if (!password) { error.textContent = 'Enter the account password.'; q('#machine-password').focus(); return; }
      q('#machine-connect').disabled = true;
      try {
        if ((confirmChanged || confirmedRunning) && machineChallenge && (machineChallenge.address !== q('#machine-address').value.trim() || machineChallenge.user !== q('#machine-user').value.trim() || String(machineChallenge.port) !== String(q('#machine-port').value).trim())) {
          machineChallenge = null; q('#machine-identity').hidden = true; keepPassword = true;
          throw new Error('The address, account or port changed after the identity was read. Press Connect again to read the identity of the machine you now mean.');
        }
        if (!machineChallenge || !(confirmChanged || confirmedRunning)) {
          machineBusy(true, 'Reading the machine’s identity');
          machineChallenge = await machinePost('scan', {address: q('#machine-address').value, user: q('#machine-user').value, port: q('#machine-port').value});
          // a machine that looks like another project's is a warning only: it stays in the window and Connect carries on
          const same = q('#machine-warning'); same.textContent = machineChallenge.same_computer || ''; same.hidden = !machineChallenge.same_computer;
          if (machineChallenge.changed || machineChallenge.test_running) {
            machineBusy(false);
            const box = q('#machine-identity'); box.hidden = false;
            const changedPart = machineChallenge.changed ? `<strong>This machine’s identity changed.</strong> ${esc(machineChallenge.note)}<br>New identity: <code>${esc(machineChallenge.fingerprint)}</code><br>` : '';
            const runningPart = machineChallenge.test_running ? `${esc(machineChallenge.test_running)}<br>` : '';
            const label = machineChallenge.changed ? 'It is my rebuilt VM — confirm and connect' : 'Confirm — reconnect now';
            box.innerHTML = `${changedPart}${runningPart}<button class="button" type="button" id="machine-confirm">${label}</button>`;
            const wasChanged = Boolean(machineChallenge.changed);
            q('#machine-confirm').onclick = () => machineConnect(wasChanged, true);
            keepPassword = true;
            return;
          }
        }
        q('#machine-identity').hidden = true;
        machineBusy(true, 'Signing in and installing the key');
        const result = await machinePost('connect', {challenge: machineChallenge.challenge, password, confirm_changed: Boolean(confirmChanged), confirm_running: Boolean(confirmedRunning)});
        machineChallenge = null; q('#machine-password').value = '';
        machineBusy(false);
        renderMachineDialog(result);
        machineProject.test_machine = result;
        status(`Test machine connected: ${result.user}@${result.address}.`);
        await refresh();
        if (machineDialog.open) renderMachineDialog(machineProject.test_machine);   // the project row is fresh now: say what happens next truthfully
      } catch (problem) {
        machineBusy(false); machineChallenge = null;
        error.textContent = problem.message;
        try { const fresh = await machinePost('status'); renderMachineDialog(fresh); } catch (ignored) { /* the message above stays */ }
      } finally {
        password = '';
        if (!keepPassword) q('#machine-password').value = '';
        q('#machine-connect').disabled = !onThisComputer;
      }
    }
    q('#machine-form').addEventListener('submit', (event) => { event.preventDefault(); machineConnect(false); });
    q('#machine-finish').onclick = async () => {
      q('#machine-error').textContent = ''; machineBusy(true, 'Marking the setup finished');
      try { renderMachineDialog(await machinePost('finish-setup')); await refresh(); }
      catch (problem) { q('#machine-error').textContent = problem.message; }
      finally { machineBusy(false); }
    };
    q('#machine-check').onclick = async () => {
      q('#machine-error').textContent = ''; machineBusy(true, 'Checking the machine');
      try { const result = await machinePost('check'); q('#machine-error').textContent = result.message; renderMachineDialog(await machinePost('status')); }
      catch (problem) { q('#machine-error').textContent = problem.message; }
      finally { machineBusy(false); }
    };
    let machineReleaseArmed = false;
    const machineReleaseDisarm = () => { machineReleaseArmed = false; q('#machine-release').textContent = 'Release this machine'; };
    q('#machine-release').onclick = async () => {
      if (!machineReleaseArmed) {   // a designed two-step, never a browser confirm box
        machineReleaseArmed = true;
        q('#machine-release').textContent = 'Press again to release (its key stays on the machine until you destroy it)';
        return;
      }
      machineReleaseDisarm();
      try { const result = await machinePost('release'); q('#machine-error').textContent = result.note; renderMachineDialog(await machinePost('status')); await refresh(); }
      catch (problem) { q('#machine-error').textContent = problem.message; }
    };

    (function wireHelpSearch() {
      const input = q('#help-search');
      if (!input) return;
      const status = q('#help-search-status');
      const items = Array.from(document.querySelectorAll('#help-page [data-help-item]'));
      const groups = Array.from(document.querySelectorAll('#help-page [data-help-group]'));
      const topics = q('#help-topics');
      const apply = () => {
        const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
        let shown = 0;
        for (const item of items) {
          const match = !words.length || words.every((word) => item.textContent.toLowerCase().includes(word));
          item.hidden = !match;
          if (match) shown += 1;
        }
        for (const group of groups) group.hidden = !Array.from(group.querySelectorAll('[data-help-item]')).some((item) => !item.hidden);
        if (topics) topics.hidden = words.length > 0;
        status.textContent = !words.length ? '' : shown ? `${shown} help ${shown === 1 ? 'topic matches' : 'topics match'}.` : 'No help topic matches. Try fewer or different words.';
      };
      input.addEventListener('input', apply);
    })();

    showPage(new URLSearchParams(window.location.search).get('page')).then(() => { if (window.location.hash === '#help-windows-vm' && q('#help-page') && !q('#help-page').hidden) q('#help-windows-vm').scrollIntoView({block: 'start'}); });
    refresh();
    setInterval(refresh, 4000);
    setInterval(() => { if (!q('#costs-page').hidden) loadCosts(); }, 10000);
  </script>
</body>
</html>'''


def _help_phases_html() -> str:
    """'How a task works': the five phases with their step titles, from the one table in harness/story.py (escaped, no copy of the titles here)."""
    from html import escape
    from harness import story
    colours = ("#f5a524", "#f97361", "#14b8a6", "#8b7cf6", "#f5a524")
    cards = []
    for index, phase in enumerate(story.help_phases()):
        steps = "".join(f"<li>{escape(step['title'])}</li>" for step in phase["steps"])
        cards.append(
            f'<li class="help-phase" style="--phase:{colours[index % len(colours)]}"><div class="help-phase-when">{escape(phase["when"])} \u00b7 steps {phase["first"]} to {phase["last"]}</div>'
            f'<h3>{escape(phase["title"])}</h3><p>{escape(phase["text"])}</p><ol start="{phase["first"]}">{steps}</ol></li>')
    return "".join(cards)


PAGE = PAGE.replace("__HELP_PHASES__", _help_phases_html())
