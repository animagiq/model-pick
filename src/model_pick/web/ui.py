"""Self-contained Scoped Master-Detail Workbench UI for model-pick."""

from __future__ import annotations

_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>model-pick · 多组控制面</title>
  <style>
    :root {
      --bg: #f4f6f3;
      --surface: #ffffff;
      --surface-muted: #eef2ee;
      --border: #d5ddd3;
      --ink: #17211b;
      --ink-muted: #52665c;
      --accent: #1d4ed8;
      --accent-hover: #1e40af;
      --teal: #0f766e;
      --teal-bg: #ccfbf1;
      --cobalt-bg: #dbeafe;
      --ok-fg: #15803d;
      --ok-bg: #dcfce7;
      --warn-fg: #b45309;
      --warn-bg: #fef3c7;
      --err-fg: #b42318;
      --err-bg: #fee2e2;
      --signal-ok: #15803d;
      --signal-warn: #d97706;
      --signal-err: #b42318;
      --mono: "Cascadia Code", "Consolas", ui-monospace, monospace;
      --sans: "Segoe UI", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
    }
    @media (prefers-color-scheme: dark) {
      :root {
        color-scheme: dark;
        --bg: #0e130f;
        --surface: #161d18;
        --surface-muted: #1e2822;
        --border: #2e3b33;
        --ink: #e6efe7;
        --ink-muted: #9db3a6;
        --accent: #3b82f6;
        --accent-hover: #2563eb;
        --teal: #2dd4bf;
        --teal-bg: #123a35;
        --cobalt-bg: #1e3a63;
        --ok-fg: #4ade80;
        --ok-bg: #12351d;
        --warn-fg: #fbbf24;
        --warn-bg: #3d2c05;
        --err-fg: #f87171;
        --err-bg: #3d1010;
        --signal-ok: #4ade80;
        --signal-warn: #fbbf24;
        --signal-err: #f87171;
      }
      body.scope-text { --accent: #14b8a6; --accent-hover: #0d9488; }
      .pill.mm { color: #93c5fd; }
      .pill.txt { color: #5eead4; }
      .cost-cny { color: #5eead4 !important; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { transition: none !important; scroll-behavior: auto !important; animation: none !important; }
    }
    :focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    button:focus-visible, input:focus-visible, select:focus-visible, [tabindex]:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--sans);
      font-size: 14px;
      line-height: 1.5;
      color: var(--ink);
      background: var(--bg);
    }
    body.scope-text {
      --accent: #0f766e;
      --accent-hover: #115e59;
    }
    .topbar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 20px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }
    .brand-group {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 14px;
    }
    .brand h1 {
      margin: 0;
      font-size: 17px;
      font-weight: 600;
      letter-spacing: -0.01em;
    }
    .scope-switcher {
      display: inline-flex;
      padding: 3px;
      gap: 4px;
      background: var(--surface-muted);
      border: 1px solid var(--border);
      border-radius: 5px;
    }
    .scope-btn {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 5px 11px;
      border: 1px solid transparent;
      border-radius: 4px;
      background: transparent;
      color: var(--ink-muted);
      font-size: 13px;
      font-weight: 500;
    }
    .scope-btn.active {
      background: var(--surface);
      color: var(--ink);
      border-color: var(--border);
    }
    .scope-dot {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      display: inline-block;
    }
    .scope-dot.mm { background: #1d4ed8; }
    .scope-dot.txt { background: #0f766e; }
    .mono { font-family: var(--mono); font-size: 12.5px; }
    .muted { color: var(--ink-muted); }
    .status-strip {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 2px 8px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: var(--surface-muted);
      font-size: 12px;
      white-space: nowrap;
    }
    .pill.ok { color: var(--ok-fg); background: var(--ok-bg); border-color: #bbf7d0; }
    .pill.warn { color: var(--warn-fg); background: var(--warn-bg); border-color: #fde68a; }
    .pill.err { color: var(--err-fg); background: var(--err-bg); border-color: #fecaca; }
    .pill.mm { color: #1e40af; background: var(--cobalt-bg); border-color: #bfdbfe; }
    .pill.txt { color: #0f766e; background: var(--teal-bg); border-color: #99f6e4; }
    .actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    button {
      font-family: var(--sans);
      font-size: 13px;
      font-weight: 500;
      padding: 6px 12px;
      border-radius: 4px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--ink);
      cursor: pointer;
    }
    button:hover:not(:disabled) { background: var(--surface-muted); }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    button.primary {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }
    button.primary:hover:not(:disabled) { background: var(--accent-hover); }
    button.primary:disabled { background: var(--surface-muted); border-color: var(--border); color: var(--ink-muted); opacity: 1; }
    button.danger {
      color: var(--err-fg);
      border-color: #fca5a5;
    }
    .workspace {
      display: grid;
      grid-template-columns: minmax(0, 1.85fr) minmax(350px, 1fr);
      gap: 16px;
      padding: 16px 20px;
      max-width: 1640px;
      margin: 0 auto;
      min-width: 0;
    }
    .main-col { min-width: 0; }
    .side-col { min-width: 0; }
    .table-wrap { max-width: 100%; }
    .mono { font-variant-numeric: tabular-nums; }
    table { font-variant-numeric: tabular-nums; }
    @media (max-width: 1080px) {
      .workspace { grid-template-columns: 1fr; }
    }
    .panel {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 4px;
      margin-bottom: 16px;
    }
    .panel-header {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      padding: 10px 14px;
      border-bottom: 1px solid var(--border);
      background: var(--surface-muted);
    }
    .panel-header h2 {
      margin: 0;
      font-size: 14px;
      font-weight: 600;
    }
    .panel-body { padding: 14px; }
    .member-list {
      margin: 0;
      padding: 0;
      list-style: none;
    }
    .member-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 6px 10px;
      margin-bottom: 6px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background: var(--surface);
      font-family: var(--mono);
      font-size: 12.5px;
      cursor: grab;
      user-select: none;
    }
    .member-item.keyboard-grabbed { outline: 2px solid var(--accent); outline-offset: -2px; background: var(--cobalt-bg); }
    body.scope-text .member-item.keyboard-grabbed { background: var(--teal-bg); }
    .member-item:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
    .member-name { word-break: break-all; min-width: 0; }
    .member-ops .mini-btn { min-width: 32px; min-height: 32px; }
    .member-item.dragging { opacity: 0.45; border-style: dashed; }
    .member-item.drop-target { border-color: var(--accent); background: #eff6ff; }
    .member-left {
      display: flex;
      align-items: center;
      gap: 8px;
      min-width: 0;
      flex-wrap: wrap;
    }
    .drag-handle { color: var(--ink-muted); font-weight: 700; letter-spacing: -1px; }
    .member-ops { display: flex; align-items: center; gap: 4px; }
    .mini-btn { padding: 2px 7px; font-size: 12px; line-height: 1.3; }
    .order-actions {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
      margin-top: 10px;
    }
    .hysteresis-bar {
      margin-top: 10px;
      padding: 8px 10px;
      background: var(--surface-muted);
      border: 1px solid var(--border);
      border-radius: 4px;
      font-size: 12.5px;
      display: flex;
      flex-wrap: wrap;
      gap: 14px;
    }
    .filter-chips {
      display: inline-flex;
      gap: 4px;
    }
    .chip-btn {
      padding: 3px 9px;
      font-size: 12px;
      background: var(--surface);
      color: var(--ink-muted);
    }
    .chip-btn.active {
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }
    .table-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
    }
    th, td {
      text-align: left;
      padding: 8px 10px;
      border-bottom: 1px solid var(--border);
      vertical-align: top;
    }
    th {
      font-weight: 600;
      color: var(--ink-muted);
      background: var(--surface-muted);
      white-space: nowrap;
    }
    .lb-th { white-space: normal; min-width: 96px; }
    .lb-th-sub { font-size: 11px; font-weight: 400; color: var(--ink-muted); }
    .model-id-text { word-break: break-word; overflow-wrap: anywhere; max-width: 240px; }
    .probe-col { width: 118px; }
    .probe-detail {
      margin-top: 4px;
      font-size: 11.5px;
      color: var(--ink-muted);
      white-space: normal;
      word-break: break-word;
      overflow-wrap: anywhere;
      line-height: 1.35;
    }
    .model-id-col { min-width: 220px; max-width: 340px; }
    .cap-table { table-layout: fixed; width: 100%; }
    .cap-table td, .cap-table th { overflow-wrap: anywhere; }
    .channel-prefix { color: var(--ink-muted); font-size: 11px; display: block; margin-bottom: 1px; }
    .score-cell { white-space: nowrap; }
    .score-raw { font-size: 11px; color: var(--ink-muted); display: block; margin-top: 1px; }
    .probe-pill { white-space: nowrap; max-width: 100%; overflow: hidden; text-overflow: ellipsis; vertical-align: middle; }
    .probe-cell-inner { min-width: 0; overflow: hidden; }
    .cap-search {
      height: 28px;
      padding: 0 10px;
      font-size: 12.5px;
      color: var(--ink);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 4px;
      outline: none;
      min-width: 180px;
    }
    .cap-search:focus-visible { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent); }
    .signal-dot { width: 8px; height: 8px; border-radius: 999px; display: inline-block; margin-right: 5px; vertical-align: middle; }
    .cap-table thead th { position: sticky; top: 0; z-index: 2; }
    .cap-table-wrap { overflow-x: auto; max-height: 640px; overflow-y: auto; }
    tr.row-failed td:first-child { box-shadow: inset 3px 0 0 var(--signal-err); }
    tr.row-rate td:first-child { box-shadow: inset 3px 0 0 var(--signal-warn); }
    tr.row-alive td:first-child { box-shadow: inset 3px 0 0 var(--signal-ok); }
    .hyst-dots { display: inline-flex; gap: 4px; margin-left: 6px; vertical-align: middle; }
    .hyst-dot { width: 10px; height: 10px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface); display: inline-block; }
    .hyst-dot.on { background: var(--accent); border-color: var(--accent); }
    .sched-light { width: 10px; height: 10px; border-radius: 999px; display: inline-block; margin-right: 6px; background: var(--signal-ok); }
    .sched-light.busy { background: var(--signal-warn); }
    .plan-list { margin: 4px 0 0 0; padding-left: 20px; font-size: 12px; }
    .plan-list li { margin: 2px 0; word-break: break-all; }
    .fail-list { margin: 4px 0 0 0; padding-left: 16px; font-size: 12px; }
    .log-line { padding: 2px 0; border-bottom: 1px solid rgba(255,255,255,.06); }
    .log-raw { font-size: 11px; opacity: .7; }
    .drawer-overlay { position: fixed; inset: 0; background: rgba(10,16,12,.45); z-index: 40; }
    .drawer { position: fixed; top: 0; right: 0; height: 100%; width: min(440px, 94vw); background: var(--surface); border-left: 1px solid var(--border); z-index: 50; box-shadow: -8px 0 24px rgba(0,0,0,.18); overflow-y: auto; padding: 16px; }
    .drawer h3 { margin: 0 0 4px 0; font-size: 15px; }
    .confirm-box { border: 1px solid var(--warn-fg); background: var(--warn-bg); color: var(--ink); border-radius: 4px; padding: 10px; margin-bottom: 10px; font-size: 12.5px; }
    .confirm-box strong { color: var(--warn-fg); }
    .weight-sum { font-size: 12px; margin-top: 6px; }
    .unpriced-alert { border: 1px solid #fde68a; background: var(--warn-bg); border-radius: 4px; padding: 9px 12px; margin-bottom: 12px; font-size: 12.5px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
    .price-lines { font-size: 12px; line-height: 1.45; }
    .price-lines .pl { display: flex; justify-content: space-between; gap: 10px; }
    footer.page-foot { max-width: 1640px; margin: 0 auto; padding: 0 20px 18px; font-size: 11.5px; color: var(--ink-muted); }
    @media (max-width: 760px) {
      .workspace { grid-template-columns: 1fr; padding: 10px 12px; gap: 10px; }
      .topbar { padding: 10px 12px; }
      .cap-table thead { display: none; }
      .cap-table, .cap-table tbody, .cap-table tr, .cap-table td { display: block; width: 100% !important; }
      .cap-table tr { border-bottom: 1px solid var(--border); padding: 8px 4px; }
      .cap-table td { border-bottom: none; padding: 3px 8px; }
      .cap-table td::before { content: attr(data-label); display: block; font-size: 11px; color: var(--ink-muted); font-weight: 600; margin-bottom: 1px; }
      .model-id-col { min-width: 0; max-width: none; }
      .kpi-grid { grid-template-columns: repeat(2, 1fr); }
      .hub-actions button { white-space: normal; }
    }
    tr:last-child td { border-bottom: none; }
    .tabs {
      display: flex;
      border-bottom: 1px solid var(--border);
      background: var(--surface-muted);
    }
    .tab-btn {
      border: none;
      border-bottom: 2px solid transparent;
      border-radius: 0;
      background: transparent;
      padding: 10px 14px;
      color: var(--ink-muted);
    }
    .tab-btn.active {
      color: var(--ink);
      background: var(--surface);
      border-bottom-color: var(--accent);
    }
    .tab-pane { display: none; padding: 14px; }
    .tab-pane.active { display: block; }
    .cfg-section {
      padding-bottom: 12px;
      margin-bottom: 12px;
      border-bottom: 1px solid var(--border);
    }
    .cfg-section-title {
      margin: 0 0 8px 0;
      font-size: 13px;
      font-weight: 600;
      color: var(--ink);
    }
    .cfg-subhead {
      margin: 16px 0 4px;
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
    }
    .cfg-note {
      margin: 0 0 8px;
      font-size: 11.5px;
      line-height: 1.5;
      color: var(--ink-muted);
    }
    .form-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
    }
    .field {
      display: flex;
      flex-direction: column;
      gap: 4px;
      margin-bottom: 8px;
    }
    .field label {
      font-size: 12px;
      font-weight: 500;
      color: var(--ink-muted);
    }
    input[type="number"], input[type="text"], input[type="password"], select {
      font-family: var(--sans);
      font-size: 13px;
      padding: 6px 8px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background: var(--surface);
      color: var(--ink);
    }
    .checkbox-row {
      display: flex;
      align-items: center;
      gap: 8px;
      margin: 5px 0 7px;
      font-size: 12.5px;
    }
    .log-stream {
      max-height: 340px;
      overflow-y: auto;
      background: #141a22;
      color: #e2e8f0;
      font-family: var(--mono);
      font-size: 12px;
      padding: 10px;
      border-radius: 4px;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .plan-box {
      padding: 10px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background: var(--surface-muted);
      margin-bottom: 12px;
      font-size: 12.5px;
    }
    .plan-group-row {
      margin-top: 8px;
      padding-top: 8px;
      border-top: 1px dashed var(--border);
    }
    .backup-card {
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 10px;
      margin-bottom: 10px;
    }
    .banner {
      padding: 8px 12px;
      border-radius: 4px;
      margin-bottom: 10px;
      font-size: 12.5px;
      display: none;
    }
    .banner.show { display: block; }
    .banner.ok { background: var(--ok-bg); color: var(--ok-fg); border: 1px solid #bbf7d0; }
    .banner.err { background: var(--err-bg); color: var(--err-fg); border: 1px solid #fecaca; }
    .usage-workspace {
      display: none;
      max-width: 1640px;
      margin: 0 auto;
      padding: 16px 20px;
    }
    .usage-workspace.active { display: block; }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(160px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    @media (max-width: 900px) {
      .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    }
    .kpi-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 12px 14px;
    }
    .kpi-label { font-size: 12px; color: var(--ink-muted); margin-bottom: 4px; }
    .kpi-value { font-size: 20px; font-weight: 600; font-family: var(--mono); }
    .kpi-sub { font-size: 11.5px; color: var(--ink-muted); margin-top: 3px; }
    .cost-cny { font-weight: 600; color: #0f766e; font-family: var(--mono); }
    .channel-details summary { cursor: pointer; font-size: 11.5px; color: var(--ink-muted); }
    .channel-list { margin: 4px 0 0 0; padding-left: 16px; font-size: 11.5px; color: var(--ink-muted); }
    .radar-toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; justify-content: space-between; margin-bottom: 14px; }
    .radar-search { padding: 5px 9px; border: 1px solid var(--border); border-radius: 4px; font-size: 13px; min-width: 190px; background: var(--surface); color: var(--ink); }
    .radar-list { display: flex; flex-direction: column; gap: 12px; }
    .radar-card { background: var(--surface); border: 1px solid var(--border); border-radius: 5px; overflow: hidden; }
    .radar-card.connected { border-color: #60a5fa; box-shadow: inset 4px 0 0 #1d4ed8; }
    .radar-card.card-req { opacity: 0.88; }
    .radar-card-head { display: flex; flex-wrap: wrap; align-items: flex-start; justify-content: space-between; gap: 10px; padding: 12px 14px; background: var(--surface-muted); border-bottom: 1px solid var(--border); }
    .radar-card-head > div { min-width: 0; }
    .radar-card.connected .radar-card-head { background: #eff6ff; }
    .radar-card-title { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .radar-card-title h3 { margin: 0; font-size: 15px; font-weight: 600; }
    .radar-card-body { padding: 10px 14px; display: flex; flex-direction: column; gap: 8px; }
    .radar-card-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; font-size: 12px; color: var(--ink-muted); overflow-wrap: anywhere; }
    .card-status-ctrl { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; background: #f8fafc; border: 1px solid var(--border); border-radius: 5px; font-size: 12.5px; }
    .card-status-select {
      height: 32px;
      padding: 0 28px 0 10px;
      font-family: var(--sans);
      font-size: 12.5px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background-color: var(--surface);
      color: var(--ink);
      appearance: none;
      -webkit-appearance: none;
      background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%23526071' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='6 9 12 15 18 9'%3E%3C/polyline%3E%3C/svg%3E");
      background-repeat: no-repeat;
      background-position: right 8px center;
      background-size: 12px;
      cursor: pointer;
    }
    .card-status-select:hover { border-color: #94a3b8; }
    .card-status-select:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 2px rgba(29, 78, 216, 0.14); }
    .radar-note-input {
      height: 32px;
      flex: 1 1 220px;
      max-width: 360px;
      min-width: 180px;
      padding: 0 10px;
      font-family: var(--sans);
      font-size: 12.5px;
      border: 1px solid var(--border);
      border-radius: 4px;
      background: var(--surface);
      color: var(--ink);
    }
    .radar-note-input:hover { border-color: #94a3b8; }
    .radar-note-input:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 2px rgba(29, 78, 216, 0.14); }
    .radar-note-btn { height: 32px; padding: 0 12px; font-size: 12.5px; }
    .radar-link-btn { display: inline-flex; align-items: center; padding: 5px 10px; border-radius: 4px; border: 1px solid var(--border); background: var(--surface); color: var(--accent); text-decoration: none; font-size: 12.5px; font-weight: 500; }
    .radar-link-btn:hover { background: var(--surface-muted); }
    .radar-models-wrap summary { cursor: pointer; font-size: 12.5px; font-weight: 500; color: var(--ink); padding: 4px 0; }
    .radar-key-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px; background: var(--surface-muted); border: 1px solid var(--border); border-radius: 4px; }
    .radar-key-input { flex: 1 1 260px; min-width: 180px; }
    .radar-url-input { flex: 1 1 220px; min-width: 180px; font-family: var(--mono); font-size: 12px; }
    .radar-row-ops { display: inline-flex; align-items: center; gap: 6px; flex-wrap: nowrap; }
    .radar-card-banner { padding: 6px 10px; border-radius: 4px; font-size: 12px; display: none; }
    .radar-card-banner.show { display: block; }
    .radar-card-banner.ok { background: var(--ok-bg); color: var(--ok-fg); border: 1px solid #bbf7d0; }
    .radar-card-banner.err { background: var(--err-bg); color: var(--err-fg); border: 1px solid #fecaca; }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand-group">
      <div class="brand">
        <h1>model-pick 控制面</h1>
      </div>
      <div id="groupSwitcher" class="scope-switcher" role="tablist" aria-label="目标分组切换"></div>
      <div id="viewSwitcher" class="scope-switcher" role="tablist" aria-label="主视图切换">
        <button type="button" class="scope-btn active" data-view="groups">分组与对账</button>
        <button type="button" class="scope-btn" data-view="usage">每日用量与计费</button>
        <button type="button" class="scope-btn" data-view="radar">免费渠道雷达</button>
      </div>
    </div>
    <div class="status-strip">
      <span id="schedPill" class="pill"><span class="sched-light" aria-hidden="true"></span>调度器初始化中</span>
      <span id="inflightPill" class="pill" style="display:none;">空闲</span>
      <span id="cooldownPill" class="pill" style="display:none;"></span>
    </div>
    <div class="actions">
      <button id="btnPlan" type="button">预演变更计划</button>
      <button id="btnRun" type="button" class="primary">立即对账一次</button>
    </div>
  </header>

  <main id="groupsWorkspace" class="workspace">
    <section>
      <div class="panel">
        <div class="panel-header">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
            <h2 id="activeGroupTitle">当前组 · free-loop</h2>
            <span id="activeScopeRule" class="pill"></span>
            <span id="orderModePill" class="pill">自动评分排序</span>
          </div>
        </div>
        <div class="panel-body">
          <div id="groupError" class="banner err"></div>
          <div id="orderBanner" class="banner"></div>
          <ol id="currentMembers" class="member-list"></ol>
          <div class="order-actions">
            <button id="btnSaveOrder" type="button" class="primary" disabled title="拖拽或用 ↑/↓ 调整顺序后可保存">保存手工排序（锁定并写入 providers.json）</button>
            <button id="btnResetOrder" type="button" disabled>重置未保存拖拽</button>
            <button id="btnUnlockOrder" type="button" style="display:none;">恢复自动评分排序</button>
          </div>
          <div id="unlockConfirmBox" class="confirm-box" style="display:none;margin-top:10px;" role="alertdialog" aria-label="确认解除手工锁定">
            <div><strong>确认解除手工锁定？</strong> <span id="unlockConfirmText">将按当前能力表排名恢复自动评分排序。</span></div>
            <div class="actions" style="margin-top:8px;">
              <button id="btnConfirmUnlock" type="button" class="danger">确认恢复自动排序</button>
              <button id="btnCancelUnlock" type="button">取消</button>
            </div>
          </div>
          <div id="hysteresisBar" class="hysteresis-bar"></div>
        </div>
      </div>

      <div class="panel">
        <div class="panel-header">
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <h2>共享候选模型能力表</h2>
            <div class="filter-chips" id="tableFilterChips" role="group" aria-label="能力表筛选">
              <button type="button" class="chip-btn active" data-filter="group">当前组可用</button>
              <button type="button" class="chip-btn" data-filter="all">全部候选</button>
              <button type="button" class="chip-btn" data-filter="members">已入当前组</button>
              <button type="button" class="chip-btn" data-filter="alive" aria-pressed="false">仅存活</button>
              <button type="button" class="chip-btn" data-filter="scored" aria-pressed="false">仅有分数</button>
            </div>
            <input id="capSearch" class="cap-search" type="search" placeholder="搜索模型 ID / 渠道…" aria-label="搜索能力表" />
          </div>
          <span id="capUpdated" class="mono muted"></span>
        </div>
        <div class="table-wrap cap-table-wrap">
          <table class="cap-table">
            <thead>
              <tr id="capTableHead"></tr>
            </thead>
            <tbody id="capTableBody"></tbody>
          </table>
        </div>
        <div id="scoreEditorBox" style="display:none;padding:12px 14px;border-top:1px solid var(--border);background:var(--surface-muted);" role="dialog" aria-modal="true" aria-label="手填榜单原始分">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap;">
            <strong id="scoreEditorTitle" class="mono">手填榜单原始分</strong>
            <span class="muted" style="font-size:12px;">留空表示不覆盖（使用自动抓取结果）；保存后自动重算综合分与未锁定分组排序</span>
          </div>
          <div id="scoreEditorBanner" class="banner"></div>
          <form id="scoreEditorForm" class="form-grid" style="grid-template-columns:repeat(auto-fit,minmax(160px,1fr));align-items:end;">
            <div class="field">
              <label for="seAa">Artificial Analysis 原始分</label>
              <input id="seAa" type="number" min="0" step="0.01" placeholder="留空不覆盖" />
            </div>
            <div class="field">
              <label for="seTb">Terminal-Bench 原始分</label>
              <input id="seTb" type="number" min="0" step="0.01" placeholder="留空不覆盖" />
            </div>
            <div class="field">
              <label for="seLm">LMArena WebDev 原始分</label>
              <input id="seLm" type="number" min="0" step="0.01" placeholder="留空不覆盖" />
            </div>
            <div class="actions" style="margin-bottom:8px;">
              <button type="submit" class="primary">保存并重算</button>
              <button id="btnClearScores" type="button">清除手填</button>
              <button id="btnCloseScoreEditor" type="button">取消</button>
            </div>
          </form>
        </div>
      </div>
    </section>

    <aside class="panel">
      <div class="tabs">
        <button class="tab-btn active" data-tab="logs" type="button">计划与实时日志</button>
        <button class="tab-btn" data-tab="config" type="button">调度与组配置</button>
        <button class="tab-btn" data-tab="backups" type="button">备份与回滚</button>
      </div>

      <div id="tab-logs" class="tab-pane active">
        <div id="actionBanner" class="banner"></div>
        <div id="planSummary" class="plan-box muted">一次对账将共享发现、三榜与探活结果，并同步计算所有启用分组的期望顺序。</div>
        <div class="field">
          <label>实时 SSE 事件流</label>
          <div id="logStream" class="log-stream">等待事件...</div>
        </div>
      </div>

      <div id="tab-config" class="tab-pane">
        <div id="cfgBanner" class="banner"></div>
        <form id="cfgForm">
          <div class="cfg-section">
            <h3 class="cfg-section-title">1. 全局调度、目录与三榜权重</h3>
            <div class="form-grid">
              <div class="field">
                <label for="cfgInterval">巡检间隔（小时，>=0.5，保存即生效）</label>
                <input id="cfgInterval" type="number" min="0.5" step="0.5" required />
              </div>
              <div class="field">
                <label for="cfgHysteresis">组头滞回连续周期</label>
                <input id="cfgHysteresis" type="number" min="1" step="1" required />
              </div>
              <div class="field">
                <label for="cfgAaWeight">Artificial Analysis 权重</label>
                <input id="cfgAaWeight" type="number" min="0" step="0.05" required />
              </div>
              <div class="field">
                <label for="cfgAaMetric">AA 指标口径</label>
                <select id="cfgAaMetric">
                  <option value="intelligence_index">Intelligence Index (综合)</option>
                  <option value="coding_mean">Coding Mean (TB4.1 + FrontierCode)</option>
                </select>
              </div>
              <div class="field">
                <label for="cfgTbWeight">Terminal-Bench 权重</label>
                <input id="cfgTbWeight" type="number" min="0" step="0.05" required />
              </div>
              <div class="field">
                <label for="cfgLmWeight">LMArena WebDev 权重</label>
                <input id="cfgLmWeight" type="number" min="0" step="0.05" required />
              </div>
              <div class="field">
                <label for="cfgNorm">榜单归一化模式</label>
                <select id="cfgNorm">
                  <option value="max_ratio">按当期最高分归一化 (0-100)</option>
                  <option value="raw">原始分值</option>
                </select>
              </div>
              <div class="field">
                <label for="cfgPartial">单榜缺失折算</label>
                <select id="cfgPartial">
                  <option value="total_weight">按总启用权重折算</option>
                  <option value="matched_weight">按命中榜权重归一化</option>
                </select>
              </div>
              <div class="field">
                <label for="cfgCooldown">手动触发防抖冷却（秒）</label>
                <input id="cfgCooldown" type="number" min="0" step="5" required />
              </div>
            </div>
            <div id="weightSumHint" class="weight-sum muted" aria-live="polite"></div>
            <div class="checkbox-row">
              <input id="cfgAaEnabled" type="checkbox" />
              <label for="cfgAaEnabled">启用 Artificial Analysis</label>
            </div>
            <div class="checkbox-row">
              <input id="cfgTbEnabled" type="checkbox" />
              <label for="cfgTbEnabled">启用 Terminal-Bench</label>
            </div>
            <div class="checkbox-row">
              <input id="cfgLmEnabled" type="checkbox" />
              <label for="cfgLmEnabled">启用 LMArena WebDev</label>
            </div>
            <div class="checkbox-row">
              <input id="cfgKiloEnabled" type="checkbox" />
              <label for="cfgKiloEnabled">启用 Kilo Gateway 目录（需先在 magpie 添加 kilo 供应商）</label>
            </div>
            <div class="checkbox-row">
              <input id="cfgSyncTicks" type="checkbox" />
              <label for="cfgSyncTicks">同步勾选新增成员到 provider.models</label>
            </div>
            <div class="checkbox-row">
              <input id="cfgRequireScored" type="checkbox" />
              <label for="cfgRequireScored">仅保留有榜单分数的模型（全无分直接跳过）</label>
            </div>
            <div class="cfg-subhead">探活兜底直连代理（可选）</div>
            <p class="cfg-note">仅在 magpie 返回 403 model unticked 时用于兜底直连上游。留空表示沿用进程环境变量 HTTP(S)_PROXY；填写后只作用于该直连请求，不经 magpie 网关。</p>
            <div class="form-grid">
              <div class="field">
                <label for="cfgProbeProxyHost">代理地址</label>
                <input id="cfgProbeProxyHost" type="text" autocomplete="off" placeholder="例如 127.0.0.1" />
              </div>
              <div class="field">
                <label for="cfgProbeProxyPort">代理端口</label>
                <input id="cfgProbeProxyPort" type="number" min="1" max="65535" step="1" autocomplete="off" placeholder="例如 7894" />
              </div>
              <div class="field">
                <label for="cfgProbeProxyUser">认证用户名（可空）</label>
                <input id="cfgProbeProxyUser" type="text" autocomplete="off" />
              </div>
              <div class="field">
                <label for="cfgProbeProxyPass">认证密码（可空）</label>
                <input id="cfgProbeProxyPass" type="password" autocomplete="new-password" />
              </div>
            </div>
            <div id="probeProxyHint" class="cfg-note" aria-live="polite"></div>
          </div>

          <div class="cfg-section" style="border-bottom:none;margin-bottom:4px;">
            <h3 id="cfgGroupSectionTitle" class="cfg-section-title">2. 当前选中组过滤规则</h3>
            <div class="form-grid">
              <div class="field">
                <label for="cfgGroupInputModality">输入模态隔离策略</label>
                <select id="cfgGroupInputModality">
                  <option value="require:image">必须含 image（仅多模态）</option>
                  <option value="exclude:image">排除 image（仅纯文本，隔离额度）</option>
                  <option value="any">不限输入模态（混用）</option>
                </select>
              </div>
            </div>
            <div class="checkbox-row">
              <input id="cfgGroupEnabled" type="checkbox" />
              <label for="cfgGroupEnabled">启用此分组自动对账</label>
            </div>
          </div>

          <div class="actions">
            <button id="btnSaveCfg" type="submit" class="primary">保存并唤醒调度器</button>
            <span id="cfgEtag" class="mono muted"></span>
          </div>
        </form>
      </div>

      <div id="tab-backups" class="tab-pane">
        <div id="bakBanner" class="banner"></div>
        <div class="actions" style="margin-bottom: 10px;">
          <button id="btnRefreshBackups" type="button">刷新备份列表</button>
        </div>
        <div id="backupList" class="muted">加载中...</div>
      </div>
    </aside>
  </main>

  <section id="usageWorkspace" class="usage-workspace">
    <div class="panel">
      <div class="panel-header">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <h2>免费组每日 Token 用量与官方折算金额（CNY）</h2>
          <span class="pill">仅统计 free-loop / free-text-loop 及探活 · 按原厂官方价合并统计</span>
        </div>
        <div class="actions">
          <label class="muted" for="usageDateSelect" style="font-size:12px;">日期</label>
          <select id="usageDateSelect"></select>
          <label class="muted" for="usageFxInput" style="font-size:12px;">1 USD =</label>
          <input id="usageFxInput" type="number" step="0.01" min="0.01" style="width:78px;" />
          <span class="muted" style="font-size:12px;">CNY</span>
          <button id="btnSaveFx" type="button">保存汇率</button>
          <button id="btnRefreshOfficialPricing" type="button">刷新 DeepSeek 官方价</button>
          <button id="btnRefreshUsage" type="button" class="primary">刷新统计</button>
        </div>
      </div>
      <div class="panel-body">
        <div id="usageBanner" class="banner"></div>
        <div id="usageKpis" class="kpi-grid"></div>
        <div id="unpricedAlert" class="unpriced-alert" style="display:none;" role="alert"></div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>原厂模型（合并渠道）</th>
                <th>调用次数</th>
                <th>输入 Token</th>
                <th>缓存读 Token</th>
                <th>输出 Token（含推理）</th>
                <th>总 Token</th>
                <th>原厂官方单价</th>
                <th>折算人民币</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody id="usageTableBody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="panel" id="pricingEditorPanel" style="display:none;" role="dialog" aria-modal="true" aria-label="编辑模型单价">
      <div class="panel-header">
        <h2>编辑 / 补充模型原厂官方单价（转人民币）</h2>
        <span id="officialPricingMeta" class="mono muted"></span>
      </div>
      <div class="panel-body">
        <form id="pricingForm">
          <div class="form-grid" style="grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));">
            <div class="field">
              <label for="prKey">归一化模型 Key</label>
              <input id="prKey" type="text" required placeholder="例如 muse-ember-1-1" />
            </div>
            <div class="field">
              <label for="prDisplayName">展示名称</label>
              <input id="prDisplayName" type="text" placeholder="例如 Muse Ember 1.1" />
            </div>
            <div class="field">
              <label for="prVendor">原厂供应商</label>
              <input id="prVendor" type="text" placeholder="例如 Meta / NVIDIA / Zhipu" />
            </div>
            <div class="field">
              <label for="prCurrency">官方计价币种</label>
              <select id="prCurrency">
                <option value="CNY">CNY (人民币 ¥)</option>
                <option value="USD">USD (美元 $)</option>
              </select>
            </div>
            <div class="field">
              <label for="prIn">输入单价 (每百万 Token)</label>
              <input id="prIn" type="number" min="0" step="0.001" value="0" />
            </div>
            <div class="field">
              <label for="prCache">缓存读单价 (每百万 Token)</label>
              <input id="prCache" type="number" min="0" step="0.001" value="0" />
            </div>
            <div class="field">
              <label for="prOut">输出单价 (每百万 Token)</label>
              <input id="prOut" type="number" min="0" step="0.001" value="0" />
            </div>
          </div>
          <div class="checkbox-row">
            <input id="prIsFree" type="checkbox" />
            <label for="prIsFree">原厂官方本身也免费（直接按 ¥0 计价）</label>
          </div>
          <div class="actions" style="margin-top:8px;">
            <button type="submit" class="primary">保存官方单价并重算</button>
            <button id="btnClosePricingEditor" type="button">取消</button>
          </div>
        </form>
      </div>
    </div>
  </section>

  <section id="radarWorkspace" class="usage-workspace">
    <div class="panel">
      <div class="panel-header">
        <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
          <h2>免费渠道雷达（双源发现与接入）</h2>
          <span class="pill">xinrui-z/free-llm</span>
          <span class="pill">awesome-freellm-apis</span>
        </div>
        <div class="actions">
          <span id="radarUpdated" class="mono muted" style="font-size:12px;"></span>
          <button id="btnRefreshRadar" type="button" class="primary">立即刷新双源清单</button>
        </div>
      </div>
      <div class="panel-body">
        <div id="radarBanner" class="banner"></div>
        <div id="radarKpis" class="kpi-grid"></div>

        <div class="radar-toolbar">
          <div class="filter-chips" id="radarFilterChips">
            <button type="button" class="chip-btn active" data-rfilter="all">全部</button>
            <button type="button" class="chip-btn" data-rfilter="no_card">仅免卡</button>
            <button type="button" class="chip-btn" data-rfilter="hide_card_req">隐藏需绑卡</button>
            <button type="button" class="chip-btn" data-rfilter="connected">已接入</button>
            <button type="button" class="chip-btn" data-rfilter="unconnected">未接入</button>
          </div>
          <input id="radarSearchInput" class="radar-search" type="text" placeholder="搜索平台名、域名或模型 ID..." />
        </div>

        <div id="radarList" class="radar-list"><div class="muted">点击“免费渠道雷达”加载...</div></div>
      </div>
    </div>
  </section>

  <div id="drawerOverlay" class="drawer-overlay" style="display:none;"></div>
  <footer class="page-foot">providers.json ETag: <span id="providersEtag" class="mono muted"></span></footer>

  <script>
    let latestState = null;
    let latestBackups = null;
    let activeGroupId = "free-loop";
    let tableFilter = "group";
    let capSortKey = "score";
    let capSortDir = -1;
    let lastStateSig = "";
    let lastCapSig = "";
    let drawerReturnFocus = null;
    let drawerKind = null;
    let keyboardGrabIdx = null;
    const extraFilters = { alive: false, scored: false };
    const draftMembersByGroup = {};
    const dirtyByGroup = {};
    let dragSourceIdx = null;

    function esc(s) {
      return String(s ?? "").replace(/[&<>"']/g, c => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[c]));
    }

    function pad2(n) { return String(n).padStart(2, "0"); }

    function formatLocalTime(iso, shortDate = false) {
      if (!iso) return "";
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return String(iso);
      const md = `${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
      const ymd = `${d.getFullYear()}-${md}`;
      const hms = `${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}`;
      return shortDate ? `${md} ${hms}` : `${ymd} ${hms}`;
    }

    function formatRemaining(iso) {
      if (!iso) return "";
      const diffSec = Math.round((new Date(iso).getTime() - Date.now()) / 1000);
      if (Number.isNaN(diffSec)) return "";
      if (diffSec <= 0) return "即将执行";
      const mins = Math.floor(diffSec / 60);
      if (mins < 1) return `${diffSec}秒后`;
      const hrs = Math.floor(mins / 60);
      const remMins = mins % 60;
      return hrs > 0 ? `${hrs}小时${remMins}分后` : `${mins}分钟后`;
    }

    function isDrawerOpen() {
      const s = document.getElementById("scoreEditorBox");
      const p = document.getElementById("pricingEditorPanel");
      return Boolean((s && s.style.display !== "none" && s.offsetParent !== null) || (p && p.style.display !== "none"));
    }
    function hasActiveEdit() {
      const ae = document.activeElement;
      const cfgFocus = ae && ae.id && ae.id.startsWith("cfg");
      const inDrawer = ae && document.getElementById("pricingEditorPanel") && document.getElementById("pricingEditorPanel").contains(ae);
      const inScore = ae && document.getElementById("scoreEditorBox") && document.getElementById("scoreEditorBox").contains(ae);
      return Boolean(cfgFocus || inDrawer || inScore || dragSourceIdx !== null || keyboardGrabIdx !== null);
    }
    function openDrawer(kind, triggerEl) {
      drawerKind = kind;
      drawerReturnFocus = triggerEl || document.activeElement;
      const overlay = document.getElementById("drawerOverlay");
      if (overlay) overlay.style.display = "block";
      const panel = kind === "score" ? document.getElementById("scoreEditorBox") : document.getElementById("pricingEditorPanel");
      if (panel) {
        panel.classList.add("drawer");
        panel.style.display = "block";
        panel.dataset.drawerKind = kind;
      }
      const first = kind === "score" ? document.getElementById("seAa") : document.getElementById("prIn");
      setTimeout(() => { if (first) first.focus(); }, 30);
    }
    function closeDrawer() {
      const overlay = document.getElementById("drawerOverlay");
      if (overlay) overlay.style.display = "none";
      ["scoreEditorBox", "pricingEditorPanel"].forEach(id => {
        const el = document.getElementById(id);
        if (el) { el.style.display = "none"; el.classList.remove("drawer"); }
      });
      drawerKind = null;
      if (drawerReturnFocus && drawerReturnFocus.focus) drawerReturnFocus.focus();
      drawerReturnFocus = null;
    }
    function updateWeightHint() {
      const hint = document.getElementById("weightSumHint");
      if (!hint) return;
      const get = (id) => Number(document.getElementById(id)?.value || 0);
      const sum = get("cfgAaWeight") + get("cfgTbWeight") + get("cfgLmWeight");
      const ok = Math.abs(sum - 1) < 1e-9;
      hint.textContent = ok ? `三榜权重之和 = ${sum.toFixed(2)}（正常）` : `⚠ 三榜权重之和 = ${sum.toFixed(2)}，不等于 1，请检查配置`;
      hint.style.color = ok ? "" : "var(--warn-fg)";
      hint.style.fontWeight = ok ? "" : "600";
    }

    let lastProbeCfg = null;
    function updateProbeProxyHint(probe) {
      if (probe) lastProbeCfg = probe;
      const hint = document.getElementById("probeProxyHint");
      if (!hint) return;
      const host = document.getElementById("cfgProbeProxyHost").value.trim();
      const port = document.getElementById("cfgProbeProxyPort").value.trim();
      const user = document.getElementById("cfgProbeProxyUser").value.trim();
      const effective = (lastProbeCfg && lastProbeCfg.upstreamProxyUrl) || "";
      const typed = host && port ? `http://${user ? user + "@" : ""}${host}:${port}` : "";
      if (typed && typed === effective) {
        hint.textContent = `当前生效代理：${typed}（仅 403 未勾选时生效）`;
        hint.style.color = "";
      } else if (typed) {
        hint.textContent = `保存后兜底直连将经 ${typed} 出站（仅 403 未勾选时生效）`;
        hint.style.color = "var(--warn-fg)";
      } else if (host || port || user) {
        hint.textContent = "代理地址与端口需同时填写（认证可留空），否则保存会被校验拒绝。";
        hint.style.color = "var(--warn-fg)";
      } else if (effective) {
        hint.textContent = `保存后将不再使用代理（当前生效：${effective}）`;
        hint.style.color = "var(--warn-fg)";
      } else {
        hint.textContent = "当前未配置：兜底直连沿用进程环境变量 HTTP(S)_PROXY。";
        hint.style.color = "var(--warn-fg)";
      }
    }

    function showBanner(id, ok, text) {
      const el = document.getElementById(id);
      if (!text) {
        el.className = "banner";
        el.textContent = "";
        return;
      }
      el.className = "banner show " + (ok ? "ok" : "err");
      el.textContent = text;
    }

    function fmtScore(v) { return (v === null || v === undefined || v === "") ? "-" : Number(v).toFixed(1); }
    function fmtRawScore(source, v) {
      if (v === null || v === undefined || v === "") return "-";
      const n = Number(v);
      if (source.includes("artificial_analysis")) return n.toFixed(2);
      if (source.includes("terminal_bench")) return n.toFixed(1);
      if (source.includes("lmarena")) return String(Math.round(n));
      return n.toFixed(1);
    }
    function probeLabel(p) {
      p = p || {};
      const reason = String(p.reason || "");
      if (p.alive) return { text: `● 存活 (${p.via || "magpie"})`, cls: "ok", kind: "alive" };
      if (reason === "skipped_unscored") return { text: "● 跳过探活（无榜单分）", cls: "warn", kind: "skip" };
      if (reason.includes("429")) return { text: "● 限流 429", cls: "warn", kind: "rate", detail: "限流 429：可能需要等待上游窗口重置" };
      if (reason.includes("402")) return { text: "● 无额度 402", cls: "err", kind: "quota", detail: "无额度 402：需补额度" };
      if (/timeout|timed out|ETIMEDOUT/i.test(reason)) return { text: "● 超时", cls: "err", kind: "timeout" };
      return { text: `● 失败 ${reason ? "· " + reason.slice(0, 60) : ""}`, cls: "err", kind: "failed", detail: reason };
    }
    function splitModelId(id) {
      const s = String(id || "");
      const idx = s.indexOf("/");
      return idx > 0 ? { prefix: s.slice(0, idx), rest: s.slice(idx + 1) } : { prefix: "", rest: s };
    }
    function fmtCnyAmount(val) {
      if (val === null || val === undefined) return "-";
      const n = Number(val);
      const abs = Math.abs(n);
      const dec = abs >= 100 ? 2 : abs >= 1 ? 2 : abs >= 0.01 ? 4 : 6;
      return "¥" + n.toFixed(dec);
    }
    function summarizeEvent(ev, rawData) {
      let data = null;
      try { data = typeof rawData === "string" ? JSON.parse(rawData) : rawData; } catch (e) { data = null; }
      const time = new Date().toLocaleTimeString("zh-CN", { hour12: false });
      const model = data && (data.modelId || data.model || data.id);
      const stage = data && (data.stage || data.phase);
      const result = data && (data.error || data.reason || data.status || data.result);
      let text = "";
      if (ev === "cycle_started") text = "对账开始";
      else if (ev === "cycle_finished") text = data && data.written ? "对账完成 · 已写入" : "对账完成";
      else if (ev === "cycle_error") text = "对账失败" + (result ? "：" + String(result).slice(0, 80) : "");
      else if (ev === "config_updated") text = "配置已更新";
      else if (ev === "rollback_completed") text = "回滚完成";
      else if (ev === "manual_order_updated") text = "手工排序已保存";
      else if (ev === "manual_order_unlocked") text = "已解除手工锁定";
      else if (ev === "manual_scores_updated") text = "手填分数已保存";
      else if (ev === "probe_result") text = "探活" + (model ? " · " + model : "") + (result ? " · " + String(result).slice(0, 60) : "");
      else if (stage) text = `阶段完成 · ${stage}` + (model ? " · " + model : "");
      else text = `${ev} 完成` + (model ? " · " + model : "");
      return { time, text, raw: String(rawData ?? "") };
    }

    let logCount = 0;
    function appendLog(line) {
      const box = document.getElementById("logStream");
      if (!box) return;
      if (logCount === 0) box.textContent = "";
      logCount += 1;
      const div = document.createElement("div");
      div.className = "log-line";
      div.textContent = line && line.text ? `${line.time} · ${line.text}` : String(line || "");
      if (line && line.raw) {
        const det = document.createElement("details");
        det.className = "log-raw";
        const sum = document.createElement("summary");
        sum.textContent = "原始 JSON";
        const pre = document.createElement("pre");
        pre.style.whiteSpace = "pre-wrap";
        pre.textContent = line.raw;
        det.appendChild(sum);
        det.appendChild(pre);
        div.appendChild(det);
      }
      box.appendChild(div);
      while (box.children.length > 160) box.removeChild(box.firstChild);
      box.scrollTop = box.scrollHeight;
    }

    function getActiveGroupObj(state) {
      const groups = (state && state.groups) || [];
      return groups.find(g => g.id === activeGroupId) || groups[0] || null;
    }

    function renderGroupSwitcher(state) {
      const groups = state.groups || [];
      if (!groups.some(g => g.id === activeGroupId) && groups.length) {
        activeGroupId = groups[0].id;
      }
      const isTextScope = activeGroupId !== "free-loop";
      document.body.classList.toggle("scope-text", isTextScope);

      const container = document.getElementById("groupSwitcher");
      container.innerHTML = groups.map(g => {
        const isActive = g.id === activeGroupId;
        const dotCls = g.requiredInputModality ? "mm" : "txt";
        const cnt = (g.currentMembers || []).length;
        const lockTag = (g.manualOrder && g.manualOrder.locked) ? " 🔒" : "";
        const dirtyTag = dirtyByGroup[g.id] ? " *" : "";
        return `
          <button type="button" class="scope-btn ${isActive ? "active" : ""}" data-gid="${esc(g.id)}">
            <span class="scope-dot ${dotCls}"></span>
            <span>${esc(g.label || g.id)}</span>
            <span class="muted mono">(${cnt})${lockTag}${dirtyTag}</span>
          </button>
        `;
      }).join("");

      container.querySelectorAll(".scope-btn").forEach(btn => {
        btn.addEventListener("click", () => {
          activeGroupId = btn.dataset.gid;
          showBanner("orderBanner", true, "");
          if (latestState) renderState(latestState);
        });
      });
    }

    function orderedPlanList(members) {
      const items = (members || []).map(m => `<li class="mono">${esc(m)}</li>`).join("");
      return items ? `<ol class="plan-list">${items}</ol>` : '<div class="muted">（无）</div>';
    }
    function renderPlan(rep) {
      const box = document.getElementById("planSummary");
      if (!box || !rep) return;
      const ticks = Object.entries(rep.provider_ticks_to_add || {});
      const tickHtml = ticks.length
        ? ticks.map(([p, ms]) => `<div>新增勾选 <span class="mono">${esc(p)}</span>: <span class="mono">${esc(ms.join(", "))}</span></div>`).join("")
        : "<div>provider.models 无需新增勾选</div>";
      const failItems = (rep.failures || []).slice(0, 4).map(f => `<li>${esc(String(f))}</li>`).join("");
      const failMore = (rep.failures || []).length > 4
        ? `<details><summary>还有 ${(rep.failures || []).length - 4} 条…</summary><ul class="fail-list">${(rep.failures || []).slice(4).map(f => `<li>${esc(String(f))}</li>`).join("")}</ul></details>`
        : "";
      const fails = (rep.failures || []).length
        ? `<div style="margin-top:6px;color:var(--warn-fg);">告警/探活失败 (${rep.failures.length}):<ul class="fail-list">${failItems}</ul>${failMore}</div>`
        : "";

      const groupEntries = Object.values(rep.groups || {});
      const groupsHtml = groupEntries.length
        ? groupEntries.map(g => `
          <div class="plan-group-row">
            <div>
              <strong>${esc(g.id)}</strong> · 候选 ${g.candidateCount} · 存活 ${g.aliveCount}
              ${g.manualOrderLocked ? '<span class="pill warn">手工锁定</span>' : ""}
              ${g.changed ? '<span class="pill mm">有变更</span>' : '<span class="pill ok">一致</span>'}
            </div>
            <div>期望组头: <span class="mono">${esc(g.desiredHead || "-")}</span></div>
            ${orderedPlanList(g.desiredMembers || [])}
          </div>
        `).join("")
        : `
          <div style="margin-top:4px;">期望组头: <span class="mono">${esc(rep.desired_head || "-")}</span></div>
          <div style="margin-top:4px;">期望顺序:</div>
          ${orderedPlanList(rep.desired_members || [])}
        `;

      box.className = "plan-box";
      box.innerHTML = `
        <div><strong>${rep.dry_run ? "Dry-Run 演练" : "正式对账"}</strong> · 触发源: <span class="mono">${esc(rep.trigger_source)}</span> ${rep.coalesced ? '<span class="pill warn">Singleflight 复用</span>' : ""}</div>
        <div style="margin-top:4px;">发现 ${rep.discovered_count} · 共享去重候选 ${rep.candidate_count} · 存活 ${rep.alive_count} · 已写入: <strong>${rep.written ? "是" : "否"}</strong></div>
        ${groupsHtml}
        <div style="margin-top:6px;">${tickHtml}</div>
        ${fails}
      `;
    }

    function stateSignature(state) {
      try {
        const g = getActiveGroupObj(state);
        return JSON.stringify({
          capUpdatedAt: state.capabilityTable && state.capabilityTable.updatedAt,
          capCount: ((state.capabilityTable || {}).models || []).length,
          head: g && g.hysteresis,
          members: g && g.currentMembers,
          locked: g && g.manualOrder && g.manualOrder.locked,
          nextRunAt: state.scheduler && state.scheduler.nextRunAt,
          inFlight: state.scheduler && state.scheduler.inFlight,
          cooldown: state.scheduler && state.scheduler.manualCooldownRemainingSeconds,
          gid: activeGroupId,
          filter: tableFilter,
          search: (document.getElementById("capSearch") || {}).value || "",
          sortKey: capSortKey,
          sortDir: capSortDir,
          extraAlive: extraFilters.alive,
          extraScored: extraFilters.scored,
        });
      } catch (e) { return String(Date.now()); }
    }
    function renderState(state, opts) {
      const force = Boolean(opts && opts.force);
      if (!force && !hasActiveEdit() && !document.hidden) {
        const sig = stateSignature(state);
        if (sig && sig === lastStateSig && latestState) { latestState = state; return; }
        lastStateSig = sig;
      }
      latestState = state;
      renderGroupSwitcher(state);

      const sched = state.scheduler;
      const schedPill = document.getElementById("schedPill");
      const light = schedPill ? schedPill.querySelector(".sched-light") : null;
      if (sched.inFlight) {
        if (light) light.classList.add("busy");
        schedPill.childNodes.forEach(n => { if (n.nodeType === 3) n.textContent = sched.inFlightDryRun ? "演练执行中" : "对账执行中"; });
      } else if (sched.nextRunAt) {
        if (light) light.classList.remove("busy");
        const txt = `下次 ${formatLocalTime(sched.nextRunAt, true)}（${formatRemaining(sched.nextRunAt)}）`;
        schedPill.childNodes.forEach(n => { if (n.nodeType === 3) n.textContent = txt; });
        schedPill.title = `间隔 ${sched.intervalHours} 小时 · 本地时间: ${formatLocalTime(sched.nextRunAt)} | UTC: ${sched.nextRunAt}`;
      } else {
        schedPill.childNodes.forEach(n => { if (n.nodeType === 3) n.textContent = `间隔 ${sched.intervalHours} 小时 · 下次待计算`; });
        schedPill.title = "";
      }
      const inf = document.getElementById("inflightPill");
      inf.style.display = "none";

      const cd = document.getElementById("cooldownPill");
      const btnRun = document.getElementById("btnRun");
      if (sched.manualCooldownRemainingSeconds > 0) {
        cd.style.display = "inline-flex";
        cd.className = "pill warn";
        cd.textContent = `手动冷却 ${Math.ceil(sched.manualCooldownRemainingSeconds)}s`;
        btnRun.disabled = true;
      } else {
        cd.style.display = "none";
        btnRun.disabled = false;
      }

      const activeGroup = getActiveGroupObj(state);
      const gid = activeGroup ? activeGroup.id : state.group.id;
      document.getElementById("activeGroupTitle").textContent = `当前组 · ${gid}`;

      const scopePill = document.getElementById("activeScopeRule");
      if (activeGroup && activeGroup.requiredInputModality) {
        scopePill.className = "pill mm";
        scopePill.textContent = `0费用 · text输出 · 含${activeGroup.requiredInputModality} · tools`;
      } else if (activeGroup && (activeGroup.excludeInputModalities || []).length) {
        scopePill.className = "pill txt";
        scopePill.textContent = `0费用 · text输出 · 仅纯文本(排除${activeGroup.excludeInputModalities.join(",")}) · tools`;
      } else {
        scopePill.className = "pill txt";
        scopePill.textContent = "0费用 · text输出 · 不限输入模态 · tools";
      }

      document.getElementById("providersEtag").textContent = `ETag ${state.group.providersEtag}`;
      showBanner("groupError", false, activeGroup ? activeGroup.providersError : state.group.providersError);

      const mo = (activeGroup && activeGroup.manualOrder) || state.manualOrder || {};
      const modePill = document.getElementById("orderModePill");
      const btnUnlock = document.getElementById("btnUnlockOrder");
      if (mo.locked) {
        modePill.className = "pill warn";
        modePill.textContent = "手工锁定排序（定时不可用时自动删除）";
        btnUnlock.style.display = "inline-block";
      } else {
        modePill.className = "pill ok";
        modePill.textContent = "自动评分排序";
        btnUnlock.style.display = "none";
      }

      const members = (activeGroup && activeGroup.currentMembers) || [];
      if (!dirtyByGroup[gid]) {
        draftMembersByGroup[gid] = [...members];
      }
      renderDraggableMembers();

      const cap = state.capabilityTable || {};
      const hyst = (activeGroup && activeGroup.hysteresis) || cap.hysteresis || {};
      const hystNeed = Number(state.config.reconciliation.head_hysteresis_cycles || 1);
      const hystCur = Number(hyst.consecutive_cycles ?? 0);
      const hystDots = Array.from({ length: Math.max(1, hystNeed) }, (_, i) =>
        `<span class="hyst-dot${i < hystCur ? " on" : ""}" aria-hidden="true"></span>`).join("");
      document.getElementById("hysteresisBar").innerHTML = `
        <span>组头: <strong class="mono">${esc(hyst.current_head || "-")}</strong></span>
        <span>挑战者（待确认）: <strong class="mono">${esc(hyst.pending_head || "无")}</strong></span>
        <span>连续周期进度: <strong>${hystCur} / ${hystNeed}</strong><span class="hyst-dots">${hystDots}</span></span>
      `;
      document.getElementById("capUpdated").textContent = cap.updatedAt ? `更新于 ${formatLocalTime(cap.updatedAt)}` : "尚未生成能力表";

      const allCols = cap.leaderboard_columns || {};
      const colKeys = Object.keys(allCols)
        .filter(k => !/^artificial_analysis@.+@\\d{4}-\\d{2}-\\d{2}$/.test(k))
        .sort();
      function formatColHeader(k) {
        const meta = allCols[k] || {};
        const src = meta.source || k.split("@")[0];
        const ver = meta.version || k.split("@").slice(1).join("@");
        const labels = {
          artificial_analysis: "AA 榜单",
          terminal_bench: "Terminal-Bench",
          lmarena_webdev: "LMArena WebDev",
        };
        const title = labels[src] || src;
        return `<th class="lb-th"><div>${esc(title)}</div><div class="lb-th-sub mono">${esc(ver || "-")}</div></th>`;
      }
      function sortableTh(label, key, cls) {
        const active = capSortKey === key;
        const arrow = active ? (capSortDir < 0 ? " ↓" : " ↑") : "";
        return `<th${cls ? ` class="${cls}"` : ""}><button type="button" class="th-sort-btn" data-sort-key="${esc(key)}" aria-label="按${esc(label)}排序">${esc(label)}${arrow}</button></th>`;
      }
      const head = document.getElementById("capTableHead");
      head.innerHTML = `
        ${sortableTh("组内#", "rank")}
        <th class="model-id-col">模型 ID / 来源</th>
        <th>模态 / 适用组</th>
        ${sortableTh("探活状态", "probe", "probe-col")}
        ${sortableTh("综合分", "score")}
        ${colKeys.map(formatColHeader).join("")}
        <th>操作</th>
      `;
      head.querySelectorAll("[data-sort-key]").forEach(btn => {
        btn.addEventListener("click", () => {
          const k = btn.dataset.sortKey;
          if (capSortKey === k) capSortDir = -capSortDir; else { capSortKey = k; capSortDir = -1; }
          lastStateSig = "";
          if (latestState) renderState(latestState, { force: true });
        });
      });

      const memberSet = new Set(members);
      const allRows = cap.models || [];
      const searchEl = document.getElementById("capSearch");
      const q = searchEl ? String(searchEl.value || "").trim().toLowerCase() : "";
      const chipCounts = { group: 0, all: allRows.length, members: 0, alive: 0, scored: 0 };
      allRows.forEach(r => {
        const elig = r.eligibleGroups || [state.group.id];
        if (elig.includes(gid)) chipCounts.group += 1;
        if (memberSet.has(r.id)) chipCounts.members += 1;
        if (r.probeStatus && r.probeStatus.alive) chipCounts.alive += 1;
        if (r.score !== null && r.score !== undefined) chipCounts.scored += 1;
      });
      document.querySelectorAll("#tableFilterChips .chip-btn").forEach(btn => {
        const f = btn.dataset.filter;
        const base = (btn.textContent || "").replace(/\\s*\\(\\d+\\)\\s*$/, "").trim();
        btn.textContent = `${base} (${chipCounts[f] ?? 0})`;
        btn.setAttribute("aria-pressed", btn.classList.contains("active") ? "true" : "false");
      });
      const rows = allRows.filter(r => {
        const elig = r.eligibleGroups || [state.group.id];
        if (q) {
          const hay = `${r.id || ""} ${r.source || ""}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        if (extraFilters.alive && !(r.probeStatus && r.probeStatus.alive)) return false;
        if (extraFilters.scored && (r.score === null || r.score === undefined)) return false;
        if (tableFilter === "group") return elig.includes(gid);
        if (tableFilter === "members") return memberSet.has(r.id);
        if (tableFilter === "alive") return Boolean(r.probeStatus && r.probeStatus.alive);
        if (tableFilter === "scored") return r.score !== null && r.score !== undefined;
        return true;
      }).sort((a, b) => {
        const rankOf = (x) => { const rm = x.ranksByGroup || {}; return (gid in rm) ? rm[gid] : x.rank; };
        let cmp = 0;
        if (capSortKey === "rank") {
          const av = rankOf(a), bv = rankOf(b);
          cmp = (av ?? 9999) - (bv ?? 9999);
          if (cmp === 0) cmp = (b.score ?? -1) - (a.score ?? -1);
        } else if (capSortKey === "probe") {
          const rankP = (x) => x.probeStatus && x.probeStatus.alive ? 0 : probeLabel(x.probeStatus).kind === "rate" ? 1 : probeLabel(x.probeStatus).kind === "skip" ? 2 : 3;
          cmp = rankP(a) - rankP(b);
          if (cmp === 0) cmp = (b.score ?? -1) - (a.score ?? -1);
        } else {
          const aScored = a.score !== null && a.score !== undefined;
          const bScored = b.score !== null && b.score !== undefined;
          if (aScored !== bScored) return aScored ? (capSortDir < 0 ? -1 : 1) : (capSortDir < 0 ? 1 : -1);
          if (aScored && a.score !== b.score) return capSortDir * (b.score - a.score) * -1 * -1 * (capSortDir < 0 ? 1 : -1) * (b.score - a.score) / Math.abs(b.score - a.score || 1) * 0 + (capSortDir < 0 ? (b.score - a.score) : (a.score - b.score));
          const aAlive = Boolean(a.probeStatus && a.probeStatus.alive);
          const bAlive = Boolean(b.probeStatus && b.probeStatus.alive);
          if (aAlive !== bAlive) return aAlive ? -1 : 1;
          return 0;
        }
        return capSortDir === 1 ? -cmp : cmp;
      });

      const body = document.getElementById("capTableBody");
      if (!rows.length) {
        body.innerHTML = `<tr><td colspan="${6 + colKeys.length}" class="muted">当前筛选下暂无候选模型。</td></tr>`;
      } else {
        body.innerHTML = rows.map(r => {
          const p = r.probeStatus || {};
          const reasonStr = String(p.reason || "unknown");
          let probeCellHtml = "";
          if (p.alive) {
            probeCellHtml = `<span class="pill ok">存活 (${esc(p.via || "magpie")})</span>`;
          } else if (reasonStr === "skipped_unscored") {
            probeCellHtml = `<span class="pill warn">跳过探活</span><div class="probe-detail">无榜单分</div>`;
          } else {
            const colonIdx = reasonStr.indexOf(":");
            const codePart = colonIdx > 0 ? reasonStr.slice(0, colonIdx) : reasonStr;
            const detailPart = colonIdx > 0 ? reasonStr.slice(colonIdx + 1) : "";
            const cls = reasonStr.includes("429") ? "warn" : "err";
            probeCellHtml = `<span class="pill ${cls}">失败 · ${esc(codePart)}</span>${detailPart ? `<div class="probe-detail">${esc(detailPart)}</div>` : ""}`;
          }
          const pl = probeLabel(p);
          const probeCellHtml2 = `<span class="pill ${esc(pl.cls)} probe-pill" title="${esc(pl.detail || p.reason || "")}">${esc(pl.text)}</span>`;
          const rowCls = pl.kind === "alive" ? "row-alive" : (pl.kind === "rate" ? "row-rate" : "row-failed");
          const caps = [
            r.supportsVision ? "vision" : "text-only",
            r.supportsTools ? "tools" : null,
            r.supportsReasoning ? "reasoning" : null,
          ].filter(Boolean).join(", ");
          const elig = r.eligibleGroups || [];
          const eligBadges = elig.map(eg => {
            const cls = eg === "free-loop" ? "mm" : "txt";
            return `<span class="pill ${cls}">${esc(eg)}</span>`;
          }).join(" ");
          const ranksMap = r.ranksByGroup || {};
          const groupRank = (gid in ranksMap) ? ranksMap[gid] : r.rank;
          const scores = r.scoresByVersion || {};
          const parts = splitModelId(r.id);
          const chanHtml = parts.prefix ? `<span class="channel-prefix">${esc(parts.prefix)}/</span>` : "";
          return `
            <tr class="${rowCls}">
              <td class="mono" data-label="组内#">${groupRank ?? "-"}</td>
              <td data-label="模型 ID">
                <div class="mono model-id-text">${chanHtml}${esc(parts.rest)}</div>
                <div class="muted" style="font-size:11.5px;">${esc(r.source)}${r.contextWindow ? ` · <span class="ctx-badge">ctx ${esc(r.contextWindow)}</span>` : ""}</div>
              </td>
              <td data-label="模态 / 适用组">
                <div>${esc(caps)}</div>
                <div style="margin-top:3px;display:flex;gap:4px;flex-wrap:wrap;">${eligBadges}</div>
              </td>
              <td class="probe-col" data-label="探活状态"><div class="probe-cell-inner">${probeCellHtml2}</div></td>
              <td class="mono score-cell" data-label="综合分">${fmtScore(r.score)}</td>
              ${colKeys.map(k => {
                const s = scores[k];
                const src = (allCols[k] && allCols[k].source) || k.split("@")[0];
                const mTag = s && s.matchedName === "manual_override" ? ' <span class="pill warn" style="font-size:10px;padding:0 4px;">手动</span>' : "";
                const main = s ? fmtScore(s.normalizedScore) : "-";
                const sub = s ? `<div class="score-raw">原始 ${esc(fmtRawScore(src, s.rawScore))}</div>` : "";
                const lbl = esc((allCols[k] && ({artificial_analysis:"AA",terminal_bench:"TB",lmarena_webdev:"LMArena"}[allCols[k].source] || allCols[k].source)) || src);
                return `<td class="mono score-cell" data-label="${lbl}">${s ? `${main}${mTag}${sub}` : "-"}</td>`;
              }).join("")}
              <td data-label="操作"><button type="button" class="mini-btn btn-edit-score" data-model-id="${esc(r.id)}" aria-label="编辑 ${esc(r.id)} 的手填分数">改分</button></td>
            </tr>
          `;
        }).join("");
      }

      if (state.lastReport && document.getElementById("planSummary").classList.contains("muted")) {
        renderPlan(state.lastReport);
      }

      // Sync config form only if not actively editing
      const activeTag = document.activeElement ? document.activeElement.id : "";
      if (!activeTag.startsWith("cfg")) {
        const c = state.config;
        document.getElementById("cfgInterval").value = c.magpie.interval_hours;
        document.getElementById("cfgHysteresis").value = c.reconciliation.head_hysteresis_cycles;
        document.getElementById("cfgAaWeight").value = c.scoring.sources.artificial_analysis.weight;
        document.getElementById("cfgAaMetric").value = c.scoring.sources.artificial_analysis.metric;
        document.getElementById("cfgTbWeight").value = c.scoring.sources.terminal_bench.weight;
        document.getElementById("cfgLmWeight").value = c.scoring.sources.lmarena_webdev.weight;
        document.getElementById("cfgNorm").value = c.scoring.normalization;
        document.getElementById("cfgPartial").value = c.scoring.partial_source_mode;
        document.getElementById("cfgCooldown").value = c.web.manual_cooldown_seconds;
        document.getElementById("cfgAaEnabled").checked = c.scoring.sources.artificial_analysis.enabled;
        document.getElementById("cfgTbEnabled").checked = c.scoring.sources.terminal_bench.enabled;
        document.getElementById("cfgLmEnabled").checked = c.scoring.sources.lmarena_webdev.enabled;
        document.getElementById("cfgKiloEnabled").checked = c.discovery.kilo_enabled;
        document.getElementById("cfgSyncTicks").checked = c.reconciliation.sync_provider_models;
        document.getElementById("cfgRequireScored").checked = c.scoring.require_scored !== false;
        const probe = c.probe || {};
        document.getElementById("cfgProbeProxyHost").value = probe.upstream_proxy_host || "";
        document.getElementById("cfgProbeProxyPort").value = probe.upstream_proxy_port || "";
        document.getElementById("cfgProbeProxyUser").value = probe.upstream_proxy_username || "";
        document.getElementById("cfgProbeProxyPass").value = probe.upstream_proxy_password || "";
        updateProbeProxyHint(probe);

        document.getElementById("cfgGroupSectionTitle").textContent = `2. 当前选中组过滤规则 (${gid})`;
        const grpCfg = (c.groups || []).find(g => g.id === gid) || {};
        if (grpCfg.required_input_modality === "image") {
          document.getElementById("cfgGroupInputModality").value = "require:image";
        } else if ((grpCfg.exclude_input_modalities || []).includes("image")) {
          document.getElementById("cfgGroupInputModality").value = "exclude:image";
        } else {
          document.getElementById("cfgGroupInputModality").value = "any";
        }
        document.getElementById("cfgGroupEnabled").checked = grpCfg.enabled !== false;
        document.getElementById("cfgEtag").textContent = state.configMeta.etag;
        updateWeightHint();
      }
    }

    function renderDraggableMembers() {
      const gid = activeGroupId;
      const draftMembers = draftMembersByGroup[gid] || [];
      const isDirty = Boolean(dirtyByGroup[gid]);
      const ol = document.getElementById("currentMembers");
      const btnReset = document.getElementById("btnResetOrder");
      const btnSave = document.getElementById("btnSaveOrder");
      btnReset.disabled = !isDirty;
      btnSave.disabled = !isDirty || draftMembers.length === 0;
      btnSave.title = isDirty ? "保存当前拖拽顺序并锁定" : "拖拽或用 ↑/↓ 调整顺序后可保存";

      if (!draftMembers.length) {
        ol.innerHTML = '<li class="muted">暂无成员</li>';
        return;
      }

      ol.innerHTML = draftMembers.map((m, idx) => `
        <li class="member-item${keyboardGrabIdx === idx ? " keyboard-grabbed" : ""}" draggable="true" data-idx="${idx}" tabindex="0" aria-label="第 ${idx + 1} 位成员 ${esc(m)}，按 Enter 拾起后用箭头键移动">
          <div class="member-left">
            <span class="drag-handle" title="拖拽排序，或聚焦后按 Enter 拾起">⋮⋮</span>
            <span class="muted">${idx + 1}.</span>
            <span>${esc(m)}</span>
            ${idx === 0 ? '<span class="pill ok">组头</span>' : ""}
            ${isDirty ? '<span class="pill warn">未保存</span>' : ""}
          </div>
          <div class="member-ops">
            <button type="button" class="mini-btn btn-move-member" data-idx="${idx}" data-delta="-1" aria-label="上移 ${esc(m)}" ${idx === 0 ? "disabled" : ""} title="上移">↑</button>
            <button type="button" class="mini-btn btn-move-member" data-idx="${idx}" data-delta="1" aria-label="下移 ${esc(m)}" ${idx === 0 ? "disabled" : ""} title="下移">↓</button>
          </div>
        </li>
      `).join("");

      ol.querySelectorAll(".btn-move-member").forEach(btn => {
        btn.addEventListener("click", () => moveMember(Number(btn.dataset.idx), Number(btn.dataset.delta)));
      });
      ol.querySelectorAll(".member-item").forEach(el => {
        el.addEventListener("keydown", (e) => {
          const idx = Number(el.dataset.idx);
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            keyboardGrabIdx = keyboardGrabIdx === idx ? null : idx;
            renderDraggableMembers();
            const next = ol.querySelector(`.member-item[data-idx="${keyboardGrabIdx ?? idx}"]`);
            if (next) next.focus();
          } else if ((e.key === "ArrowUp" || e.key === "ArrowDown") && keyboardGrabIdx !== null) {
            e.preventDefault();
            const delta = e.key === "ArrowUp" ? -1 : 1;
            moveMember(keyboardGrabIdx, delta);
            keyboardGrabIdx = Math.max(0, Math.min(draftMembers.length - 1, keyboardGrabIdx + delta));
            renderDraggableMembers();
            const next = ol.querySelector(`.member-item[data-idx="${keyboardGrabIdx}"]`);
            if (next) next.focus();
          } else if (e.key === "Escape" && keyboardGrabIdx !== null) {
            keyboardGrabIdx = null;
            renderDraggableMembers();
            const next = ol.querySelector(`.member-item[data-idx="${idx}"]`);
            if (next) next.focus();
          }
        });
      });

      ol.querySelectorAll(".member-item").forEach(el => {
        el.addEventListener("dragstart", (e) => {
          dragSourceIdx = Number(el.dataset.idx);
          el.classList.add("dragging");
          if (e.dataTransfer) {
            e.dataTransfer.effectAllowed = "move";
            e.dataTransfer.setData("text/plain", String(dragSourceIdx));
          }
        });
        el.addEventListener("dragend", () => {
          dragSourceIdx = null;
          ol.querySelectorAll(".member-item").forEach(x => x.classList.remove("dragging", "drop-target"));
        });
        el.addEventListener("dragover", (e) => {
          e.preventDefault();
          if (e.dataTransfer) e.dataTransfer.dropEffect = "move";
          el.classList.add("drop-target");
        });
        el.addEventListener("dragleave", () => {
          el.classList.remove("drop-target");
        });
        el.addEventListener("drop", (e) => {
          e.preventDefault();
          el.classList.remove("drop-target");
          const targetIdx = Number(el.dataset.idx);
          if (dragSourceIdx === null || dragSourceIdx === targetIdx) return;
          const [moved] = draftMembers.splice(dragSourceIdx, 1);
          draftMembers.splice(targetIdx, 0, moved);
          dirtyByGroup[gid] = true;
          renderDraggableMembers();
          if (latestState) renderGroupSwitcher(latestState);
        });
      });
    }

    function moveMember(idx, delta) {
      const gid = activeGroupId;
      const draftMembers = draftMembersByGroup[gid] || [];
      const target = idx + delta;
      if (target < 0 || target >= draftMembers.length) return;
      const [moved] = draftMembers.splice(idx, 1);
      draftMembers.splice(target, 0, moved);
      dirtyByGroup[gid] = true;
      renderDraggableMembers();
      if (latestState) renderGroupSwitcher(latestState);
    }

    async function saveManualOrder() {
      const gid = activeGroupId;
      const draftMembers = draftMembersByGroup[gid] || [];
      if (!latestState || !draftMembers.length) return;
      showBanner("orderBanner", true, `正在保存 ${gid} 手工排序到 SQLite 与 providers.json ...`);
      const res = await fetch("/api/group/order", {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "If-Match": latestState.group.providersEtag || ""
        },
        body: JSON.stringify({ groupId: gid, members: draftMembers })
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("orderBanner", false, data.error || "保存手工排序失败");
      } else {
        dirtyByGroup[gid] = false;
        const msg = data.written
          ? `已保存并锁定 ${gid} 手工排序；/v1/models 校验: ${data.verifyMessage}`
          : `${gid} 当前顺序已锁定到 SQLite（providers.json 无需重复写入）`;
        showBanner("orderBanner", data.postVerifyOnline !== false, msg);
        await refreshState();
        await refreshBackups();
      }
    }

    let pendingUnlock = false;
    async function unlockManualOrder() {
      const gid = activeGroupId;
      const res = await fetch(`/api/group/order?groupId=${encodeURIComponent(gid)}`, { method: "DELETE" });
      const data = await res.json();
      if (!res.ok) {
        showBanner("orderBanner", false, data.error || "解除锁定失败");
      } else {
        dirtyByGroup[gid] = false;
        showBanner("orderBanner", true, `已解除 ${gid} 手工锁定，并按当前能力表排名重排`);
        renderState(data, { force: true });
      }
    }

    function renderBackups(data) {
      latestBackups = data;
      const list = document.getElementById("backupList");
      const items = data.backups || [];
      if (!items.length) {
        list.innerHTML = '<div class="muted">state/backups/ 中暂无备份文件。</div>';
        return;
      }
      list.innerHTML = items.map(b => {
        const diffByGroup = b.diffByGroup || {};
        const groupEntries = Object.entries(b.membersByGroup || {});
        const summaryHtml = groupEntries.length
          ? groupEntries.map(([gid, gm]) => {
              const d = diffByGroup[gid] || {};
              const badge = d.sameAsCurrent ? '<span class="pill ok">一致</span>' : '<span class="pill warn">不同</span>';
              return `
                <div style="margin-top:5px;">
                  <strong class="mono">${esc(gid)}</strong> (${gm.length}) ${badge}
                  <div class="mono muted" style="font-size:11px;word-break:break-all;">${esc(gm.join(" -> "))}</div>
                </div>
              `;
            }).join("")
          : `<div class="mono" style="font-size:11.5px;word-break:break-all;">${esc((b.members || []).join(" -> "))}</div>`;

        return `
          <div class="backup-card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <strong class="mono">${esc(b.name)}</strong>
              <span class="muted">${esc(formatLocalTime(b.modifiedAt))}</span>
            </div>
            ${summaryHtml}
            <div style="margin-top:8px;">
              <button type="button" class="danger btn-rollback" data-backup-name="${esc(b.name)}" ${!b.valid ? "disabled" : ""}>回滚到此快照</button>
            </div>
            <div class="confirm-box rollback-confirm" style="display:none;margin-top:8px;" role="alertdialog" aria-label="确认回滚到此快照">
              <div><strong>确认回滚到此快照？</strong></div>
              <div class="muted" style="font-size:12px;margin-top:4px;">
                <div>快照: <span class="mono">${esc(b.name)}</span> · ${esc(formatLocalTime(b.modifiedAt))}</div>
                ${summaryHtml}
                <div style="margin-top:4px;">回滚将用该快照覆盖当前 providers.json（先备份当前状态），并校验 /v1/models 在线。</div>
              </div>
              <div class="actions" style="margin-top:8px;">
                <button type="button" class="danger btn-confirm-rollback" data-backup-name="${esc(b.name)}">确认回滚</button>
                <button type="button" class="btn-cancel-rollback">取消</button>
              </div>
            </div>
          </div>
        `;
      }).join("");
      list.querySelectorAll(".btn-rollback").forEach(btn => {
        btn.addEventListener("click", () => {
          const card = btn.closest(".backup-card");
          const box = card ? card.querySelector(".rollback-confirm") : null;
          if (box) { box.style.display = "block"; const c = box.querySelector(".btn-confirm-rollback"); if (c) c.focus(); }
        });
      });
      list.querySelectorAll(".btn-cancel-rollback").forEach(btn => {
        btn.addEventListener("click", () => {
          const card = btn.closest(".backup-card");
          const box = card ? card.querySelector(".rollback-confirm") : null;
          if (box) box.style.display = "none";
          const orig = card ? card.querySelector(".btn-rollback") : null;
          if (orig) orig.focus();
        });
      });
      list.querySelectorAll(".btn-confirm-rollback").forEach(btn => {
        btn.addEventListener("click", () => rollback(btn.dataset.backupName));
      });
    }

    async function refreshState() {
      const res = await fetch("/api/state");
      if (res.ok) renderState(await res.json());
    }

    async function refreshBackups() {
      const res = await fetch("/api/backups");
      if (res.ok) renderBackups(await res.json());
    }

    async function trigger(endpoint) {
      showBanner("actionBanner", true, "正在执行...");
      const res = await fetch(endpoint, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showBanner("actionBanner", false, data.error || "执行失败");
      } else {
        showBanner("actionBanner", true, data.dry_run ? "Dry-Run 演练完成" : (data.written ? "已原子更新 providers.json 并验证在线" : "与当前配置一致，跳过写入"));
        renderPlan(data);
      }
      await refreshState();
      await refreshBackups();
    }

    async function rollback(name) {
      if (!latestBackups) return;
      showBanner("bakBanner", true, "正在回滚 " + name + " ...");
      const res = await fetch("/api/rollback", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "If-Match": latestBackups.providersEtag || ""
        },
        body: JSON.stringify({ backupName: name })
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("bakBanner", false, data.error || "回滚失败");
      } else {
        Object.keys(dirtyByGroup).forEach(k => { dirtyByGroup[k] = false; });
        showBanner("bakBanner", Boolean(data.postVerifyOnline), `已从 ${data.restoredFrom} 回滚；/v1/models 校验: ${data.verifyMessage}`);
      }
      await refreshState();
      await refreshBackups();
    }

    document.getElementById("btnSaveOrder").addEventListener("click", saveManualOrder);
    document.getElementById("btnResetOrder").addEventListener("click", () => {
      const gid = activeGroupId;
      const grp = getActiveGroupObj(latestState);
      dirtyByGroup[gid] = false;
      draftMembersByGroup[gid] = [...((grp && grp.currentMembers) || [])];
      showBanner("orderBanner", true, "");
      renderDraggableMembers();
      if (latestState) renderGroupSwitcher(latestState);
    });
    document.getElementById("btnUnlockOrder").addEventListener("click", () => {
      const box = document.getElementById("unlockConfirmBox");
      box.style.display = "block";
      document.getElementById("btnConfirmUnlock").focus();
    });
    document.getElementById("btnCancelUnlock").addEventListener("click", () => {
      document.getElementById("unlockConfirmBox").style.display = "none";
      document.getElementById("btnUnlockOrder").focus();
    });
    document.getElementById("btnConfirmUnlock").addEventListener("click", async () => {
      document.getElementById("unlockConfirmBox").style.display = "none";
      await unlockManualOrder();
    });
    document.getElementById("btnPlan").addEventListener("click", () => trigger("/api/plan"));
    document.getElementById("btnRun").addEventListener("click", () => trigger("/api/run"));
    document.getElementById("btnRefreshBackups").addEventListener("click", refreshBackups);

    document.querySelectorAll("#tableFilterChips .chip-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        const f = btn.dataset.filter;
        if (f === "alive" || f === "scored") {
          extraFilters[f] = !extraFilters[f];
          btn.classList.toggle("active", extraFilters[f]);
          btn.setAttribute("aria-pressed", extraFilters[f] ? "true" : "false");
        } else {
          tableFilter = f;
          document.querySelectorAll("#tableFilterChips .chip-btn[data-filter='group'], #tableFilterChips .chip-btn[data-filter='all'], #tableFilterChips .chip-btn[data-filter='members']").forEach(b => b.classList.remove("active"));
          btn.classList.add("active");
        }
        lastStateSig = "";
        if (latestState) renderState(latestState, { force: true });
      });
    });
    const capSearchEl = document.getElementById("capSearch");
    if (capSearchEl) {
      capSearchEl.addEventListener("input", () => {
        lastStateSig = "";
        if (latestState) renderState(latestState, { force: true });
      });
    }
    document.getElementById("capTableBody").addEventListener("click", (e) => {
      const btn = e.target.closest(".btn-edit-score");
      if (!btn) return;
      openScoreEditor(btn.dataset.modelId, btn);
    });

    document.getElementById("cfgForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!latestState) return;
      const payload = {
        interval_hours: Number(document.getElementById("cfgInterval").value),
        head_hysteresis_cycles: Number(document.getElementById("cfgHysteresis").value),
        artificial_analysis_weight: Number(document.getElementById("cfgAaWeight").value),
        artificial_analysis_metric: document.getElementById("cfgAaMetric").value,
        terminal_bench_weight: Number(document.getElementById("cfgTbWeight").value),
        lmarena_webdev_weight: Number(document.getElementById("cfgLmWeight").value),
        normalization: document.getElementById("cfgNorm").value,
        partial_source_mode: document.getElementById("cfgPartial").value,
        manual_cooldown_seconds: Number(document.getElementById("cfgCooldown").value),
        artificial_analysis_enabled: document.getElementById("cfgAaEnabled").checked,
        terminal_bench_enabled: document.getElementById("cfgTbEnabled").checked,
        lmarena_webdev_enabled: document.getElementById("cfgLmEnabled").checked,
        kilo_enabled: document.getElementById("cfgKiloEnabled").checked,
        sync_provider_models: document.getElementById("cfgSyncTicks").checked,
        require_scored: document.getElementById("cfgRequireScored").checked,
        upstream_proxy_host: document.getElementById("cfgProbeProxyHost").value.trim(),
        upstream_proxy_port: Number(document.getElementById("cfgProbeProxyPort").value || 0),
        upstream_proxy_username: document.getElementById("cfgProbeProxyUser").value.trim(),
        upstream_proxy_password: document.getElementById("cfgProbeProxyPass").value,
        group_patch: (() => {
          const mode = document.getElementById("cfgGroupInputModality").value;
          return {
            id: activeGroupId,
            required_input_modality: mode === "require:image" ? "image" : "",
            exclude_input_modalities: mode === "exclude:image" ? ["image"] : [],
            enabled: document.getElementById("cfgGroupEnabled").checked,
          };
        })(),
      };
      const res = await fetch("/api/config", {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "If-Match": latestState.configMeta.etag
        },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("cfgBanner", false, data.error || "保存失败");
      } else {
        showBanner("cfgBanner", true, `配置已保存，调度间隔 ${data.config.magpie.interval_hours} 小时并唤醒调度器`);
        renderState(data);
      }
    });

    document.querySelectorAll(".tab-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
        document.querySelectorAll(".tab-pane").forEach(p => p.classList.remove("active"));
        btn.classList.add("active");
        document.getElementById("tab-" + btn.dataset.tab).classList.add("active");
        if (btn.dataset.tab === "backups") refreshBackups();
      });
    });

    const es = new EventSource("/api/events");
    ["cycle_started", "stage", "discovery_done", "leaderboard_done", "probe_result", "cycle_finished", "cycle_error", "config_updated", "rollback_completed", "manual_order_updated", "manual_order_unlocked", "manual_scores_updated", "radar_updated", "radar_provider_connected", "radar_provider_removed", "radar_probe_done"].forEach(ev => {
      es.addEventListener(ev, (msg) => {
        appendLog(summarizeEvent(ev, msg.data));
        if (ev === "cycle_finished" || ev === "config_updated" || ev === "rollback_completed" || ev === "manual_order_updated" || ev === "manual_order_unlocked" || ev === "manual_scores_updated" || ev === "radar_provider_connected" || ev === "radar_provider_removed") {
          refreshState();
        }
        if ((ev === "radar_updated" || ev === "radar_provider_connected" || ev === "radar_provider_removed" || ev === "radar_probe_done") && activeView === "radar") {
          refreshRadar(false);
        }
      });
    });
    ["cfgAaWeight", "cfgTbWeight", "cfgLmWeight"].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", updateWeightHint);
    });
    ["cfgProbeProxyHost", "cfgProbeProxyPort", "cfgProbeProxyUser"].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("input", () => updateProbeProxyHint());
    });
    document.getElementById("drawerOverlay").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && drawerKind) closeDrawer();
    }, true);

    let activeView = "groups";
    let latestUsage = null;

    function fmtNum(n) {
      return Number(n || 0).toLocaleString("zh-CN");
    }

    function fmtCny(val) {
      if (val === null || val === undefined) return '<span class="muted">未定价</span>';
      return `<span class="cost-cny">${esc(fmtCnyAmount(val))}</span>`;
    }

    function switchMainView(view) {
      activeView = view;
      document.querySelectorAll("#viewSwitcher .scope-btn").forEach(b => {
        b.classList.toggle("active", b.dataset.view === view);
      });
      document.getElementById("groupsWorkspace").style.display = view === "groups" ? "" : "none";
      document.getElementById("usageWorkspace").classList.toggle("active", view === "usage");
      document.getElementById("radarWorkspace").classList.toggle("active", view === "radar");
      document.getElementById("groupSwitcher").style.display = view === "groups" ? "" : "none";
      if (view === "usage") refreshUsage();
      if (view === "radar") refreshRadar(false);
    }

    async function refreshUsage(selectedDate = null) {
      const sel = document.getElementById("usageDateSelect");
      const targetDate = selectedDate || sel.value || "";
      const qs = targetDate ? `?date=${encodeURIComponent(targetDate)}` : "";
      const res = await fetch("/api/usage" + qs, { cache: "no-store" });
      if (!res.ok) return;
      const data = await res.json();
      renderUsage(data);
    }

    function renderUsage(data) {
      latestUsage = data;
      const sel = document.getElementById("usageDateSelect");
      const dates = data.availableDates && data.availableDates.length ? data.availableDates : [data.date];
      sel.innerHTML = dates.map(d => `<option value="${esc(d)}">${esc(d)}</option>`).join("");
      if (data.date) sel.value = data.date;

      const fxEl = document.getElementById("usageFxInput");
      if (document.activeElement !== fxEl) {
        fxEl.value = data.usdToCny ?? 7.25;
      }

      if (data.pricingFetchError) {
        showBanner("usageBanner", false, `DeepSeek 官方价刷新异常: ${data.pricingFetchError}`);
      } else {
        showBanner("usageBanner", true, "");
      }

      document.getElementById("officialPricingMeta").textContent = data.officialPricingUpdatedAt
        ? `官方价最近更新: ${formatLocalTime(data.officialPricingUpdatedAt)}`
        : "尚未缓存官方价";

      const s = data.summary || {};
      document.getElementById("usageKpis").innerHTML = `
        <div class="kpi-card">
          <div class="kpi-label">当日免费组请求数</div>
          <div class="kpi-value">${fmtNum(s.matchedRequests)}</div>
          <div class="kpi-sub">含探活 ${fmtNum(s.totalProbeCalls)} 次 · 合并 ${fmtNum(s.modelCount)} 个模型</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">当日总 Token 消耗</div>
          <div class="kpi-value">${fmtNum(s.totalTokens)}</div>
          <div class="kpi-sub">输入 ${fmtNum(s.totalInputTokens)} / 缓存读 ${fmtNum(s.totalCacheReadTokens)} / 输出 ${fmtNum(s.totalOutputTokens)}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">已定价折算人民币（CNY）</div>
          <div class="kpi-value" style="color:var(--teal);">${esc(fmtCnyAmount(s.totalCostCny || 0))}</div>
          <div class="kpi-sub">汇率 1 USD = ${esc(data.usdToCny)} CNY</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">未配置官方单价模型</div>
          <div class="kpi-value" style="color:${s.unpricedCount ? 'var(--warn-fg)' : 'var(--ok-fg)'};">${fmtNum(s.unpricedCount)}</div>
          <div class="kpi-sub">${s.unpricedCount ? "点击下方“立即补全”定位" : "全部模型均已计价"}</div>
        </div>
      `;

      const unpriced = (data.models || []).filter(m => m.costCny === null || m.costCny === undefined);
      const alertEl = document.getElementById("unpricedAlert");
      if (alertEl) {
        if (unpriced.length) {
          alertEl.style.display = "flex";
          alertEl.innerHTML = `<span>⚠ 有 ${unpriced.length} 个模型未配置官方单价：${esc(unpriced.map(m => m.displayName || m.canonicalKey).join("、"))}</span><button type="button" class="mini-btn" id="btnLocateUnpriced">立即补全</button>`;
          const lb = document.getElementById("btnLocateUnpriced");
          if (lb) lb.addEventListener("click", () => {
            const first = unpriced[0];
            editModelPrice(first.canonicalKey, lb);
          });
        } else {
          alertEl.style.display = "none";
          alertEl.innerHTML = "";
        }
      }

      const body = document.getElementById("usageTableBody");
      const rows = data.models || [];
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="9" class="muted">该日期暂无 free-loop / free-text-loop 用量记录。</td></tr>';
        return;
      }
      body.innerHTML = rows.map(m => {
        const chans = m.channels || [];
        const chHtml = chans.map(c =>
          `<li><span class="mono">${esc(c.channelId)}</span>: ${fmtNum(c.calls)}次, ${fmtNum(c.totalTokens)} tokens${c.costCny !== null ? `, ${esc(fmtCnyAmount(c.costCny))}` : ""}</li>`
        ).join("");
        const chanDetails = chans.length > 1
          ? `<details class="channel-details"><summary>查看 ${chans.length} 个渠道明细</summary><ul class="channel-list">${chHtml}</ul></details>`
          : (chans.length === 1 ? `<div class="muted" style="font-size:11px;">单渠道 · ${esc(chans[0].channelId)}</div>` : "");
        const timeNote = (m.offpeakCalls || m.peakCalls) && m.priceRule && m.priceRule.timeSchedule === "deepseek_peak_bj"
          ? `<div class="muted" style="font-size:11px;">高峰 ${fmtNum(m.peakCalls)}次 · 空闲 ${fmtNum(m.offpeakCalls)}次</div>`
          : "";
        const r = m.priceRule || {};
        const curSym = r.currency === "CNY" ? "¥" : "$";
        const hasRule = r && (r.inputPer1M !== undefined || r.outputPer1M !== undefined);
        const priceHtml = hasRule
          ? `<div class="price-lines"><div class="pl"><span>输入单价</span><span class="mono">${curSym}${esc(r.inputPer1M ?? "-")} /百万</span></div><div class="pl"><span>缓存读单价</span><span class="mono">${curSym}${esc(r.cacheReadPer1M ?? "-")} /百万</span></div><div class="pl"><span>输出单价</span><span class="mono">${curSym}${esc(r.outputPer1M ?? "-")} /百万</span></div></div>`
          : `<div style="font-size:12px;">${esc(m.priceSummary || "未配置官方单价")}</div>`;
        return `
          <tr>
            <td>
              <div><strong>${esc(m.displayName)}</strong> <span class="pill">${esc(m.vendor)}</span></div>
              <div class="mono muted" style="font-size:11.5px;">${esc(m.canonicalKey)}</div>
              ${chanDetails}
            </td>
            <td class="mono">${fmtNum(m.calls)}${m.probeCalls ? `<div class="muted" style="font-size:11px;">含探活 ${fmtNum(m.probeCalls)}</div>` : ""}</td>
            <td class="mono">${fmtNum(m.inputTokens)}</td>
            <td class="mono">${fmtNum(m.cacheReadTokens)}</td>
            <td class="mono">${fmtNum(m.outputTokens)}${m.reasoningTokens ? `<div class="muted" style="font-size:11px;">推理 ${fmtNum(m.reasoningTokens)}</div>` : ""}</td>
            <td class="mono"><strong>${fmtNum(m.totalTokens)}</strong></td>
            <td>
              ${priceHtml}
              ${timeNote}
            </td>
            <td>${fmtCny(m.costCny)}</td>
            <td><button type="button" class="mini-btn btn-edit-price" data-canonical-key="${esc(m.canonicalKey)}" aria-label="编辑 ${esc(m.displayName)} 的单价">编辑单价</button></td>
          </tr>
        `;
      }).join("");
      body.querySelectorAll(".btn-edit-price").forEach(btn => {
        btn.addEventListener("click", () => editModelPrice(btn.dataset.canonicalKey, btn));
      });
    }

    function editModelPrice(canonicalKey, triggerEl) {
      if (!latestUsage) return;
      const m = (latestUsage.models || []).find(x => x.canonicalKey === canonicalKey);
      if (!m) return;
      const r = m.priceRule || {};
      document.getElementById("prKey").value = m.canonicalKey;
      document.getElementById("prDisplayName").value = r.displayName || m.displayName || m.canonicalKey;
      document.getElementById("prVendor").value = r.vendor || (m.vendor === "未指定" ? "" : m.vendor);
      document.getElementById("prCurrency").value = r.currency || "USD";
      document.getElementById("prIn").value = r.inputPer1M ?? 0;
      document.getElementById("prCache").value = r.cacheReadPer1M ?? 0;
      document.getElementById("prOut").value = r.outputPer1M ?? 0;
      document.getElementById("prIsFree").checked = Boolean(r.isFree);
      openDrawer("pricing", triggerEl);
    }

    document.querySelectorAll("#viewSwitcher .scope-btn").forEach(btn => {
      btn.addEventListener("click", () => switchMainView(btn.dataset.view));
    });
    document.getElementById("usageDateSelect").addEventListener("change", () => refreshUsage());
    document.getElementById("btnRefreshUsage").addEventListener("click", () => refreshUsage());
    document.getElementById("btnRefreshOfficialPricing").addEventListener("click", async () => {
      const res = await fetch("/api/usage/refresh-pricing", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ date: document.getElementById("usageDateSelect").value || null }),
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("usageBanner", false, data.error || "刷新官方价失败");
      } else {
        renderUsage(data);
        showBanner("usageBanner", true, "已从官方页面刷新 DeepSeek 定价并重算");
      }
    });
    document.getElementById("btnSaveFx").addEventListener("click", async () => {
      const fx = Number(document.getElementById("usageFxInput").value);
      const res = await fetch("/api/usage/pricing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ usdToCny: fx, date: document.getElementById("usageDateSelect").value || null }),
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("usageBanner", false, data.error || "保存汇率失败");
      } else {
        renderUsage(data);
        showBanner("usageBanner", true, `汇率已更新为 1 USD = ${data.usdToCny} CNY`);
      }
    });
    document.getElementById("pricingForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const payload = {
        date: document.getElementById("usageDateSelect").value || null,
        canonicalKey: document.getElementById("prKey").value.trim(),
        displayName: document.getElementById("prDisplayName").value.trim(),
        vendor: document.getElementById("prVendor").value.trim() || "自定义",
        currency: document.getElementById("prCurrency").value,
        inputPer1M: Number(document.getElementById("prIn").value),
        cacheReadPer1M: Number(document.getElementById("prCache").value),
        outputPer1M: Number(document.getElementById("prOut").value),
        isFree: document.getElementById("prIsFree").checked,
      };
      const res = await fetch("/api/usage/pricing", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("usageBanner", false, data.error || "保存官方单价失败");
      } else {
        renderUsage(data);
        showBanner("usageBanner", true, `已保存 ${payload.canonicalKey} 的官方单价并重算当日金额`);
      }
    });

    let editingScoreModelId = null;

    function openScoreEditor(modelId, triggerEl) {
      editingScoreModelId = modelId;
      document.getElementById("scoreEditorTitle").textContent = `手填榜单原始分 · ${modelId}`;
      showBanner("scoreEditorBanner", true, "");
      const overrides = (latestState && latestState.manualScores && latestState.manualScores[modelId]) || {};
      document.getElementById("seAa").value = overrides.artificial_analysis ?? "";
      document.getElementById("seTb").value = overrides.terminal_bench ?? "";
      document.getElementById("seLm").value = overrides.lmarena_webdev ?? "";
      openDrawer("score", triggerEl);
    }

    async function saveScoreOverrides(scoresMap) {
      if (!editingScoreModelId) return;
      const res = await fetch("/api/capability/scores", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ modelId: editingScoreModelId, scores: scoresMap }),
      });
      const data = await res.json();
      if (!res.ok) {
        showBanner("scoreEditorBanner", false, data.error || "保存手填分数失败");
        return;
      }
      renderState(data);
      const info = data.scoreUpdateResult || {};
      const parts = ["已保存手填分数并重算综合分"];
      if ((info.updatedGroups || []).length) {
        parts.push(`已重排未锁定分组: ${info.updatedGroups.join(", ")}`);
      }
      if ((info.skippedLockedGroups || []).length) {
        parts.push(`已保持手工锁定分组不变: ${info.skippedLockedGroups.join(", ")}（点“恢复自动评分排序”后生效）`);
      }
      showBanner("scoreEditorBanner", true, parts.join("；"));
    }

    document.getElementById("scoreEditorForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const valOrNull = (id) => {
        const v = document.getElementById(id).value.trim();
        return v === "" ? null : Number(v);
      };
      await saveScoreOverrides({
        artificial_analysis: valOrNull("seAa"),
        terminal_bench: valOrNull("seTb"),
        lmarena_webdev: valOrNull("seLm"),
      });
    });
    document.getElementById("btnClearScores").addEventListener("click", async () => {
      document.getElementById("seAa").value = "";
      document.getElementById("seTb").value = "";
      document.getElementById("seLm").value = "";
      await saveScoreOverrides({
        artificial_analysis: null,
        terminal_bench: null,
        lmarena_webdev: null,
      });
    });
    document.getElementById("btnCloseScoreEditor").addEventListener("click", () => {
      editingScoreModelId = null;
      closeDrawer();
    });
    const btnClosePricing = document.getElementById("btnClosePricingEditor");
    if (btnClosePricing) btnClosePricing.addEventListener("click", closeDrawer);

    let latestRadar = null;
    let radarFilter = "all";
    const draftKeyByProvider = {};
    const draftUrlByProvider = {};
    const expandedRadarProviders = new Set();
    const keyEditorOpenByProvider = new Set();
    const cardBannerByProvider = {};

    function onRadarDetailsToggle(pid, isOpen) {
      if (isOpen) expandedRadarProviders.add(pid);
      else expandedRadarProviders.delete(pid);
    }

    function setCardBanner(pid, ok, text) {
      if (!text) delete cardBannerByProvider[pid];
      else cardBannerByProvider[pid] = { ok: Boolean(ok), text: String(text) };
      const el = document.getElementById(`rcb-${pid}`);
      if (!el) return;
      if (!text) {
        el.className = "radar-card-banner";
        el.textContent = "";
      } else {
        el.className = "radar-card-banner show " + (ok ? "ok" : "err");
        el.textContent = text;
      }
    }

    function updateRadarCardButtons(pid) {
      const p = (latestRadar && latestRadar.providers || []).find(x => x.id === pid);
      const canAct = Boolean((p && p.connected) || (draftKeyByProvider[pid] || "").trim());
      document.querySelectorAll(".js-probe-btn").forEach(btn => {
        if (btn.dataset.pid === pid) btn.disabled = !canAct;
      });
      document.querySelectorAll(".js-connect-btn").forEach(btn => {
        if (btn.dataset.pid === pid) btn.disabled = !canAct;
      });
    }

    function onRadarKeyInput(pid, value) {
      draftKeyByProvider[pid] = value;
      updateRadarCardButtons(pid);
    }

    function onRadarUrlInput(pid, value) {
      draftUrlByProvider[pid] = value;
    }

    function toggleRadarKeyEditor(pid) {
      if (keyEditorOpenByProvider.has(pid)) keyEditorOpenByProvider.delete(pid);
      else keyEditorOpenByProvider.add(pid);
      renderRadarList();
    }

    function radarCardBadge(p) {
      const ov = p.userOverride;
      if (ov && ov.cardStatus === "no_card") {
        return { cls: "ok", text: "实测免卡" };
      }
      if (ov && ov.cardStatus === "card_required") {
        return { cls: "err", text: "实测需卡" };
      }
      const up = p.upstreamCardStatus || "unknown";
      const lbl = p.upstreamAccessLabel || "";
      if (up === "no_card") return { cls: "ok", text: `上游免卡${lbl && lbl !== "免卡" ? " · " + lbl : ""}` };
      if (up === "card_required") return { cls: "err", text: `上游需卡${lbl && lbl !== "需绑卡" ? " · " + lbl : ""}` };
      return { cls: "warn", text: lbl || "未标注" };
    }

    async function refreshRadar(forceRefresh = false) {
      const btn = document.getElementById("btnRefreshRadar");
      if (forceRefresh) {
        btn.disabled = true;
        btn.textContent = "拉取双源中...";
      }
      try {
        const res = forceRefresh
          ? await fetch("/api/radar/refresh", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
          : await fetch("/api/radar", { cache: "no-store" });
        const data = await res.json();
        if (!res.ok) {
          showBanner("radarBanner", false, data.error || "加载雷达清单失败");
          return;
        }
        renderRadar(data);
        if (forceRefresh) {
          const errs = data.fetchErrors || [];
          showBanner("radarBanner", errs.length === 0, errs.length ? `已刷新（部分源异常: ${errs.join(" | ")}）` : `已刷新双源清单，共 ${data.summary.total} 个平台`);
        }
      } catch (err) {
        showBanner("radarBanner", false, `网络异常: ${err}`);
      } finally {
        btn.disabled = false;
        btn.textContent = "立即刷新双源清单";
      }
    }

    function renderRadar(data) {
      latestRadar = data;
      document.getElementById("radarUpdated").textContent = data.fetchedAt
        ? `上次同步 ${formatLocalTime(data.fetchedAt)} · 周期 ${data.refreshIntervalHours}h`
        : "尚未同步";
      const s = data.summary || {};
      document.getElementById("radarKpis").innerHTML = `
        <div class="kpi-card">
          <div class="kpi-label">收录平台总数</div>
          <div class="kpi-value">${fmtNum(s.total)}</div>
          <div class="kpi-sub">双源按规范 ID 合并去重</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">已接入 magpie</div>
          <div class="kpi-value" style="color:#1d4ed8;">${fmtNum(s.connected)}</div>
          <div class="kpi-sub">按域名与别名表高亮</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">免卡可用</div>
          <div class="kpi-value" style="color:#15803d;">${fmtNum(s.noCard)}</div>
          <div class="kpi-sub">含实测覆盖标注</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">需绑卡 / 待核实</div>
          <div class="kpi-value" style="color:${s.cardRequired ? "#b91c1c" : "#b45309"};">${fmtNum(s.cardRequired)} / ${fmtNum(s.unknown)}</div>
          <div class="kpi-sub">可随时切换每行免卡状态</div>
        </div>
      `;
      if ((data.fetchErrors || []).length && !document.getElementById("radarBanner").classList.contains("show")) {
        showBanner("radarBanner", false, `部分源拉取异常: ${data.fetchErrors.join(" | ")}`);
      }
      renderRadarList();
    }

    function renderRadarList() {
      const box = document.getElementById("radarList");
      if (!latestRadar) return;
      const kw = (document.getElementById("radarSearchInput").value || "").trim().toLowerCase();
      const rows = (latestRadar.providers || []).filter(p => {
        if (radarFilter === "no_card" && p.effectiveCardStatus !== "no_card") return false;
        if (radarFilter === "hide_card_req" && p.effectiveCardStatus === "card_required") return false;
        if (radarFilter === "connected" && !p.connected) return false;
        if (radarFilter === "unconnected" && p.connected) return false;
        if (!kw) return true;
        if (String(p.name || "").toLowerCase().includes(kw)) return true;
        if (String(p.id || "").toLowerCase().includes(kw)) return true;
        if (String(p.baseUrl || "").toLowerCase().includes(kw)) return true;
        return (p.models || []).some(m => String(m.id || "").toLowerCase().includes(kw));
      });
      if (!rows.length) {
        box.innerHTML = '<div class="muted">当前筛选下暂无匹配平台。</div>';
        return;
      }
      box.innerHTML = rows.map(p => {
        const cb = radarCardBadge(p);
        const curSel = p.userOverride ? p.userOverride.cardStatus : "follow_upstream";
        const curNote = p.userOverride ? (p.userOverride.note || "") : "";
        const srcBadges = (p.sources || []).map(src => `<span class="pill">${esc(src)}</span>`).join(" ");
        const connBadge = p.connected
          ? `<span class="pill mm">已接入 · ${esc(p.magpieProviderId)}</span>${p.hasKey ? ' <span class="pill ok">Key 已配置</span>' : ""}`
          : '<span class="pill">未接入</span>';
        const signupBtn = p.signupUrl
          ? `<a class="radar-link-btn" href="${esc(p.signupUrl)}" target="_blank" rel="noopener noreferrer">去注册 / 申请 Key ↗</a>`
          : "";
        const draftKey = draftKeyByProvider[p.id] || "";
        const draftUrl = (p.id in draftUrlByProvider) ? draftUrlByProvider[p.id] : (p.magpieChatUrl || p.baseUrl || "");
        const canAct = Boolean(p.connected || draftKey.trim());
        const probeDisabled = canAct ? "" : 'disabled title="请先在当前卡片填入 API Key"';
        const showKeyBar = !p.connected || keyEditorOpenByProvider.has(p.id);
        const needUrlInput = !p.baseUrl || keyEditorOpenByProvider.has(p.id);
        const cardBanner = cardBannerByProvider[p.id] || null;
        const modelRows = (p.models || []).map(m => {
          const pr = m.probeResult || null;
          let prHtml = '<span class="muted">未探测</span>';
          if (pr) {
            if (pr.alive) {
              prHtml = `<span class="pill ok">存活 (${esc(pr.via || "magpie")})</span>`;
            } else if (pr.reason === "skipped_unscored") {
              prHtml = '<span class="pill warn">跳过探活（无榜分）</span>';
            } else {
              prHtml = `<span class="pill err" title="${esc(pr.reason || "")}">失败: ${esc(String(pr.reason || "").slice(0, 32))}</span>`;
            }
          }
          const scoreTip = (m.matchedScores || []).map(ms => `${ms.source}: ${ms.rawScore}`).join(" · ");
          let scoreHtml = "-";
          if (m.scored && m.score !== null && m.score !== undefined) {
            const normTag = m.scoreSource === "normalized_match" ? ' <span class="muted" style="font-size:11px;">(关联)</span>' : "";
            scoreHtml = `<strong class="mono" title="${esc(scoreTip)}">${esc(m.score)}</strong>${normTag}`;
          } else if (pr) {
            scoreHtml = '<span class="muted">无榜分</span>';
          }
          const grpBadges = (m.inGroups || []).map(g => `<span class="pill ${g === "free-loop" ? "mm" : "txt"}">${esc(g)}</span>`).join(" ");
          const tickBadge = m.tickedInMagpie ? '<span class="pill ok">已勾选</span>' : "";
          const connectCellHtml = m.tickedInMagpie
            ? '<span class="pill ok">已接入</span>'
            : `<button type="button" class="mini-btn primary js-connect-btn" data-pid="${esc(p.id)}" ${probeDisabled} onclick="connectRadarModel('${esc(p.id)}', '${esc(m.id)}')">接入</button>`;
          return `
            <tr>
              <td><div class="mono">${esc(m.id)}</div></td>
              <td class="mono">${esc(m.contextWindow || "-")}</td>
              <td>${esc((m.modalities || []).join(", ") || "-")}</td>
              <td><div style="display:flex;gap:4px;flex-wrap:wrap;">${tickBadge}${grpBadges || (tickBadge ? "" : '<span class="muted">-</span>')}</div></td>
              <td>${prHtml}</td>
              <td class="mono">${scoreHtml}</td>
              <td>
                <div class="radar-row-ops">
                  <button type="button" class="mini-btn js-probe-btn" data-pid="${esc(p.id)}" ${probeDisabled} onclick="probeRadarTarget('${esc(p.id)}', '${esc(m.id)}')">探活+评分</button>
                  ${connectCellHtml}
                </div>
              </td>
            </tr>
          `;
        }).join("");
        const keyBarHtml = showKeyBar ? `
          <div class="radar-key-bar">
            <input class="radar-key-input" id="rk-${esc(p.id)}" type="password" autocomplete="new-password" value="${esc(draftKey)}" placeholder="${p.connected ? "输入新 API Key（保存后不回显）" : "填入 API Key 即可探活/评分，确认可用再点模型接入"}" oninput="onRadarKeyInput('${esc(p.id)}', this.value)" />
            ${needUrlInput ? `<input class="radar-url-input" id="ru-${esc(p.id)}" type="text" value="${esc(draftUrl)}" placeholder="OpenAI 兼容 Base URL" oninput="onRadarUrlInput('${esc(p.id)}', this.value)" />` : ""}
            ${p.connected ? `<button type="button" class="mini-btn primary" onclick="saveRadarProviderKey('${esc(p.id)}')">保存新 Key</button><button type="button" class="mini-btn" onclick="toggleRadarKeyEditor('${esc(p.id)}')">收起</button>` : ""}
          </div>
        ` : "";
        return `
          <article class="radar-card ${p.connected ? "connected" : ""} ${p.effectiveCardStatus === "card_required" ? "card-req" : ""}">
            <div class="radar-card-head">
              <div>
                <div class="radar-card-title">
                  <h3>${esc(p.name)}</h3>
                  ${connBadge}
                  <span class="pill ${cb.cls}">${esc(cb.text)}</span>
                  ${srcBadges}
                </div>
                <div class="radar-card-meta" style="margin-top:4px;">
                  <span class="mono">${esc(p.baseUrl || "未提供 Base URL")}</span>
                  <span>模型 ${esc((p.models || []).length)} 条${p.reportedModelCount > (p.models || []).length ? `（来源标注 ${esc(p.reportedModelCount)}）` : ""}</span>
                  ${p.lastVerified ? `<span>上游核验 ${esc(p.lastVerified)}</span>` : ""}
                </div>
              </div>
              <div class="actions">
                ${signupBtn}
                ${p.connected ? `<button type="button" onclick="toggleRadarKeyEditor('${esc(p.id)}')">${keyEditorOpenByProvider.has(p.id) ? "收起 Key" : "更换 Key"}</button>` : ""}
                <button type="button" class="js-probe-btn" data-pid="${esc(p.id)}" ${probeDisabled} onclick="probeRadarTarget('${esc(p.id)}', null)">探活此供应商</button>
                ${p.connected ? `<button type="button" class="danger" onclick="removeRadarProvider('${esc(p.id)}', '${esc(p.magpieProviderId)}')">移除供应商</button>` : ""}
              </div>
            </div>
            <div class="radar-card-body">
              ${p.description ? `<div class="muted" style="font-size:12.5px;">${esc(p.description)}</div>` : ""}
              ${keyBarHtml}
              <div id="rcb-${esc(p.id)}" class="radar-card-banner${cardBanner ? " show " + (cardBanner.ok ? "ok" : "err") : ""}">${cardBanner ? esc(cardBanner.text) : ""}</div>
              <div class="card-status-ctrl">
                <span class="muted">免卡状态（可随时修改）：</span>
                <select class="card-status-select" id="rcs-${esc(p.id)}" onchange="saveRadarCardStatus('${esc(p.id)}')">
                  <option value="follow_upstream" ${curSel === "follow_upstream" ? "selected" : ""}>跟随上游（${esc(p.upstreamAccessLabel || "未标注")}）</option>
                  <option value="no_card" ${curSel === "no_card" ? "selected" : ""}>实测免卡</option>
                  <option value="card_required" ${curSel === "card_required" ? "selected" : ""}>实测需卡</option>
                </select>
                <input class="radar-note-input" id="rcn-${esc(p.id)}" type="text" value="${esc(curNote)}" placeholder="备注（如：2026-12 改为需绑卡）" />
                <button type="button" class="radar-note-btn" onclick="saveRadarCardStatus('${esc(p.id)}')">保存备注</button>
              </div>
              <details class="radar-models-wrap" ${expandedRadarProviders.has(p.id) ? "open" : ""} ontoggle="onRadarDetailsToggle('${esc(p.id)}', this.open)">
                <summary>展开模型列表（${esc((p.models || []).length)}）${p.matchedTickedModelsCount ? ` · 已勾选 ${esc(p.matchedTickedModelsCount)}` : ""}</summary>
                <div class="table-wrap" style="margin-top:6px;">
                  <table>
                    <thead>
                      <tr>
                        <th>模型 ID</th>
                        <th>上下文</th>
                        <th>模态</th>
                        <th>magpie 状态</th>
                        <th>探活结果</th>
                        <th>三榜综合分</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>${modelRows || '<tr><td colspan="7" class="muted">暂无模型明细</td></tr>'}</tbody>
                  </table>
                </div>
              </details>
            </div>
          </article>
        `;
      }).join("");
    }

    async function saveRadarCardStatus(providerId) {
      const sel = document.getElementById(`rcs-${providerId}`);
      const noteEl = document.getElementById(`rcn-${providerId}`);
      if (!sel) return;
      const res = await fetch("/api/radar/card-status", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          providerId,
          cardStatus: sel.value,
          note: noteEl ? noteEl.value.trim() : "",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setCardBanner(providerId, false, data.error || "保存免卡状态失败");
        return;
      }
      setCardBanner(providerId, true, "已更新免卡状态标注");
      renderRadar(data);
    }

    async function removeRadarProvider(canonicalId, magpieProviderId) {
      if (!latestRadar) return;
      if (!confirm(`确定将供应商 ${magpieProviderId} 及其在 free-loop / free-text-loop 中的模型一并从 magpie providers.json 移除吗？（移除前会自动备份）`)) {
        return;
      }
      setCardBanner(canonicalId, true, `正在移除供应商 ${magpieProviderId}...`);
      const res = await fetch(`/api/radar/provider?providerId=${encodeURIComponent(magpieProviderId)}`, {
        method: "DELETE",
        headers: {
          "If-Match": latestRadar.providersEtag || "",
        },
      });
      const data = await res.json();
      if (!res.ok) {
        setCardBanner(canonicalId, false, data.error || `移除 ${magpieProviderId} 失败`);
        return;
      }
      delete draftKeyByProvider[canonicalId];
      keyEditorOpenByProvider.delete(canonicalId);
      const info = data.removeResult || {};
      const pruned = info.removedGroupMembers || 0;
      setCardBanner(canonicalId, true, `已从 magpie 移除供应商 ${magpieProviderId}${pruned ? `（同步清理 ${pruned} 个组内模型）` : ""}，已自动备份`);
      renderRadar(data);
      refreshState();
    }

    async function connectRadarModel(canonicalId, modelId) {
      if (!latestRadar) return;
      const p = (latestRadar.providers || []).find(x => x.id === canonicalId);
      if (!p) return;
      const key = (draftKeyByProvider[canonicalId] || "").trim();
      if (!p.connected && !key) {
        setCardBanner(canonicalId, false, "请先在当前卡片填入 API Key");
        const input = document.getElementById(`rk-${canonicalId}`);
        if (input) input.focus();
        return;
      }
      expandedRadarProviders.add(canonicalId);
      setCardBanner(canonicalId, true, `正在接入模型 ${modelId}...`);
      const res = await fetch("/api/radar/connect", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "If-Match": latestRadar.providersEtag || "",
        },
        body: JSON.stringify({
          providerId: p.magpieProviderId || p.suggestedMagpieId || p.id,
          name: p.magpieProviderName || p.name || p.id,
          chatUrl: (draftUrlByProvider[canonicalId] || p.magpieChatUrl || p.baseUrl || "").trim(),
          apiKey: key,
          models: [modelId],
          website: p.websiteUrl || "",
          keysUrl: p.signupUrl || "",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setCardBanner(canonicalId, false, data.error || `接入 ${modelId} 失败`);
        return;
      }
      delete draftKeyByProvider[canonicalId];
      keyEditorOpenByProvider.delete(canonicalId);
      const info = data.connectResult || {};
      const msg = info.created
        ? `已接入模型 ${modelId}（已自动添加供应商 ${info.providerId}，Key 不回显）`
        : `已将模型 ${modelId} 加入供应商 ${info.providerId}`;
      setCardBanner(canonicalId, true, msg);
      renderRadar(data);
      refreshState();
    }

    async function saveRadarProviderKey(canonicalId) {
      if (!latestRadar) return;
      const p = (latestRadar.providers || []).find(x => x.id === canonicalId);
      if (!p) return;
      const key = (draftKeyByProvider[canonicalId] || "").trim();
      if (!key) {
        setCardBanner(canonicalId, false, "请输入新的 API Key");
        return;
      }
      const res = await fetch("/api/radar/connect", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "If-Match": latestRadar.providersEtag || "",
        },
        body: JSON.stringify({
          providerId: p.magpieProviderId || p.suggestedMagpieId || p.id,
          name: p.magpieProviderName || p.name || p.id,
          chatUrl: (draftUrlByProvider[canonicalId] || p.magpieChatUrl || p.baseUrl || "").trim(),
          apiKey: key,
          models: [],
          website: p.websiteUrl || "",
          keysUrl: p.signupUrl || "",
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setCardBanner(canonicalId, false, data.error || "保存新 Key 失败");
        return;
      }
      delete draftKeyByProvider[canonicalId];
      keyEditorOpenByProvider.delete(canonicalId);
      setCardBanner(canonicalId, true, `已更新 ${p.magpieProviderId || p.id} 的 API Key（已备份并校验 /v1/models）`);
      renderRadar(data);
      refreshState();
    }

    async function probeRadarTarget(providerId, modelId) {
      if (!latestRadar) return;
      const p = (latestRadar.providers || []).find(x => x.id === providerId);
      const key = (draftKeyByProvider[providerId] || "").trim();
      const chatUrl = (draftUrlByProvider[providerId] || (p && (p.magpieChatUrl || p.baseUrl)) || "").trim();
      if ((!p || !p.connected) && !key) {
        setCardBanner(providerId, false, "请先在当前卡片填入 API Key 后再探活");
        const input = document.getElementById(`rk-${providerId}`);
        if (input) input.focus();
        return;
      }
      expandedRadarProviders.add(providerId);
      setCardBanner(providerId, true, modelId ? `正在探活并评分 ${modelId}...` : `正在探活并评分 ${providerId}...`);
      const res = await fetch("/api/radar/probe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ providerId, modelId, apiKey: key || null, chatUrl: chatUrl || null }),
      });
      const data = await res.json();
      if (!res.ok) {
        setCardBanner(providerId, false, data.error || "探活评分失败");
        return;
      }
      const list = data.probeResults || [];
      const aliveCnt = list.filter(x => x.alive).length;
      const scoredCnt = list.filter(x => x.scored).length;
      const note = !p.connected ? "（尚未写入 magpie，确认可用后点对应模型“接入”）" : "";
      setCardBanner(providerId, true, `探活完成：共 ${list.length} 个模型，存活 ${aliveCnt} 个，命中三榜评分 ${scoredCnt} 个${note}`);
      if (data.radar) renderRadar(data.radar);
    }

    document.getElementById("btnRefreshRadar").addEventListener("click", () => refreshRadar(true));
    document.getElementById("radarSearchInput").addEventListener("input", () => renderRadarList());
    document.querySelectorAll("#radarFilterChips .chip-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        radarFilter = btn.dataset.rfilter;
        document.querySelectorAll("#radarFilterChips .chip-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        renderRadarList();
      });
    });

    updateWeightHint();
    refreshState();
    refreshBackups();
    setInterval(() => {
      if (document.hidden || hasActiveEdit()) return;
      refreshState();
    }, 5000);
  </script>
</body>
</html>
"""


def render_control_plane_html() -> str:
    return _HTML
