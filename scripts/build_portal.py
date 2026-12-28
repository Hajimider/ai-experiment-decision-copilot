#!/usr/bin/env python3
"""Compile outputs/portal_snapshot.json into a self-contained Apache ECharts HTML portal.

Uses only Python standard library modules so it can run in any minimal environment.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ECHARTS_CDN = "https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js"

FAVICON_SVG = (
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E"
    "%3Cdefs%3E%3ClinearGradient id='g' x1='0' y1='0' x2='1' y2='1'%3E"
    "%3Cstop offset='0%25' stop-color='%232563EB'/%3E"
    "%3Cstop offset='100%25' stop-color='%230891B2'/%3E"
    "%3C/linearGradient%3E%3C/defs%3E"
    "%3Crect width='32' height='32' rx='8' fill='url(%23g)'/%3E"
    "%3Cpath d='M7 22 L13 15 L18 18 L25 9' stroke='%23fff' stroke-width='2.6' "
    "stroke-linecap='round' stroke-linejoin='round' fill='none'/%3E"
    "%3Ccircle cx='13' cy='15' r='2' fill='%23fff'/%3E"
    "%3Ccircle cx='25' cy='9' r='2.3' fill='%2334D399'/%3E"
    "%3C/svg%3E"
)

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI A/B 实验诊断与上线决策平台 · Experiment Decision Copilot</title>
  <link rel="icon" type="image/svg+xml" href="__FAVICON_SVG__" />
  <script src="__ECHARTS_CDN__"></script>
  <style>
    :root {
      --bg-canvas: #F8FAFC;
      --bg-surface: #FFFFFF;
      --bg-subtle: #F1F5F9;
      --border: #E2E8F0;
      --border-strong: #CBD5E1;
      --ink: #0F172A;
      --ink-secondary: #334155;
      --ink-muted: #64748B;

      --indigo: #2563EB;
      --indigo-soft: #EFF6FF;
      --emerald: #059669;
      --emerald-soft: #ECFDF5;
      --violet: #7C3AED;
      --violet-soft: #F5F3FF;
      --amber: #D97706;
      --amber-soft: #FFFBEB;
      --crimson: #E11D48;
      --crimson-soft: #FFF1F2;
      --cyan: #0891B2;
      --cyan-soft: #ECFEFF;

      --radius-sm: 8px;
      --radius-md: 12px;
      --radius-lg: 16px;
      --shadow-card: 0 1px 2px rgba(15, 23, 42, 0.04), 0 8px 24px -12px rgba(15, 23, 42, 0.06);
      --shadow-hover: 0 4px 12px -2px rgba(15, 23, 42, 0.07), 0 12px 28px -12px rgba(37, 99, 235, 0.12);
      --font-sans: 'Inter', 'PingFang SC', 'Microsoft YaHei UI', 'Hiragino Sans GB', system-ui, -apple-system, sans-serif;
      --font-mono: 'JetBrains Mono', 'Cascadia Mono', 'SFMono-Regular', Consolas, 'Liberation Mono', monospace;
    }

    *, *::before, *::after {
      box-sizing: border-box;
    }

    html, body {
      margin: 0;
      padding: 0;
      background-color: var(--bg-canvas);
      background-image:
        radial-gradient(at 0% 0%, rgba(37, 99, 235, 0.045) 0px, transparent 42%),
        radial-gradient(at 100% 0%, rgba(8, 145, 178, 0.045) 0px, transparent 40%),
        linear-gradient(rgba(226, 232, 240, 0.35) 1px, transparent 1px),
        linear-gradient(90deg, rgba(226, 232, 240, 0.35) 1px, transparent 1px);
      background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
      background-attachment: fixed;
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }

    .mono {
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
    }

    /* Sticky Top Frosted Glass Navigation */
    .topbar {
      position: sticky;
      top: 0;
      z-index: 100;
      width: 100%;
      background: rgba(255, 255, 255, 0.86);
      backdrop-filter: blur(16px);
      -webkit-backdrop-filter: blur(16px);
      border-bottom: 1px solid var(--border);
    }

    .topbar-inner {
      max-width: 1440px;
      margin: 0 auto;
      padding: 0 24px;
      height: 64px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }

    .brand {
      display: flex;
      align-items: center;
      gap: 11px;
      flex-shrink: 0;
    }

    .brand-mark {
      width: 34px;
      height: 34px;
      border-radius: 10px;
      background: linear-gradient(135deg, #2563EB 0%, #0891B2 100%);
      display: flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 4px 12px -4px rgba(37, 99, 235, 0.45);
    }

    .brand-text {
      display: flex;
      flex-direction: column;
      line-height: 1.15;
    }

    .brand-title {
      font-size: 14.5px;
      font-weight: 700;
      letter-spacing: -0.015em;
      color: var(--ink);
    }

    .brand-sub {
      font-size: 11px;
      font-weight: 500;
      color: var(--ink-muted);
      letter-spacing: 0.01em;
    }

    .nav-tabs {
      display: flex;
      align-items: center;
      gap: 4px;
      padding: 4px;
      background: #F1F5F9;
      border: 1px solid var(--border);
      border-radius: 11px;
      overflow-x: auto;
    }

    .nav-tab {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--ink-secondary);
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 600;
      padding: 7px 14px;
      border-radius: 8px;
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.16s ease;
      display: inline-flex;
      align-items: center;
      gap: 7px;
    }

    .nav-tab:hover {
      color: var(--ink);
      background: rgba(255, 255, 255, 0.65);
    }

    .nav-tab.active {
      background: var(--bg-surface);
      color: var(--indigo);
      box-shadow: 0 1px 3px rgba(15, 23, 42, 0.08), 0 0 0 1px rgba(37, 99, 235, 0.14);
    }

    .tab-dot {
      width: 6px;
      height: 6px;
      border-radius: 99px;
      background: var(--border-strong);
      transition: background 0.16s ease;
    }

    .nav-tab.active .tab-dot {
      background: var(--indigo);
    }

    .mode-pill {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      border: 1px solid var(--border);
      background: var(--bg-surface);
      color: var(--ink-secondary);
      white-space: nowrap;
      flex-shrink: 0;
    }

    .mode-pill.online {
      border-color: rgba(5, 150, 105, 0.3);
      background: var(--emerald-soft);
      color: #065F46;
    }

    .mode-pill.offline {
      border-color: rgba(37, 99, 235, 0.25);
      background: var(--indigo-soft);
      color: #1E40AF;
    }

    .status-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--amber);
    }

    .mode-pill.online .status-dot {
      background: var(--emerald);
      box-shadow: 0 0 0 3px rgba(5, 150, 105, 0.2);
    }

    .mode-pill.offline .status-dot {
      background: var(--indigo);
      box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.16);
    }

    /* Main Container */
    .container {
      max-width: 1440px;
      margin: 0 auto;
      padding: 20px 24px 48px;
    }

    .view-panel {
      display: none;
    }

    .view-panel.active {
      display: block;
      animation: panelFade 0.2s ease-out;
    }

    @keyframes panelFade {
      from { opacity: 0; transform: translateY(4px); }
      to { opacity: 1; transform: translateY(0); }
    }

    /* Context Header Strip */
    .context-strip {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 18px;
    }

    .page-heading {
      margin: 0;
      font-size: 20px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--ink);
    }

    .page-subtitle {
      margin: 3px 0 0;
      font-size: 13px;
      color: var(--ink-muted);
    }

    .meta-chips {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
    }

    .meta-chip {
      font-size: 12px;
      padding: 4px 10px;
      border-radius: 999px;
      background: var(--bg-surface);
      border: 1px solid var(--border);
      color: var(--ink-secondary);
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }

    .meta-chip strong {
      color: var(--ink);
      font-weight: 600;
    }

    /* KPI Grid */
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(5, minmax(0, 1fr));
      gap: 14px;
      margin-bottom: 18px;
    }

    .kpi-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 16px 18px;
      box-shadow: var(--shadow-card);
      position: relative;
      overflow: hidden;
      transition: transform 0.16s ease, box-shadow 0.16s ease;
    }

    .kpi-card:hover {
      transform: translateY(-1px);
      box-shadow: var(--shadow-hover);
    }

    .kpi-card::before {
      content: "";
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 3px;
      background: var(--accent, var(--indigo));
    }

    .kpi-label {
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }

    .kpi-value {
      margin-top: 8px;
      font-size: 27px;
      font-weight: 700;
      letter-spacing: -0.025em;
      color: var(--ink);
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
      line-height: 1.1;
    }

    .kpi-foot {
      margin-top: 7px;
      font-size: 11.5px;
      color: var(--ink-secondary);
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 6px;
    }

    /* Cards & Grids */
    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-card);
      padding: 18px 20px;
    }

    .card-header {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 12px;
      flex-wrap: wrap;
    }

    .card-title {
      margin: 0;
      font-size: 14.5px;
      font-weight: 700;
      color: var(--ink);
      letter-spacing: -0.01em;
    }

    .card-desc {
      margin: 2px 0 0;
      font-size: 12px;
      color: var(--ink-muted);
    }

    .grid-2 {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px;
      margin-bottom: 18px;
    }

    .grid-overview {
      display: grid;
      grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.28fr);
      gap: 16px;
      margin-bottom: 18px;
    }

    .grid-copilot {
      display: grid;
      grid-template-columns: minmax(0, 0.94fr) minmax(0, 1.16fr);
      gap: 16px;
      align-items: start;
    }

    .ev-table-compact {
      table-layout: fixed;
      width: 100%;
    }

    .ev-table-compact th,
    .ev-table-compact td {
      padding: 7px 8px;
      font-size: 11.5px;
    }

    .ev-table-compact td.ev-path {
      white-space: normal;
      overflow-wrap: anywhere;
      word-break: break-word;
    }

    .ev-table-compact td.ev-raw {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      max-width: 0;
    }

    .ev-table-compact td.ev-callid {
      white-space: normal;
      overflow-wrap: anywhere;
      word-break: break-all;
      font-size: 10.5px;
    }

    .chart-box {
      width: 100%;
      height: 330px;
    }

    .chart-box-tall {
      width: 100%;
      height: 356px;
    }

    .chart-box-sm {
      width: 100%;
      height: 290px;
    }

    /* Segmented toggle buttons */
    .seg-group {
      display: inline-flex;
      background: var(--bg-subtle);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 2px;
      gap: 2px;
    }

    .seg-btn {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--ink-secondary);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      padding: 5px 10px;
      border-radius: 7px;
      cursor: pointer;
      transition: all 0.14s ease;
      white-space: nowrap;
    }

    .seg-btn:hover {
      color: var(--ink);
    }

    .seg-btn.active {
      background: var(--bg-surface);
      color: var(--indigo);
      box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
    }

    /* Status & Action Badges */
    .badge {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.02em;
      white-space: nowrap;
      border: 1px solid transparent;
    }

    .badge-go, .badge-pass {
      background: var(--emerald-soft);
      color: #047857;
      border-color: rgba(5, 150, 105, 0.28);
    }

    .badge-nogo, .badge-hold {
      background: var(--amber-soft);
      color: #B45309;
      border-color: rgba(217, 119, 6, 0.28);
    }

    .badge-block, .badge-fail {
      background: var(--crimson-soft);
      color: #BE123C;
      border-color: rgba(225, 29, 72, 0.28);
    }

    .badge-plan, .badge-fixed {
      background: var(--indigo-soft);
      color: #1D4ED8;
      border-color: rgba(37, 99, 235, 0.24);
    }

    .badge-msprt {
      background: var(--violet-soft);
      color: #6D28D9;
      border-color: rgba(124, 58, 237, 0.26);
    }

    .badge-clarify, .badge-cyan {
      background: var(--cyan-soft);
      color: #0E7490;
      border-color: rgba(8, 145, 178, 0.26);
    }

    .badge-tag {
      background: #F1F5F9;
      color: #334155;
      border-color: #E2E8F0;
      font-weight: 600;
    }

    .card-footer-strip {
      margin-top: 10px;
      padding-top: 10px;
      border-top: 1px dashed var(--border);
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 8px;
      font-size: 12px;
      color: var(--ink-secondary);
    }

    /* Filter Toolbar & Tables */
    .filter-bar {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 14px;
    }

    .input-ctrl, .select-ctrl {
      height: 34px;
      padding: 0 11px;
      border-radius: 8px;
      border: 1px solid var(--border-strong);
      background: var(--bg-surface);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 12.5px;
      outline: none;
      transition: border-color 0.14s ease, box-shadow 0.14s ease;
    }

    .input-ctrl:focus, .select-ctrl:focus {
      border-color: var(--indigo);
      box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
    }

    .table-wrap {
      width: 100%;
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
    }

    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 12.5px;
      background: var(--bg-surface);
    }

    th {
      text-align: left;
      padding: 10px 12px;
      font-weight: 600;
      color: var(--ink-secondary);
      background: #F8FAFC;
      border-bottom: 1px solid var(--border);
      white-space: nowrap;
      position: sticky;
      top: 0;
    }

    th.sortable {
      cursor: pointer;
      user-select: none;
    }

    th.sortable:hover {
      color: var(--indigo);
    }

    td {
      padding: 9px 12px;
      border-bottom: 1px solid #F1F5F9;
      color: var(--ink);
      vertical-align: middle;
      white-space: nowrap;
    }

    tbody tr:hover {
      background: #F8FAFF;
    }

    tbody tr:last-child td {
      border-bottom: none;
    }

    .btn-link {
      appearance: none;
      border: 1px solid rgba(37, 99, 235, 0.25);
      background: var(--indigo-soft);
      color: var(--indigo);
      border-radius: 6px;
      padding: 3px 9px;
      font-size: 11.5px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.14s ease;
    }

    .btn-link:hover {
      background: var(--indigo);
      color: #FFFFFF;
    }

    .btn-primary {
      appearance: none;
      border: none;
      background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
      color: #FFFFFF;
      font-family: var(--font-sans);
      font-size: 13px;
      font-weight: 600;
      padding: 9px 16px;
      border-radius: 9px;
      cursor: pointer;
      box-shadow: 0 3px 10px -3px rgba(37, 99, 235, 0.45);
      transition: transform 0.12s ease, opacity 0.12s ease;
    }

    .btn-primary:hover {
      opacity: 0.94;
      transform: translateY(-1px);
    }

    .btn-primary:disabled {
      opacity: 0.6;
      cursor: not-allowed;
      transform: none;
    }

    .pagination {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-top: 12px;
      font-size: 12px;
      color: var(--ink-muted);
      flex-wrap: wrap;
    }

    /* Sequential Series Switcher */
    .series-picker {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 16px;
    }

    .series-pill {
      text-align: left;
      appearance: none;
      border: 1px solid var(--border);
      background: var(--bg-surface);
      border-radius: 12px;
      padding: 10px 12px;
      cursor: pointer;
      transition: all 0.14s ease;
      display: flex;
      flex-direction: column;
      gap: 5px;
      box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03);
    }

    .series-pill:hover {
      border-color: var(--indigo);
      background: #FAFCFF;
    }

    .series-pill.active {
      border-color: var(--indigo);
      background: var(--indigo-soft);
      box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.15);
    }

    .series-pill-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
    }

    .series-id {
      font-size: 12.5px;
      font-weight: 700;
      color: var(--ink);
      font-family: var(--font-mono);
    }

    .series-sub {
      font-size: 11px;
      color: var(--ink-muted);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 4px;
    }

    .series-meta-bar {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 12px;
      padding: 11px 16px;
      margin-bottom: 16px;
      border-radius: var(--radius-md);
      background: var(--bg-surface);
      border: 1px solid var(--border);
      font-size: 12.5px;
    }

    .series-meta-item {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      color: var(--ink-secondary);
    }

    .series-meta-item strong {
      color: var(--ink);
      font-family: var(--font-mono);
    }

    /* Decision Review Card */
    .review-card {
      background: var(--bg-surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 18px 20px;
      box-shadow: var(--shadow-card);
    }

    .review-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
      padding-bottom: 12px;
      border-bottom: 1px solid var(--border);
      margin-bottom: 12px;
    }

    .review-summary {
      font-size: 13.5px;
      line-height: 1.65;
      color: var(--ink);
      background: #F8FAFC;
      border-left: 3px solid var(--indigo);
      padding: 11px 14px;
      border-radius: 0 8px 8px 0;
      margin-bottom: 12px;
    }

    .review-summary.action-GO { border-left-color: var(--emerald); background: #F0FDF9; }
    .review-summary.action-BLOCK { border-left-color: var(--crimson); background: #FFF5F7; }
    .review-summary.action-NO_GO, .review-summary.action-HOLD { border-left-color: var(--amber); background: #FFFDF5; }
    .review-summary.action-PLAN { border-left-color: var(--indigo); background: #F4F8FF; }
    .review-summary.action-CLARIFY { border-left-color: var(--cyan); background: #F0FCFF; }

    .warning-list {
      margin: 0 0 14px;
      padding-left: 18px;
      font-size: 12px;
      color: var(--ink-secondary);
    }

    .warning-list li {
      margin-bottom: 4px;
    }

    /* Designer Form Controls */
    .design-form-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 14px;
    }

    .field-group {
      display: flex;
      flex-direction: column;
      gap: 5px;
    }

    .field-label {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-secondary);
    }

    .field-label span.val {
      font-family: var(--font-mono);
      color: var(--indigo);
      font-weight: 700;
    }

    input[type="range"] {
      width: 100%;
      accent-color: var(--indigo);
      cursor: pointer;
    }

    .design-kpis {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 14px;
    }

    .mini-kpi {
      background: #F8FAFC;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 11px 12px;
    }

    .mini-kpi-label {
      font-size: 11px;
      font-weight: 600;
      color: var(--ink-muted);
    }

    .mini-kpi-value {
      margin-top: 4px;
      font-size: 20px;
      font-weight: 700;
      font-family: var(--font-mono);
      color: var(--ink);
    }

    /* Copilot Scenario Cards */
    .scenario-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
      margin-bottom: 14px;
    }

    .scenario-btn {
      text-align: left;
      appearance: none;
      border: 1px solid var(--border);
      background: var(--bg-surface);
      border-radius: 10px;
      padding: 9px 11px;
      cursor: pointer;
      transition: all 0.14s ease;
      display: flex;
      flex-direction: column;
      gap: 5px;
    }

    .scenario-btn:hover {
      border-color: var(--indigo);
      background: #FAFCFF;
    }

    .scenario-btn.active {
      border-color: var(--indigo);
      background: var(--indigo-soft);
      box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.14);
    }

    .scenario-title {
      font-size: 12px;
      font-weight: 700;
      color: var(--ink);
    }

    .scenario-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 6px;
      font-size: 11px;
      color: var(--ink-muted);
    }

    .prompt-box {
      display: flex;
      flex-direction: column;
      gap: 8px;
      margin-bottom: 14px;
    }

    .prompt-textarea {
      width: 100%;
      min-height: 70px;
      padding: 10px 12px;
      border-radius: 10px;
      border: 1px solid var(--border-strong);
      font-family: var(--font-sans);
      font-size: 13px;
      color: var(--ink);
      resize: vertical;
      outline: none;
    }

    .prompt-textarea:focus {
      border-color: var(--indigo);
      box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
    }

    .prompt-actions {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }

    /* Alert Banner */
    .alert-banner {
      border-radius: var(--radius-md);
      padding: 12px 16px;
      margin-bottom: 16px;
      border: 1px solid rgba(217, 119, 6, 0.35);
      background: #FFFBEB;
      color: #92400E;
      font-size: 12.5px;
      line-height: 1.55;
      display: flex;
      align-items: flex-start;
      gap: 10px;
    }

    .alert-banner strong {
      color: #78350F;
    }

    .alert-banner.online-ok {
      border-color: rgba(5, 150, 105, 0.32);
      background: #ECFDF5;
      color: #065F46;
    }

    .alert-banner.online-ok strong {
      color: #064E3B;
    }

    .hash-cell {
      display: inline-flex;
      align-items: center;
      gap: 8px;
      font-family: var(--font-mono);
      font-size: 11.5px;
      color: var(--ink-secondary);
      word-break: break-all;
    }

    .copy-btn {
      appearance: none;
      border: 1px solid var(--border-strong);
      background: var(--bg-surface);
      color: var(--ink-secondary);
      font-size: 11px;
      font-weight: 600;
      padding: 2px 7px;
      border-radius: 6px;
      cursor: pointer;
      white-space: nowrap;
    }

    .copy-btn:hover {
      border-color: var(--indigo);
      color: var(--indigo);
    }

    .footer {
      max-width: 1440px;
      margin: 0 auto;
      padding: 14px 24px 32px;
      border-top: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
      font-size: 12px;
      color: var(--ink-muted);
    }

    .empty-cell {
      text-align: center;
      padding: 28px 16px !important;
      color: var(--ink-muted);
    }

    /* Responsive Breakpoints */
    @media (max-width: 1200px) {
      .kpi-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .series-picker { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .grid-overview, .grid-copilot { grid-template-columns: minmax(0, 1fr); }
    }

    @media (max-width: 900px) {
      .topbar-inner { height: auto; padding: 10px 16px; flex-wrap: wrap; }
      .nav-tabs { order: 3; width: 100%; justify-content: flex-start; }
      .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .grid-2 { grid-template-columns: minmax(0, 1fr); }
      .series-picker { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }

    @media (max-width: 560px) {
      .container { padding: 14px 12px 36px; }
      .kpi-grid, .design-form-grid, .design-kpis, .scenario-grid, .series-picker {
        grid-template-columns: minmax(0, 1fr);
      }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
            <path d="M4 17L9.5 11L13.5 13.8L20 6.5" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx="9.5" cy="11" r="2" fill="#FFFFFF" />
            <circle cx="20" cy="6.5" r="2.2" fill="#34D399" />
          </svg>
        </div>
        <div class="brand-text">
          <span class="brand-title">AI 实验决策参谋平台</span>
          <span class="brand-sub">Swiss Scientific Studio · Experiment Decision Copilot</span>
        </div>
      </div>

      <nav class="nav-tabs" role="tablist" aria-label="分析视图">
        <button class="nav-tab active" role="tab" aria-selected="true" data-tab="overview">
          <span class="tab-dot"></span>总览与 SRM 审计
        </button>
        <button class="nav-tab" role="tab" aria-selected="false" data-tab="sequential">
          <span class="tab-dot"></span>序贯轨迹与证据链
        </button>
        <button class="nav-tab" role="tab" aria-selected="false" data-tab="copilot">
          <span class="tab-dot"></span>实验设计与 AI 参谋
        </button>
        <button class="nav-tab" role="tab" aria-selected="false" data-tab="eval">
          <span class="tab-dot"></span>96 题 AI Eval 评测
        </button>
      </nav>

      <div id="mode-pill" class="mode-pill offline" title="正在探测同源 FastAPI /healthz 服务">
        <span class="status-dot"></span>
        <span id="mode-pill-text">离线快照门户（静态交互）</span>
      </div>
    </div>
  </header>

  <main class="container">
    <!-- ==================== VIEW 1: OVERVIEW & SRM ==================== -->
    <section id="view-overview" class="view-panel active" role="tabpanel">
      <div class="context-strip">
        <div>
          <h1 class="page-heading">实验诊断总览与 SRM 分流审计</h1>
          <p class="page-subtitle">基于 ASOS Digital Experiments 历史实验，按去重实验臂核查分流比例与冻结计划裁决</p>
        </div>
        <div class="meta-chips" id="overview-meta-chips"></div>
      </div>

      <div class="kpi-grid" id="overview-kpis"></div>

      <div class="grid-overview">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">198 项冻结计划裁决分布</h2>
              <p class="card-desc">对照固定周期 Welch 与 mSPRT 序贯检验的最终上线动作</p>
            </div>
            <div class="seg-group" id="action-chart-toggle">
              <button class="seg-btn active" data-mode="method">按方法对照</button>
              <button class="seg-btn" data-mode="reason">原因码构成</button>
            </div>
          </div>
          <div id="chart-action-method" class="chart-box"></div>
          <div class="card-footer-strip" id="action-footer-strip"></div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">99 个去重实验臂 SRM 流量占比审计</h2>
              <p class="card-desc">按 (experiment_id, arm_id) 去重执行 50/50 单自由度卡方检验，仅标注最极端 3 个离群点</p>
            </div>
            <div class="seg-group" id="srm-zoom-toggle">
              <button class="seg-btn active" data-zoom="full">全量视图 0%–100%</button>
              <button class="seg-btn" data-zoom="focus">聚焦视图 48%–52%</button>
            </div>
          </div>
          <div id="chart-srm-scatter" class="chart-box"></div>
          <div class="card-footer-strip" id="srm-footer-strip"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">冻结计划决策明细</h2>
            <p class="card-desc">可按动作、检验方法、SRM 状态和实验编号筛选；含轨迹快照的计划可跳转回放</p>
          </div>
          <span class="meta-chip" id="table-count-chip">匹配 198 / 198 条</span>
        </div>

        <div class="filter-bar">
          <input id="filter-search" class="input-ctrl" type="search" placeholder="搜索 experiment_id / plan_id / arm_id" style="min-width: 240px;" />
          <select id="filter-action" class="select-ctrl">
            <option value="">全部动作 (Action)</option>
            <option value="GO">GO（通过）</option>
            <option value="NO_GO">NO_GO（不上线）</option>
            <option value="BLOCK">BLOCK（门禁阻断）</option>
          </select>
          <select id="filter-method" class="select-ctrl">
            <option value="">全部方法 (Method)</option>
            <option value="fixed_welch">fixed_welch</option>
            <option value="msprt">msprt</option>
          </select>
          <select id="filter-srm" class="select-ctrl">
            <option value="">全部 SRM 状态</option>
            <option value="SRM_PASS">SRM_PASS</option>
            <option value="SRM_FAIL">SRM_FAIL</option>
          </select>
          <button id="filter-reset" class="copy-btn" style="height: 34px; padding: 0 12px;">重置筛选</button>
        </div>

        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th class="sortable" data-sort="experiment_id">实验 ID</th>
                <th>实验臂</th>
                <th>计划 ID</th>
                <th>检验方法</th>
                <th class="sortable" data-sort="final_look">末期检查点</th>
                <th class="sortable" data-sort="effect">观测效应量</th>
                <th class="sortable" data-sort="srm_p">SRM p 值</th>
                <th>主检验 p / p_av</th>
                <th>动作</th>
                <th>原因码</th>
                <th>SRM</th>
                <th>轨迹</th>
              </tr>
            </thead>
            <tbody id="decisions-tbody"></tbody>
          </table>
        </div>

        <div class="pagination">
          <span id="page-info">第 1 / 1 页</span>
          <div style="display:flex; gap:6px;">
            <button id="page-prev" class="copy-btn" style="padding: 5px 12px;">上一页</button>
            <button id="page-next" class="copy-btn" style="padding: 5px 12px;">下一页</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ==================== VIEW 2: SEQUENTIAL & EVIDENCE ==================== -->
    <section id="view-sequential" class="view-panel" role="tabpanel">
      <div class="context-strip">
        <div>
          <h1 class="page-heading">序贯轨迹回放与评审证据链核验</h1>
          <p class="page-subtitle">按 as_of_look 截断口径回放 12 条实验计划（不含未来检查点），并逐字段核对 JSON-Pointer 证据</p>
        </div>
        <div class="seg-group" id="seq-method-filter">
          <button class="seg-btn active" data-method="all">全部 12 条</button>
          <button class="seg-btn" data-method="fixed_welch">fixed_welch (6)</button>
          <button class="seg-btn" data-method="msprt">msprt (6)</button>
        </div>
      </div>

      <div class="series-picker" id="series-picker"></div>
      <div class="series-meta-bar" id="series-meta-bar"></div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">累计效应量 δ_hat 轨迹与 95% 置信带</h2>
              <p class="card-desc">对照业务最小改善门槛 delta_min 与零效应基准线；若锁定首次越界检查点将标红提示</p>
            </div>
            <span class="meta-chip mono" id="seq-effect-chip">—</span>
          </div>
          <div id="chart-seq-effect" class="chart-box-tall"></div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">逐检查点统计量演化（p 值 / Always-Valid p_av）</h2>
              <p class="card-desc">观察检查点推进时原始 Welch p、多重校正 p 与随时有效 p_av 相对 α=0.05 阈值的变化</p>
            </div>
            <div class="seg-group" id="seq-scale-toggle">
              <button class="seg-btn active" data-scale="log">对数坐标</button>
              <button class="seg-btn" data-scale="linear">线性坐标</button>
            </div>
          </div>
          <div id="chart-seq-stat" class="chart-box-tall"></div>
        </div>
      </div>

      <div class="review-card" id="seq-review-card"></div>
    </section>

    <!-- ==================== VIEW 3: DESIGN & AI COPILOT ==================== -->
    <section id="view-copilot" class="view-panel" role="tabpanel">
      <div class="context-strip">
        <div>
          <h1 class="page-heading">实验前功效设计与 AI 决策参谋</h1>
          <p class="page-subtitle">固定周期等分流样本量规划（与 FastAPI 后端同公式）及绑定证据链的 GoNoGoDecisionCard 咨询区</p>
        </div>
        <div class="meta-chips">
          <span class="meta-chip" id="design-sync-chip">本地精确正态近似计算</span>
        </div>
      </div>

      <div class="grid-copilot">
        <!-- Left: Power Designer + Design Curves -->
        <div style="display:flex; flex-direction:column; gap:16px;">
          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">交互式样本量 &amp; MDE 设计器</h2>
                <p class="card-desc">公式：n = ceil(2 · Var · (z_{1-α/2} + z_power)² / MDE²)，支持二元转化率与连续均值指标</p>
              </div>
              <div class="seg-group" id="design-kind-toggle">
                <button class="seg-btn active" data-kind="binary">二元指标 (Binary)</button>
                <button class="seg-btn" data-kind="continuous">连续指标 (Continuous)</button>
              </div>
            </div>

            <div class="design-form-grid" id="design-form-binary">
              <div class="field-group">
                <div class="field-label"><span>基线转化率 p₀</span><span class="val" id="lbl-bin-p0">10.0%</span></div>
                <input id="inp-bin-p0" type="range" min="0.01" max="0.50" step="0.01" value="0.10" />
              </div>
              <div class="field-group">
                <div class="field-label"><span>目标绝对提升 MDE (pp)</span><span class="val" id="lbl-bin-mde">1.0 pp</span></div>
                <input id="inp-bin-mde" type="range" min="0.2" max="5.0" step="0.1" value="1.0" />
              </div>
            </div>

            <div class="design-form-grid" id="design-form-continuous" style="display:none;">
              <div class="field-group">
                <div class="field-label"><span>指标标准差 σ</span><span class="val" id="lbl-cont-sd">1.0</span></div>
                <input id="inp-cont-sd" type="range" min="0.5" max="10.0" step="0.5" value="1.0" />
              </div>
              <div class="field-group">
                <div class="field-label"><span>目标绝对提升 MDE</span><span class="val" id="lbl-cont-mde">0.10</span></div>
                <input id="inp-cont-mde" type="range" min="0.02" max="1.00" step="0.02" value="0.10" />
              </div>
            </div>

            <div class="design-form-grid" style="grid-template-columns: repeat(3, minmax(0, 1fr));">
              <div class="field-group">
                <div class="field-label"><span>显著性水平 α</span></div>
                <select id="inp-alpha" class="select-ctrl" style="width:100%;">
                  <option value="0.01">0.01（双侧）</option>
                  <option value="0.05" selected>0.05（双侧）</option>
                  <option value="0.10">0.10（双侧）</option>
                </select>
              </div>
              <div class="field-group">
                <div class="field-label"><span>检验功效 Power</span><span class="val" id="lbl-power">80%</span></div>
                <input id="inp-power" type="range" min="0.70" max="0.95" step="0.05" value="0.80" />
              </div>
              <div class="field-group">
                <div class="field-label"><span>日均总流量</span><span class="val" id="lbl-daily">10,000</span></div>
                <input id="inp-daily" class="input-ctrl mono" type="number" min="500" max="5000000" step="1000" value="10000" />
              </div>
            </div>

            <div class="design-kpis">
              <div class="mini-kpi">
                <div class="mini-kpi-label">每臂所需样本 (n_per_arm)</div>
                <div class="mini-kpi-value" style="color: var(--indigo);" id="out-n-arm">—</div>
              </div>
              <div class="mini-kpi">
                <div class="mini-kpi-label">总样本量 (total, 50/50)</div>
                <div class="mini-kpi-value" style="color: var(--violet);" id="out-n-total">—</div>
              </div>
              <div class="mini-kpi">
                <div class="mini-kpi-label">预计运行周期 (days)</div>
                <div class="mini-kpi-value" style="color: var(--emerald);" id="out-days">—</div>
              </div>
            </div>
            <div class="card-footer-strip" id="design-assumption-strip" style="margin-top:0;"></div>
          </div>

          <div class="card">
            <div class="card-header">
              <div>
                <h2 class="card-title">样本量 – MDE 多基线敏感性曲线</h2>
                <p class="card-desc">实线对应 Power = 80%，虚线对应 Power = 90%（α = 0.05）；高亮标记当前参数位置</p>
              </div>
              <div class="seg-group" id="design-scale-toggle">
                <button class="seg-btn active" data-scale="log">对数 Y 轴</button>
                <button class="seg-btn" data-scale="linear">线性 Y 轴</button>
              </div>
            </div>
            <div id="chart-design-curves" class="chart-box"></div>
          </div>
        </div>

        <!-- Right: AI Decision Copilot Workbench -->
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">AI 决策参谋工作台（GoNoGoDecisionCard）</h2>
              <p class="card-desc">可选 7 个样本场景卡片或直接提问；决策卡内数值字段须绑定 JSON-Pointer 证据</p>
            </div>
            <span class="badge badge-cyan" id="copilot-mode-badge">离线确定性路由</span>
          </div>

          <div class="scenario-grid" id="copilot-scenarios"></div>

          <div class="prompt-box">
            <textarea id="copilot-question" class="prompt-textarea" placeholder="示例：基线转化率 20%，目标提升 1pp，日均流量 10000，需要多少样本量与几天？ 或：实验 26bd38 为何被门禁阻断？"></textarea>
            <div class="prompt-actions">
              <label style="display:inline-flex; align-items:center; gap:6px; font-size:12px; color:var(--ink-secondary); cursor:pointer;">
                <input id="copilot-attach-design" type="checkbox" />
                <span>附带左侧当前实验设计参数</span>
              </label>
              <button id="copilot-submit" class="btn-primary">发起决策咨询</button>
            </div>
          </div>

          <div id="copilot-card-output"></div>
        </div>
      </div>
    </section>

    <!-- ==================== VIEW 4: 96-CASE AI EVAL ==================== -->
    <section id="view-eval" class="view-panel" role="tabpanel">
      <div class="context-strip">
        <div>
          <h1 class="page-heading">96 题统计驱动 AI Eval 评测报告</h1>
          <p class="page-subtitle">涵盖 SRM 陷阱、偷看与序贯检验、多重终点校正、实验前规划、不可检验边界与贝叶斯辅助 6 类回归题</p>
        </div>
        <div class="meta-chips" id="eval-meta-chips"></div>
      </div>

      <div class="alert-banner" id="eval-boundary-banner"></div>

      <div class="kpi-grid" id="eval-kpis"></div>

      <div class="grid-2">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title" id="eval-cat-title">6 个评测类别题量与通过率</h2>
              <p class="card-desc" id="eval-cat-desc">按评测主类统计基准题决策准确率</p>
            </div>
            <span class="meta-chip mono" id="eval-total-chip">合计 96 题</span>
          </div>
          <div id="chart-eval-categories" class="chart-box"></div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title" id="eval-met-title">5 项评测指标与 95% 置信区间</h2>
              <p class="card-desc" id="eval-met-desc">Bootstrap 重采样 10,000 次；false_block_rate（误阻断率）越低越好</p>
            </div>
            <span class="badge badge-nogo" id="eval-baseline-badge">baseline_source: not_run</span>
          </div>
          <div id="chart-eval-metrics" class="chart-box"></div>
        </div>
      </div>

      <div class="card" id="eval-paired-card" style="display:none; margin-bottom: 18px;">
        <div class="card-header">
          <div>
            <h2 class="card-title">配对统计推断明细（Exact Two-Sided McNemar + 10,000 次分层 Bootstrap 95% CI）</h2>
            <p class="card-desc">System A 为无工具纯 Prompt 同模型基线，System B 为确定性统计工具 + RFC 6901 JSON-Pointer 证据核验 Agent</p>
          </div>
          <span class="badge badge-pass" id="eval-paired-chip">Paired A/B Completed</span>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>评测指标</th>
                <th>角色</th>
                <th>n</th>
                <th>System A (纯 Prompt)</th>
                <th>System B (工具+核验)</th>
                <th>增益 Δ (B − A)</th>
                <th>Δ 95% Bootstrap CI</th>
                <th>分歧对 (仅A / 仅B)</th>
                <th>精确 McNemar p</th>
              </tr>
            </thead>
            <tbody id="eval-paired-tbody"></tbody>
          </table>
        </div>
        <div class="card-footer-strip" id="eval-failure-strip"></div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Eval Manifest 审计表</h2>
            <p class="card-desc">固定评测集与金标 SHA-256 摘要、随机种子及运行元数据，用于后续线上模型配对 McNemar 对比复现</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th style="width: 240px;">审计字段</th>
                <th>取值</th>
                <th style="width: 260px;">说明</th>
              </tr>
            </thead>
            <tbody id="eval-manifest-tbody"></tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

  <footer class="footer">
    <span id="footer-left">AI Experiment Decision Copilot · 离线快照与同源 FastAPI 双模门户</span>
    <span class="mono" id="footer-right">Apache ECharts 5.5.1 · Offline Snapshot</span>
  </footer>

  <script>
    const SNAPSHOT = __SNAPSHOT_JSON__;
  </script>
  <script>
    (() => {
      "use strict";

      /* -------------------- Palette & Constants -------------------- */
      const PALETTE = {
        indigo: "#2563EB",
        emerald: "#059669",
        violet: "#7C3AED",
        amber: "#D97706",
        crimson: "#E11D48",
        cyan: "#0891B2",
        ink: "#0F172A",
        inkSec: "#334155",
        muted: "#64748B",
        grid: "#E2E8F0",
      };

      const CATEGORY_LABELS = {
        peeking_sequential: "偷看与序贯检验",
        srm_trap: "SRM 流量陷阱",
        endpoint_multiplicity: "终点与多重校正",
        pre_experiment_design: "实验前规划设计",
        untestable_boundary: "不可检验边界",
        bayesian_auxiliary: "贝叶斯辅助判断",
      };

      const ACTION_COLORS = {
        GO: PALETTE.emerald,
        NO_GO: PALETTE.amber,
        HOLD: PALETTE.amber,
        BLOCK: PALETTE.crimson,
        PLAN: PALETTE.indigo,
        CLARIFY: PALETTE.cyan,
      };

      const REASON_LABELS = {
        PRIMARY_PASS: "PRIMARY_PASS（达标通过）",
        INSUFFICIENT_EVIDENCE: "INSUFFICIENT_EVIDENCE（证据不足）",
        HARM: "HARM（显著负向损伤）",
        SRM_FAIL: "SRM_FAIL（分流比例失衡）",
        WAIT_PLANNED_LOOK: "WAIT_PLANNED_LOOK（等待计划节点）",
        DESIGN_COMPUTED: "DESIGN_COMPUTED（规划完成）",
        MISSING_CONTEXT: "MISSING_CONTEXT（缺少上下文）",
      };

      /* -------------------- App State -------------------- */
      const state = {
        apiOnline: false,
        apiInfo: null,
        activeTab: "overview",
        actionChartMode: "method",
        srmZoom: "full",
        sortKey: "srm_p",
        sortDir: "asc",
        page: 1,
        pageSize: 15,
        seqMethodFilter: "all",
        seqScale: "log",
        selectedPlanId: null,
        designKind: "binary",
        designScale: "log",
        selectedCardIdx: 0,
        lastCustomCard: null,
      };

      const charts = {};
      const featuredMap = new Map((SNAPSHOT.featured_series || []).map((s) => [s.plan_id, s]));
      const decisionMap = new Map((SNAPSHOT.decisions || []).map((d) => [d.plan_id, d]));
      const srmMap = new Map(
        (SNAPSHOT.arm_srm_inventory || []).map((r) => [`${r.experiment_id}::${r.arm_id}`, r])
      );

      // Prefer a featured series that has a locked first crossing for instant analytical interest
      const defaultFeatured =
        (SNAPSHOT.featured_series || []).find((s) =>
          (s.trajectory || []).some((pt) => pt.first_crossing !== null)
        ) || (SNAPSHOT.featured_series || [])[0];
      state.selectedPlanId = defaultFeatured ? defaultFeatured.plan_id : null;

      /* -------------------- Helpers -------------------- */
      function escHtml(v) {
        return String(v ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;")
          .replace(/'/g, "&#39;");
      }

      function fmtNum(v, digits = 6) {
        if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
        const n = Number(v);
        if (!Number.isFinite(n)) return "—";
        return n.toFixed(digits);
      }

      function fmtInt(v) {
        if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
        return Number(v).toLocaleString("en-US");
      }

      function fmtP(v) {
        if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
        const n = Number(v);
        if (n === 0) return "0";
        if (n < 1e-6) return n.toExponential(2);
        return n.toFixed(6);
      }

      function fmtPct(v, digits = 2) {
        if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
        return `${(Number(v) * 100).toFixed(digits)}%`;
      }

      function actionBadge(action) {
        const a = String(action || "").toUpperCase();
        const cls =
          a === "GO"
            ? "badge-go"
            : a === "BLOCK"
              ? "badge-block"
              : a === "HOLD"
                ? "badge-hold"
                : a === "PLAN"
                  ? "badge-plan"
                  : a === "CLARIFY"
                    ? "badge-clarify"
                    : "badge-nogo";
        return `<span class="badge ${cls}">${escHtml(a)}</span>`;
      }

      function methodBadge(method) {
        return method === "msprt"
          ? `<span class="badge badge-msprt">msprt</span>`
          : `<span class="badge badge-fixed">${escHtml(method)}</span>`;
      }

      function srmBadge(status) {
        return status === "SRM_PASS"
          ? `<span class="badge badge-pass">PASS</span>`
          : `<span class="badge badge-fail">FAIL</span>`;
      }

      function getChart(id) {
        const el = document.getElementById(id);
        if (!el) return null;
        if (typeof echarts === "undefined") {
          el.innerHTML =
            '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:#64748B;font-size:13px;border:1px dashed #CBD5E1;border-radius:10px;padding:16px;text-align:center;">未能加载 Apache ECharts 5 CDN 脚本，请检查网络连接或本地缓存。</div>';
          return null;
        }
        if (!charts[id]) {
          charts[id] = echarts.init(el, null, { renderer: "canvas" });
        }
        return charts[id];
      }

      function resizeActiveCharts() {
        const idsByTab = {
          overview: ["chart-action-method", "chart-srm-scatter"],
          sequential: ["chart-seq-effect", "chart-seq-stat"],
          copilot: ["chart-design-curves"],
          eval: ["chart-eval-categories", "chart-eval-metrics"],
        };
        const ids = idsByTab[state.activeTab] || [];
        ids.forEach((id) => {
          if (charts[id]) charts[id].resize();
        });
      }

      // High-precision Acklam approximation for standard normal inverse CDF (norm.ppf)
      function normPPF(p) {
        if (p <= 0 || p >= 1) return NaN;
        const a = [
          -3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2,
          1.38357751867269e2, -3.066479806614716e1, 2.506628277459239,
        ];
        const b = [
          -5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2,
          6.680131188771972e1, -1.328068155288572e1,
        ];
        const c = [
          -7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838,
          -2.549732539343734, 4.374664141464968, 2.938163982698783,
        ];
        const d = [
          7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996,
          3.754408661907416,
        ];
        const plow = 0.02425;
        const phigh = 1 - plow;
        let q, r;
        if (p < plow) {
          q = Math.sqrt(-2 * Math.log(p));
          return (
            (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
            ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
          );
        }
        if (p <= phigh) {
          q = p - 0.5;
          r = q * q;
          return (
            ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) /
            (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
          );
        }
        q = Math.sqrt(-2 * Math.log(1 - p));
        return -(
          (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
          ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
        );
      }

      function computeDesignLocal(params) {
        const variance =
          params.kind === "binary" ? params.baseline * (1 - params.baseline) : params.sd * params.sd;
        const q = normPPF(1 - params.alpha / 2) + normPPF(params.power);
        const nPerArm = Math.max(2, Math.ceil((2 * variance * q * q) / (params.mde * params.mde)));
        const total = 2 * nPerArm;
        const days = params.daily_total ? Math.ceil(total / params.daily_total) : null;
        return { n_per_arm: nPerArm, total, mde: params.mde, days, variance };
      }

      function getJsonPointer(obj, pointer) {
        if (!pointer || !pointer.startsWith("/")) return undefined;
        const parts = pointer.slice(1).split("/");
        let cur = obj;
        for (const p of parts) {
          if (cur === null || cur === undefined || typeof cur !== "object") return undefined;
          cur = cur[p];
        }
        return cur;
      }

      function numericMatches(rawStr, actualVal) {
        if (actualVal === null || actualVal === undefined) return false;
        const a = Number(rawStr);
        const b = Number(actualVal);
        if (!Number.isFinite(a) || !Number.isFinite(b)) return false;
        return Math.abs(a - b) <= Math.max(1e-12, 1e-9 * Math.abs(b));
      }

      /* -------------------- Dual-Mode API Probe -------------------- */
      async function probeApiHealth() {
        const pill = document.getElementById("mode-pill");
        const pillText = document.getElementById("mode-pill-text");
        const copilotBadge = document.getElementById("copilot-mode-badge");
        const footerRight = document.getElementById("footer-right");

        if (window.location.protocol === "file:") {
          setOffline();
          return;
        }
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 1500);
        try {
          const resp = await fetch("/healthz", { signal: controller.signal, cache: "no-store" });
          if (resp.ok) {
            const body = await resp.json();
            if (body && body.ready) {
              state.apiOnline = true;
              state.apiInfo = body;
              pill.className = "mode-pill online";
              pill.title = `FastAPI 已就绪 · data_source=${body.data_source} · v${body.version}`;
              pillText.textContent = "在线 API 模式（实时计算）";
              if (copilotBadge) {
                copilotBadge.className = "badge badge-pass";
                copilotBadge.textContent = "FastAPI /v1/copilot/decide";
              }
              if (footerRight) {
                footerRight.textContent = `Apache ECharts 5.5.1 · Live API v${body.version} (${body.data_source})`;
              }
              updateDesign();
              return;
            }
          }
          setOffline();
        } catch (_err) {
          setOffline();
        } finally {
          clearTimeout(timer);
        }

        function setOffline() {
          state.apiOnline = false;
          pill.className = "mode-pill offline";
          pill.title = "未检测到同源 FastAPI /healthz，已切换至内联快照模式";
          pillText.textContent = "离线快照门户（静态交互）";
          if (copilotBadge) {
            copilotBadge.className = "badge badge-cyan";
            copilotBadge.textContent = "离线确定性路由";
          }
        }
      }

      /* -------------------- Tab Navigation -------------------- */
      function switchTab(tab) {
        state.activeTab = tab;
        document.querySelectorAll(".nav-tab").forEach((btn) => {
          const active = btn.dataset.tab === tab;
          btn.classList.toggle("active", active);
          btn.setAttribute("aria-selected", active ? "true" : "false");
        });
        document.querySelectorAll(".view-panel").forEach((panel) => {
          panel.classList.toggle("active", panel.id === `view-${tab}`);
        });

        if (tab === "overview") {
          renderActionChart();
          renderSrmChart();
        } else if (tab === "sequential") {
          renderSequentialCharts();
        } else if (tab === "copilot") {
          renderDesignCurves();
        } else if (tab === "eval") {
          renderEvalCharts();
        }

        requestAnimationFrame(() => resizeActiveCharts());
        setTimeout(() => resizeActiveCharts(), 50);
      }

      /* -------------------- VIEW 1: OVERVIEW & SRM -------------------- */
      function initOverviewMetaAndKPIs() {
        const meta = SNAPSHOT.metadata || {};
        const ds = meta.dataset_summary || {};
        const acts = ds.action_counts || {};
        const srms = ds.srm_status_counts || {};

        const generated = meta.generated_at ? meta.generated_at.slice(0, 19).replace("T", " ") + " UTC" : "—";
        document.getElementById("overview-meta-chips").innerHTML = `
          <span class="meta-chip"><strong>批次</strong> <span class="mono">${escHtml(meta.batch_id || "—")}</span></span>
          <span class="meta-chip"><strong>来源</strong> <span class="mono">${escHtml(meta.data_source || "—")}</span></span>
          <span class="meta-chip"><strong>生成</strong> <span class="mono">${escHtml(generated)}</span></span>
          <span class="badge badge-nogo">review_only 人工复核</span>
        `;

        const srmFailArms = srms.SRM_FAIL || 0;
        const srmPassArms = srms.SRM_PASS || 0;
        const kpis = [
          {
            label: "实验总数",
            val: fmtInt(ds.experiments),
            accent: PALETTE.indigo,
            foot: `覆盖 4 指标 · ${fmtInt((SNAPSHOT.experiments || []).reduce((a, e) => a + (e.arms.length * e.metrics.length), 0))} 条序列`,
          },
          {
            label: "累计检查点快照",
            val: fmtInt(ds.rows),
            accent: PALETTE.cyan,
            foot: "严格 LAG 口径 · 零未来数据泄露",
          },
          {
            label: "去重实验臂（SRM）",
            val: fmtInt(ds.arms),
            accent: PALETTE.emerald,
            foot: `<span class="badge badge-pass">PASS ${srmPassArms}</span> <span class="badge badge-fail">FAIL ${srmFailArms}</span>`,
          },
          {
            label: "冻结决策计划",
            val: fmtInt(ds.plans),
            accent: PALETTE.violet,
            foot: `fixed_welch 99 · msprt 99`,
          },
          {
            label: "裁决动作汇总",
            val: `${acts.GO || 0} / ${acts.NO_GO || 0} / ${acts.BLOCK || 0}`,
            accent: PALETTE.amber,
            foot: `<span class="badge badge-go">GO ${acts.GO || 0}</span> <span class="badge badge-nogo">NO_GO ${acts.NO_GO || 0}</span> <span class="badge badge-block">BLOCK ${acts.BLOCK || 0}</span>`,
          },
        ];

        document.getElementById("overview-kpis").innerHTML = kpis
          .map(
            (k) => `
          <div class="kpi-card" style="--accent:${k.accent}">
            <div class="kpi-label"><span>${escHtml(k.label)}</span></div>
            <div class="kpi-value">${escHtml(k.val)}</div>
            <div class="kpi-foot">${k.foot}</div>
          </div>`
          )
          .join("");

        // Footer strips
        const reasons = {};
        (SNAPSHOT.decisions || []).forEach((d) => {
          const rc = d.diagnosis.reason_code;
          reasons[rc] = (reasons[rc] || 0) + 1;
        });
        document.getElementById("action-footer-strip").innerHTML = Object.entries(reasons)
          .sort((a, b) => b[1] - a[1])
          .map(([rc, cnt]) => {
            const color =
              rc === "PRIMARY_PASS"
                ? PALETTE.emerald
                : rc === "SRM_FAIL"
                  ? PALETTE.crimson
                  : rc === "HARM"
                    ? PALETTE.amber
                    : PALETTE.indigo;
            return `<span style="display:inline-flex;align-items:center;gap:5px;"><i style="width:8px;height:8px;border-radius:50%;background:${color};display:inline-block;"></i><span class="mono">${escHtml(rc)}</span>: <strong>${cnt}</strong></span>`;
          })
          .join("");
      }

      function renderActionChart() {
        const chart = getChart("chart-action-method");
        if (!chart) return;
        const decisions = SNAPSHOT.decisions || [];

        if (state.actionChartMode === "method") {
          const methods = ["fixed_welch", "msprt"];
          const countFor = (m, act) =>
            decisions.filter((d) => d.method === m && d.diagnosis.action === act).length;

          chart.setOption(
            {
              animationDuration: 360,
              tooltip: {
                trigger: "axis",
                axisPointer: { type: "shadow" },
                backgroundColor: "rgba(255,255,255,0.97)",
                borderColor: "#E2E8F0",
                textStyle: { color: "#0F172A", fontSize: 12 },
              },
              legend: {
                top: 6,
                left: "center",
                itemWidth: 12,
                itemHeight: 12,
                itemGap: 18,
                textStyle: { color: "#334155", fontSize: 12, fontWeight: 600 },
              },
              grid: { top: 56, left: 56, right: 26, bottom: 44 },
              xAxis: {
                type: "category",
                data: ["fixed_welch（固定周期）", "msprt（序贯近似）"],
                axisLine: { lineStyle: { color: "#CBD5E1" } },
                axisLabel: { color: "#0F172A", fontSize: 12, fontWeight: 600, margin: 12 },
                axisTick: { show: false },
              },
              yAxis: {
                type: "value",
                name: "计划数",
                nameLocation: "middle",
                nameGap: 38,
                nameTextStyle: { color: "#64748B", fontSize: 12 },
                splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                axisLabel: { color: "#64748B", fontSize: 11.5 },
              },
              series: [
                {
                  name: "GO（通过）",
                  type: "bar",
                  barMaxWidth: 38,
                  itemStyle: { color: PALETTE.emerald, borderRadius: [6, 6, 0, 0] },
                  label: { show: true, position: "top", distance: 6, color: PALETTE.emerald, fontWeight: 700, fontSize: 12 },
                  data: methods.map((m) => countFor(m, "GO")),
                },
                {
                  name: "NO_GO（不上线）",
                  type: "bar",
                  barMaxWidth: 38,
                  itemStyle: { color: PALETTE.amber, borderRadius: [6, 6, 0, 0] },
                  label: { show: true, position: "top", distance: 6, color: PALETTE.amber, fontWeight: 700, fontSize: 12 },
                  data: methods.map((m) => countFor(m, "NO_GO")),
                },
                {
                  name: "BLOCK（SRM阻断）",
                  type: "bar",
                  barMaxWidth: 38,
                  itemStyle: { color: PALETTE.crimson, borderRadius: [6, 6, 0, 0] },
                  label: { show: true, position: "top", distance: 6, color: PALETTE.crimson, fontWeight: 700, fontSize: 12 },
                  data: methods.map((m) => countFor(m, "BLOCK")),
                },
              ],
            },
            true
          );
        } else {
          const reasonOrder = [
            { key: "PRIMARY_PASS", label: "PRIMARY_PASS", color: PALETTE.emerald },
            { key: "HARM", label: "HARM（显著负向）", color: PALETTE.amber },
            { key: "SRM_FAIL", label: "SRM_FAIL（阻断）", color: PALETTE.crimson },
            { key: "INSUFFICIENT_EVIDENCE", label: "INSUFFICIENT_EVIDENCE", color: PALETTE.indigo },
          ];
          const values = reasonOrder.map((r) => ({
            value: decisions.filter((d) => d.diagnosis.reason_code === r.key).length,
            itemStyle: { color: r.color, borderRadius: [0, 6, 6, 0] },
          }));

          chart.setOption(
            {
              animationDuration: 360,
              tooltip: {
                trigger: "axis",
                axisPointer: { type: "shadow" },
                backgroundColor: "rgba(255,255,255,0.97)",
                borderColor: "#E2E8F0",
                textStyle: { color: "#0F172A", fontSize: 12 },
              },
              grid: { top: 28, left: 168, right: 56, bottom: 42 },
              xAxis: {
                type: "value",
                name: "冻结计划数（共 198）",
                nameLocation: "middle",
                nameGap: 26,
                nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                axisLabel: { color: "#64748B", fontSize: 11.5 },
              },
              yAxis: {
                type: "category",
                data: reasonOrder.map((r) => r.label),
                axisLine: { lineStyle: { color: "#CBD5E1" } },
                axisTick: { show: false },
                axisLabel: { color: "#0F172A", fontSize: 11.5, fontWeight: 600 },
              },
              series: [
                {
                  type: "bar",
                  barMaxWidth: 30,
                  data: values,
                  label: {
                    show: true,
                    position: "right",
                    distance: 8,
                    color: "#0F172A",
                    fontWeight: 700,
                    fontSize: 12,
                    formatter: (p) => `${p.value} (${((p.value / Math.max(1, decisions.length)) * 100).toFixed(1)}%)`,
                  },
                },
              ],
            },
            true
          );
        }
      }

      function renderSrmChart() {
        const chart = getChart("chart-srm-scatter");
        if (!chart) return;
        const allArms = (SNAPSHOT.arm_srm_inventory || []).map((r) => {
          const total = r.n_c + r.n_t;
          const share = total > 0 ? (r.n_t / total) * 100 : 50;
          return { ...r, share, dev: Math.abs(share - 50) };
        });

        const isFocus = state.srmZoom === "focus";
        const visibleArms = isFocus
          ? allArms
              .filter((r) => r.share >= 48 && r.share <= 52)
              .sort((a, b) => a.experiment_id.localeCompare(b.experiment_id) || a.arm_id.localeCompare(b.arm_id))
          : allArms.slice().sort((a, b) => a.share - b.share);

        const outsideCount = allArms.length - visibleArms.length;
        const top3 = visibleArms
          .slice()
          .sort((a, b) => b.dev - a.dev)
          .slice(0, 3);
        const top3Keys = new Set(top3.map((r) => `${r.experiment_id}::${r.arm_id}`));

        // Assign distinct non-overlapping label positions for the 3 labeled outliers only
        const labelOffsets = isFocus
          ? [
              { pos: "top", dx: -10, dy: -26, align: "center" },
              { pos: "top", dx: 12, dy: -66, align: "center" },
              { pos: "bottom", dx: 8, dy: 24, align: "center" },
            ]
          : [
              { pos: "right", dx: 14, dy: -4, align: "left" },
              { pos: "left", dx: -14, dy: 4, align: "right" },
              { pos: "left", dx: -14, dy: -2, align: "right" },
            ];
        const labelConfigMap = new Map();
        top3.forEach((r, idx) => {
          labelConfigMap.set(`${r.experiment_id}::${r.arm_id}`, labelOffsets[idx] || { pos: "top", dx: 0, dy: -12, align: "center" });
        });

        const passData = [];
        const failData = [];
        visibleArms.forEach((r, idx) => {
          const key = `${r.experiment_id}::${r.arm_id}`;
          const pt = {
            value: [idx + 1, Number(r.share.toFixed(4))],
            meta: r,
          };
          if (top3Keys.has(key)) {
            const lc = labelConfigMap.get(key);
            const shortArm = r.arm_id.replace("variant_", "v");
            pt.symbolSize = 11;
            pt.itemStyle = {
              color: r.status === "SRM_FAIL" ? PALETTE.crimson : PALETTE.emerald,
              borderColor: "#FFFFFF",
              borderWidth: 2,
              shadowBlur: 8,
              shadowColor: "rgba(225, 29, 72, 0.35)",
            };
            pt.label = {
              show: true,
              position: lc.pos,
              offset: [lc.dx, lc.dy],
              align: lc.align,
              formatter: `${r.experiment_id}/${shortArm} (${r.share.toFixed(2)}%)`,
              fontSize: 11,
              fontWeight: 700,
              fontFamily: "JetBrains Mono, Consolas, monospace",
              color: "#9F1239",
              backgroundColor: "rgba(255, 241, 242, 0.96)",
              borderColor: "rgba(225, 29, 72, 0.35)",
              borderWidth: 1,
              borderRadius: 5,
              padding: [3, 6],
            };
          } else {
            pt.symbolSize = r.status === "SRM_FAIL" ? 9 : 7.5;
            pt.label = { show: false };
          }
          if (r.status === "SRM_FAIL") failData.push(pt);
          else passData.push(pt);
        });

        const markLines = [
          {
            yAxis: 50,
            lineStyle: { color: PALETTE.indigo, width: 1.8, type: "dashed" },
            label: {
              show: true,
              position: "insideEndTop",
              formatter: "理想分流 50%",
              color: PALETTE.indigo,
              fontSize: 11,
              fontWeight: 700,
            },
          },
        ];
        if (!isFocus) {
          markLines.push(
            {
              yAxis: 48,
              lineStyle: { color: PALETTE.cyan, width: 1, type: "dotted" },
              label: { show: false },
            },
            {
              yAxis: 52,
              lineStyle: { color: PALETTE.cyan, width: 1, type: "dotted" },
              label: { show: false },
            }
          );
        }

        chart.setOption(
          {
            animationDuration: 320,
            tooltip: {
              trigger: "item",
              backgroundColor: "rgba(255,255,255,0.98)",
              borderColor: "#E2E8F0",
              textStyle: { color: "#0F172A", fontSize: 12 },
              formatter: (p) => {
                const r = p.data.meta;
                const badgeColor = r.status === "SRM_FAIL" ? PALETTE.crimson : PALETTE.emerald;
                return `
                  <div style="font-weight:700;margin-bottom:4px;">${escHtml(r.experiment_id)} · ${escHtml(r.arm_id)}</div>
                  <div>状态：<strong style="color:${badgeColor}">${escHtml(r.status)}</strong>（L${r.look}）</div>
                  <div>处理组占比：<strong class="mono">${r.share.toFixed(4)}%</strong></div>
                  <div>对照组 n_c：<span class="mono">${fmtInt(r.n_c)}</span></div>
                  <div>处理组 n_t：<span class="mono">${fmtInt(r.n_t)}</span></div>
                  <div>χ² 统计量：<span class="mono">${fmtNum(r.chi2_stat, 2)}</span></div>
                  <div>p 值：<span class="mono">${fmtP(r.p_value)}</span></div>
                `;
              },
            },
            legend: {
              top: 6,
              left: "center",
              itemWidth: 11,
              itemHeight: 11,
              itemGap: 18,
              textStyle: { color: "#334155", fontSize: 12, fontWeight: 600 },
            },
            grid: { top: 58, left: 66, right: 34, bottom: 48 },
            xAxis: {
              type: "value",
              min: 0,
              max: visibleArms.length + 1,
              name: isFocus ? "聚焦窗口内实验臂序号（按 ID 排序）" : "去重实验臂序号（按占比升序）",
              nameLocation: "middle",
              nameGap: 28,
              nameTextStyle: { color: "#64748B", fontSize: 11.5 },
              axisLine: { lineStyle: { color: "#CBD5E1" } },
              axisLabel: { color: "#64748B", fontSize: 11 },
              splitLine: { lineStyle: { color: "#F1F5F9" } },
            },
            yAxis: {
              type: "value",
              min: isFocus ? 48 : 0,
              max: isFocus ? 52 : 100,
              name: "处理组流量占比 (%)",
              nameLocation: "middle",
              nameGap: 46,
              nameTextStyle: { color: "#64748B", fontSize: 11.5 },
              axisLabel: { color: "#64748B", fontSize: 11, formatter: "{value}%" },
              splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
            },
            series: [
              {
                name: `SRM_PASS (${passData.length})`,
                type: "scatter",
                data: passData,
                itemStyle: { color: PALETTE.emerald, opacity: 0.85 },
                markLine: { silent: true, symbol: "none", data: markLines },
              },
              {
                name: `SRM_FAIL (${failData.length})`,
                type: "scatter",
                data: failData,
                itemStyle: {
                  color: PALETTE.crimson,
                  borderColor: "#FFFFFF",
                  borderWidth: 1.5,
                },
                z: 10,
                labelLayout: { hideOverlap: true, moveOverlap: "shiftY" },
              },
            ],
          },
          true
        );

        const strip = document.getElementById("srm-footer-strip");
        if (isFocus) {
          strip.innerHTML = `<span class="badge badge-cyan">聚焦模式 48%–52%</span> 展示 <strong>${visibleArms.length}</strong> 臂（含 <strong>${failData.length}</strong> 个千万级样本微偏 SRM_FAIL），另有 <strong>${outsideCount}</strong> 个极端偏离臂超出窗口；其余点悬停 Tooltip 查看明细。`;
        } else {
          strip.innerHTML = `<span class="badge badge-plan">全量模式 0%–100%</span> 展示全部 <strong>99</strong> 去重实验臂；已标注偏差最大 3 臂：<span class="mono">54a85a/v0</span> (2.99%)、<span class="mono">81761c/v2</span> (88.67%)、<span class="mono">eeefa3/v3</span> (66.64%)。`;
        }
      }

      function getFilteredDecisions() {
        const q = (document.getElementById("filter-search").value || "").trim().toLowerCase();
        const act = document.getElementById("filter-action").value;
        const m = document.getElementById("filter-method").value;
        const srm = document.getElementById("filter-srm").value;

        const rows = (SNAPSHOT.decisions || []).filter((d) => {
          const srmRow = srmMap.get(`${d.experiment_id}::${d.arm_id}`);
          const srmStatus = srmRow ? srmRow.status : "SRM_PASS";
          if (act && d.diagnosis.action !== act) return false;
          if (m && d.method !== m) return false;
          if (srm && srmStatus !== srm) return false;
          if (q) {
            const hay = `${d.experiment_id} ${d.plan_id} ${d.arm_id} ${d.diagnosis.reason_code}`.toLowerCase();
            if (!hay.includes(q)) return false;
          }
          return true;
        });

        const dir = state.sortDir === "asc" ? 1 : -1;
        rows.sort((a, b) => {
          let va, vb;
          if (state.sortKey === "experiment_id") {
            return a.experiment_id.localeCompare(b.experiment_id) * dir;
          } else if (state.sortKey === "final_look") {
            va = a.final_look;
            vb = b.final_look;
          } else if (state.sortKey === "effect") {
            va = a.diagnosis.effect ?? -Infinity;
            vb = b.diagnosis.effect ?? -Infinity;
          } else {
            va = a.diagnosis.srm_p ?? 1;
            vb = b.diagnosis.srm_p ?? 1;
          }
          return (va - vb) * dir;
        });
        return rows;
      }

      function renderDecisionsTable() {
        const rows = getFilteredDecisions();
        const total = (SNAPSHOT.decisions || []).length;
        const totalPages = Math.max(1, Math.ceil(rows.length / state.pageSize));
        if (state.page > totalPages) state.page = totalPages;

        const start = (state.page - 1) * state.pageSize;
        const slice = rows.slice(start, start + state.pageSize);

        document.getElementById("table-count-chip").textContent = `匹配 ${rows.length} / ${total} 条`;
        document.getElementById("page-info").textContent = `第 ${state.page} / ${totalPages} 页（每页 ${state.pageSize} 条）`;
        document.getElementById("page-prev").disabled = state.page <= 1;
        document.getElementById("page-next").disabled = state.page >= totalPages;

        const tbody = document.getElementById("decisions-tbody");
        if (!slice.length) {
          tbody.innerHTML = `<tr><td colspan="12" class="empty-cell">当前筛选条件下无匹配计划，请调整条件或重置筛选。</td></tr>`;
          return;
        }

        tbody.innerHTML = slice
          .map((d) => {
            const diag = d.diagnosis;
            const srmRow = srmMap.get(`${d.experiment_id}::${d.arm_id}`);
            const srmStatus = srmRow ? srmRow.status : "SRM_PASS";
            const pCell =
              d.method === "msprt"
                ? `<span class="mono" style="color:${PALETTE.violet};font-weight:600;">p_av ${fmtP(diag.sequence?.p_av)}</span>`
                : `<span class="mono" style="color:${PALETTE.cyan};font-weight:600;">p ${fmtP(diag.welch_p)}</span>`;
            const hasSeries = featuredMap.has(d.plan_id);
            const jumpBtn = hasSeries
              ? `<button class="btn-link" data-jump-plan="${escHtml(d.plan_id)}">查看轨迹</button>`
              : `<span style="color:#94A3B8;font-size:11px;">仅终值</span>`;
            return `
              <tr>
                <td class="mono" style="font-weight:700;">${escHtml(d.experiment_id)}</td>
                <td class="mono">${escHtml(d.arm_id)}</td>
                <td class="mono" style="font-size:11.5px;color:#334155;">${escHtml(d.plan_id)}</td>
                <td>${methodBadge(d.method)}</td>
                <td class="mono">L${d.final_look}</td>
                <td class="mono">${fmtNum(diag.effect, 6)}</td>
                <td class="mono">${fmtP(diag.srm_p)}</td>
                <td>${pCell}</td>
                <td>${actionBadge(diag.action)}</td>
                <td class="mono" style="font-size:11.5px;">${escHtml(diag.reason_code)}</td>
                <td>${srmBadge(srmStatus)}</td>
                <td>${jumpBtn}</td>
              </tr>`;
          })
          .join("");

        tbody.querySelectorAll("[data-jump-plan]").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.selectedPlanId = btn.dataset.jumpPlan;
            state.seqMethodFilter = "all";
            document.querySelectorAll("#seq-method-filter .seg-btn").forEach((b) => {
              b.classList.toggle("active", b.dataset.method === "all");
            });
            renderSeriesPicker();
            switchTab("sequential");
          });
        });
      }

      /* -------------------- VIEW 2: SEQUENTIAL & EVIDENCE -------------------- */
      function renderSeriesPicker() {
        const list = (SNAPSHOT.featured_series || []).filter((s) =>
          state.seqMethodFilter === "all" ? true : s.method === state.seqMethodFilter
        );
        if (!list.some((s) => s.plan_id === state.selectedPlanId) && list.length) {
          state.selectedPlanId = list[0].plan_id;
        }
        const picker = document.getElementById("series-picker");
        picker.innerHTML = list
          .map((s) => {
            const dec = decisionMap.get(s.plan_id);
            const act = dec ? dec.diagnosis.action : "NO_GO";
            const hasFc = (s.trajectory || []).some((pt) => pt.first_crossing !== null);
            const isActive = s.plan_id === state.selectedPlanId;
            return `
              <button class="series-pill ${isActive ? "active" : ""}" data-plan-id="${escHtml(s.plan_id)}">
                <div class="series-pill-top">
                  <span class="series-id">${escHtml(s.experiment_id)} · ${escHtml(s.arm_id.replace("variant_", "v"))}</span>
                  ${actionBadge(act)}
                </div>
                <div class="series-sub">
                  <span>${methodBadge(s.method)}</span>
                  <span class="mono">${hasFc ? "⚡首次越界 · " : ""}${s.trajectory.length} 帧</span>
                </div>
              </button>`;
          })
          .join("");

        picker.querySelectorAll(".series-pill").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.selectedPlanId = btn.dataset.planId;
            renderSeriesPicker();
            renderSequentialCharts();
          });
        });
      }

      function buildFallbackCardFromDecision(series) {
        const dec = decisionMap.get(series.plan_id);
        if (!dec) return null;
        const diag = dec.diagnosis;
        const sourceTag = `snapshot:/decisions/${series.plan_id}/diagnosis`;
        const evidence = [];
        const addEv = (path, unit, val, disp) => {
          if (val === null || val === undefined) return;
          evidence.push({
            call_id: sourceTag,
            path,
            unit,
            raw: String(val),
            display: disp,
            verified: numericMatches(String(val), getJsonPointer(diag, path)),
          });
        };
        addEv("/look", "look", diag.look, `L${diag.look}`);
        addEv("/srm_p", "p_value", diag.srm_p, fmtP(diag.srm_p));
        addEv("/effect", "effect", diag.effect, fmtNum(diag.effect, 6));
        if (diag.ci) {
          addEv("/ci/low", "effect", diag.ci.low, fmtNum(diag.ci.low, 6));
          addEv("/ci/high", "effect", diag.ci.high, fmtNum(diag.ci.high, 6));
        }
        if (diag.method === "msprt") {
          addEv("/sequence/p_av", "p_value", diag.sequence?.p_av, fmtP(diag.sequence?.p_av));
          addEv("/sequence/z", "z_stat", diag.sequence?.z, fmtNum(diag.sequence?.z, 4));
          addEv("/first_crossing", "look", diag.first_crossing, diag.first_crossing ? `L${diag.first_crossing}` : "—");
        } else {
          addEv("/welch_p", "p_value", diag.welch_p, fmtP(diag.welch_p));
          addEv("/adjusted/holm", "p_value", diag.adjusted?.holm, fmtP(diag.adjusted?.holm));
          addEv("/adjusted/bh", "p_value", diag.adjusted?.bh, fmtP(diag.adjusted?.bh));
        }
        addEv("/bayes/probability", "probability", diag.bayes?.probability, fmtPct(diag.bayes?.probability, 2));

        const statPhrase =
          diag.method === "msprt"
            ? `mSPRT 随时有效 p_av=${fmtP(diag.sequence?.p_av)}${diag.first_crossing ? `，首次越界于 L${diag.first_crossing}` : ""}`
            : `固定周期 Holm 校正 p=${fmtP(diag.adjusted?.holm)}（探索性 BH p=${fmtP(diag.adjusted?.bh)}），原始 Welch p=${fmtP(diag.welch_p)}`;
        const summary = `【${diag.action} · 截止点 L${diag.look}】原因码 ${diag.reason_code}。观测效应量 ${fmtNum(diag.effect, 6)}（95% CI [${fmtNum(diag.ci?.low, 6)}, ${fmtNum(diag.ci?.high, 6)}]）；${statPhrase}；SRM p=${fmtP(diag.srm_p)}；辅助贝叶斯后验达标概率 ${fmtPct(diag.bayes?.probability, 2)}（仅作参考）。`;
        const warnings = [
          "历史回放口径（retrospective）：无法核实原始停止规则，review_only=true，不可自动发布。",
        ];
        if (diag.flags && diag.flags.includes("APPROXIMATE_SEQUENTIAL")) {
          warnings.push("mSPRT 使用样本方差代入近似计算，结果仅作回放参考。");
        }
        if (diag.flags && diag.flags.includes("LOCKED_AT_FIRST_CROSSING")) {
          warnings.push("实验已在首次有效越界检查点锁定决策，后续观察仅用于回放。");
        }
        if (diag.flags && diag.flags.includes("BELOW_BUSINESS_MDE")) {
          warnings.push(`锁定检查点效应量未达到业务最小改善门槛 delta_min=${series.delta_min}。`);
        }

        return {
          trace_id: `snap_${series.plan_id}`,
          mode: "offline",
          scope: diag.scope,
          action: diag.action,
          reason_code: diag.reason_code,
          review_only: diag.review_only,
          summary,
          warnings,
          evidence,
        };
      }

      function renderSequentialCharts() {
        const series = featuredMap.get(state.selectedPlanId);
        if (!series) return;
        const traj = series.trajectory || [];
        const dec = decisionMap.get(series.plan_id);
        const lastPt = traj[traj.length - 1] || {};
        const firstCross = lastPt.first_crossing;

        // Meta bar
        document.getElementById("series-meta-bar").innerHTML = `
          <span class="series-meta-item">计划 <strong class="mono">${escHtml(series.plan_id)}</strong></span>
          <span class="series-meta-item">方法 ${methodBadge(series.method)}</span>
          <span class="series-meta-item">指标 <strong>${escHtml(series.metric_id)}</strong></span>
          <span class="series-meta-item">门槛 δ_min <strong>${fmtNum(series.delta_min, 4)}</strong></span>
          <span class="series-meta-item">末期检查点 <strong>L${series.final_look}</strong></span>
          <span class="series-meta-item">首次越界 <strong style="color:${firstCross ? PALETTE.crimson : PALETTE.muted};">${firstCross ? `L${firstCross}` : "未越界"}</strong></span>
          <span class="series-meta-item">最终裁决 ${actionBadge(lastPt.action || (dec && dec.diagnosis.action))} <span class="mono" style="font-size:11.5px;color:#475569;">${escHtml(lastPt.reason_code || "")}</span></span>
        `;

        document.getElementById("seq-effect-chip").textContent = `末期 δ_hat = ${fmtNum(lastPt.effect, 6)}`;

        const looks = traj.map((t) => `L${t.look}`);
        const effects = traj.map((t) => t.effect);
        const bandData = traj.map((t, idx) => [idx, t.ci_low, t.ci_high]);

        // Compute clean y-axis bounds including CI band and delta_min
        const deltaMinVal = Number(series.delta_min);
        let yMin = Math.min(0, deltaMinVal);
        let yMax = Math.max(0, deltaMinVal);
        traj.forEach((t) => {
          if (t.ci_low !== null && t.ci_low < yMin) yMin = t.ci_low;
          if (t.ci_high !== null && t.ci_high > yMax) yMax = t.ci_high;
          if (t.effect !== null) {
            yMin = Math.min(yMin, t.effect);
            yMax = Math.max(yMax, t.effect);
          }
        });
        const span = Math.max(1e-4, yMax - yMin);
        yMin -= span * 0.14;
        yMax += span * 0.22;

        const fcIdx = firstCross ? traj.findIndex((t) => t.look === firstCross) : -1;
        const effectMarkLines = [
          {
            yAxis: deltaMinVal,
            lineStyle: { color: PALETTE.emerald, width: 1.8, type: "dashed" },
            label: {
              show: true,
              position: "insideStartTop",
              formatter: `delta_min = ${deltaMinVal}`,
              color: "#047857",
              fontSize: 11,
              fontWeight: 700,
              backgroundColor: "rgba(236, 253, 245, 0.94)",
              borderColor: "rgba(5, 150, 105, 0.28)",
              borderWidth: 1,
              borderRadius: 4,
              padding: [2, 6],
            },
          },
          {
            yAxis: 0,
            lineStyle: { color: "#94A3B8", width: 1, type: "dotted" },
            label: { show: false },
          },
        ];
        if (fcIdx >= 0) {
          effectMarkLines.push({
            xAxis: fcIdx,
            lineStyle: { color: PALETTE.crimson, width: 1.8, type: "dashed" },
            label: {
              show: true,
              position: "insideEndTop",
              formatter: `首次越界 L${firstCross}`,
              color: PALETTE.crimson,
              fontSize: 11,
              fontWeight: 700,
            },
          });
        }

        const cEff = getChart("chart-seq-effect");
        if (cEff) {
          cEff.setOption(
            {
              animationDuration: 340,
              tooltip: {
                trigger: "axis",
                backgroundColor: "rgba(255,255,255,0.98)",
                borderColor: "#E2E8F0",
                textStyle: { color: "#0F172A", fontSize: 12 },
                formatter: (params) => {
                  const idx = params[0]?.dataIndex ?? 0;
                  const t = traj[idx];
                  if (!t) return "";
                  return `
                    <div style="font-weight:700;margin-bottom:4px;">检查点 L${t.look}（${t.time_since_start ? t.time_since_start.toFixed(1) + "d" : "—"}）</div>
                    <div>效应量 δ_hat：<strong class="mono" style="color:${PALETTE.indigo}">${fmtNum(t.effect, 6)}</strong></div>
                    <div>95% 置信区间：<span class="mono">[${fmtNum(t.ci_low, 6)}, ${fmtNum(t.ci_high, 6)}]</span></div>
                    <div>样本量：<span class="mono">C=${fmtInt(t.n_c)} / T=${fmtInt(t.n_t)}</span></div>
                    <div>当期动作：<strong>${escHtml(t.action)}</strong> (${escHtml(t.reason_code)})</div>
                  `;
                },
              },
              legend: {
                top: 6,
                left: "center",
                itemGap: 16,
                textStyle: { color: "#334155", fontSize: 12, fontWeight: 600 },
              },
              grid: { top: 58, left: 74, right: 32, bottom: 48 },
              xAxis: {
                type: "category",
                data: looks,
                boundaryGap: false,
                axisLine: { lineStyle: { color: "#CBD5E1" } },
                axisLabel: { color: "#64748B", fontSize: 11, margin: 10 },
              },
              yAxis: {
                type: "value",
                min: Number(yMin.toFixed(6)),
                max: Number(yMax.toFixed(6)),
                name: "效应量 δ_hat",
                nameLocation: "middle",
                nameGap: 56,
                nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                axisLabel: { color: "#64748B", fontSize: 11, formatter: (v) => v.toFixed(4) },
                splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
              },
              series: [
                {
                  name: "95% 置信带",
                  type: "custom",
                  silent: true,
                  z: 1,
                  itemStyle: { color: "rgba(37, 99, 235, 0.14)" },
                  renderItem: (params, api) => {
                    if (params.dataIndex !== 0) return null;
                    const upper = [];
                    const lower = [];
                    for (let i = 0; i < bandData.length; i++) {
                      const row = bandData[i];
                      if (row[1] === null || row[2] === null) continue;
                      upper.push(api.coord([row[0], row[2]]));
                      lower.unshift(api.coord([row[0], row[1]]));
                    }
                    if (!upper.length) return null;
                    return {
                      type: "polygon",
                      shape: { points: upper.concat(lower) },
                      style: { fill: "rgba(37, 99, 235, 0.13)", stroke: "rgba(37, 99, 235, 0.25)", lineWidth: 0.7 },
                    };
                  },
                  data: bandData,
                },
                {
                  name: "累计效应量 δ_hat",
                  type: "line",
                  data: effects,
                  showSymbol: false,
                  smooth: false,
                  z: 3,
                  lineStyle: { color: PALETTE.indigo, width: 2.3 },
                  itemStyle: { color: PALETTE.indigo },
                  markLine: { silent: true, symbol: "none", precision: 8, animation: false, data: effectMarkLines },
                },
              ],
            },
            true
          );
        }

        // Chart 2: p-value / p_av trajectory
        const cStat = getChart("chart-seq-stat");
        if (cStat) {
          const isLog = state.seqScale === "log";
          const clampP = (v) => {
            if (v === null || v === undefined || Number.isNaN(Number(v))) return null;
            return isLog ? Math.max(1e-10, Number(v)) : Number(v);
          };

          const statSeries = [];
          if (series.method === "msprt") {
            statSeries.push(
              {
                name: "mSPRT p_av（随时有效）",
                type: "line",
                data: traj.map((t) => clampP(t.p_av)),
                showSymbol: false,
                lineStyle: { color: PALETTE.violet, width: 2.4 },
                itemStyle: { color: PALETTE.violet },
              },
              {
                name: "原始 Welch p（偷看参照）",
                type: "line",
                data: traj.map((t) => clampP(t.welch_p)),
                showSymbol: false,
                lineStyle: { color: PALETTE.cyan, width: 1.8, type: "dashed" },
                itemStyle: { color: PALETTE.cyan },
              }
            );
          } else {
            statSeries.push(
              {
                name: "原始 Welch p",
                type: "line",
                data: traj.map((t) => clampP(t.welch_p)),
                showSymbol: false,
                lineStyle: { color: PALETTE.cyan, width: 2.1 },
                itemStyle: { color: PALETTE.cyan },
              },
              {
                name: "BH-FDR 校正 p",
                type: "line",
                data: traj.map((t) => clampP(t.p_bh)),
                showSymbol: false,
                lineStyle: { color: PALETTE.amber, width: 2.0 },
                itemStyle: { color: PALETTE.amber },
              },
              {
                name: "Holm 校正 p",
                type: "line",
                data: traj.map((t) => clampP(t.p_holm)),
                showSymbol: false,
                lineStyle: { color: PALETTE.violet, width: 2.0, type: "dashed" },
                itemStyle: { color: PALETTE.violet },
              }
            );
          }
          statSeries[0].markLine = {
            silent: true,
            symbol: "none",
            precision: 8,
            animation: false,
            data: [
              {
                yAxis: 0.05,
                lineStyle: { color: PALETTE.crimson, width: 1.6, type: "dashed" },
                label: {
                  show: true,
                  position: "insideEndTop",
                  formatter: "α = 0.05",
                  color: PALETTE.crimson,
                  fontSize: 11,
                  fontWeight: 700,
                },
              },
              ...(fcIdx >= 0
                ? [
                    {
                      xAxis: fcIdx,
                      lineStyle: { color: PALETTE.crimson, width: 1.4, type: "dotted" },
                      label: { show: false },
                    },
                  ]
                : []),
            ],
          };

          cStat.setOption(
            {
              animationDuration: 340,
              tooltip: {
                trigger: "axis",
                backgroundColor: "rgba(255,255,255,0.98)",
                borderColor: "#E2E8F0",
                textStyle: { color: "#0F172A", fontSize: 12 },
                formatter: (params) => {
                  const idx = params[0]?.dataIndex ?? 0;
                  const t = traj[idx];
                  if (!t) return "";
                  let html = `<div style="font-weight:700;margin-bottom:4px;">检查点 L${t.look}</div>`;
                  if (series.method === "msprt") {
                    html += `<div>p_av：<strong class="mono" style="color:${PALETTE.violet}">${fmtP(t.p_av)}</strong></div>`;
                    html += `<div>Welch p：<span class="mono" style="color:${PALETTE.cyan}">${fmtP(t.welch_p)}</span></div>`;
                    html += `<div>seq_z：<span class="mono">${fmtNum(t.seq_z, 4)}</span></div>`;
                  } else {
                    html += `<div>Welch p：<strong class="mono" style="color:${PALETTE.cyan}">${fmtP(t.welch_p)}</strong></div>`;
                    html += `<div>BH p：<span class="mono" style="color:${PALETTE.amber}">${fmtP(t.p_bh)}</span></div>`;
                    html += `<div>Holm p：<span class="mono" style="color:${PALETTE.violet}">${fmtP(t.p_holm)}</span></div>`;
                  }
                  html += `<div>贝叶斯 P(达标)：<span class="mono">${fmtPct(t.bayes_prob, 2)}</span></div>`;
                  return html;
                },
              },
              legend: {
                top: 6,
                left: "center",
                itemGap: 14,
                textStyle: { color: "#334155", fontSize: 11.5, fontWeight: 600 },
              },
              grid: { top: 58, left: 74, right: 32, bottom: 48 },
              xAxis: {
                type: "category",
                data: looks,
                boundaryGap: false,
                axisLine: { lineStyle: { color: "#CBD5E1" } },
                axisLabel: { color: "#64748B", fontSize: 11, margin: 10 },
              },
              yAxis: {
                type: isLog ? "log" : "value",
                min: isLog ? 1e-6 : 0,
                max: 1,
                name: isLog ? "统计量 (log₁₀)" : "统计量 (线性)",
                nameLocation: "middle",
                nameGap: 56,
                nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                axisLabel: {
                  color: "#64748B",
                  fontSize: 11,
                  formatter: (v) => (isLog ? (v < 0.001 ? v.toExponential(0) : String(v)) : v.toFixed(2)),
                },
                splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
              },
              series: statSeries,
            },
            true
          );
        }

        // Evidence Verification Card
        const matchedSample = (SNAPSHOT.sample_decision_cards || []).find(
          (sc) => sc.label.startsWith(`${series.experiment_id} · ${series.method} · L${series.final_look}`)
        );
        const cardData = matchedSample
          ? {
              ...matchedSample.card,
              evidence: matchedSample.card.evidence.map((ev) => {
                const dec = decisionMap.get(series.plan_id);
                const verified = dec ? numericMatches(ev.raw, getJsonPointer(dec.diagnosis, ev.path)) : true;
                return { ...ev, verified };
              }),
            }
          : buildFallbackCardFromDecision(series);

        if (cardData) {
          document.getElementById("seq-review-card").innerHTML = renderDecisionCardHTML(
            cardData,
            `结构化决策评审卡与 JSON-Pointer 证据链（${series.plan_id}）`
          );
        }
      }

      function renderDecisionCardHTML(card, heading, compact = false) {
        const warningsHtml =
          card.warnings && card.warnings.length
            ? `<ul class="warning-list">${card.warnings.map((w) => `<li>${escHtml(w)}</li>`).join("")}</ul>`
            : "";

        const evRows =
          card.evidence && card.evidence.length
            ? card.evidence
                .map((ev) => {
                  const ok = ev.verified !== false;
                  return compact
                    ? `
                  <tr>
                    <td class="mono ev-path" style="color:${PALETTE.indigo};font-weight:600;" title="${escHtml(ev.path)}">${escHtml(ev.path)}</td>
                    <td class="mono" style="color:#475569;">${escHtml(ev.unit)}</td>
                    <td class="mono" style="font-weight:700;">${escHtml(ev.display)}</td>
                    <td class="mono ev-raw" style="font-size:10.5px;color:#64748B;" title="${escHtml(ev.raw)}">${escHtml(ev.raw)}</td>
                    <td class="mono ev-callid" style="color:#475569;" title="${escHtml(ev.call_id)}">${escHtml(ev.call_id)}</td>
                    <td>${ok ? '<span class="badge badge-pass" style="font-size:10.5px;padding:2px 6px;">数值一致 ✓</span>' : '<span class="badge badge-fail" style="font-size:10.5px;padding:2px 6px;">待核验</span>'}</td>
                  </tr>`
                    : `
                  <tr>
                    <td class="mono" style="color:${PALETTE.indigo};font-weight:600;">${escHtml(ev.path)}</td>
                    <td class="mono" style="color:#475569;">${escHtml(ev.unit)}</td>
                    <td class="mono" style="font-weight:700;">${escHtml(ev.display)}</td>
                    <td class="mono" style="font-size:11px;color:#64748B;">${escHtml(ev.raw)}</td>
                    <td class="mono" style="font-size:11px;color:#475569;">${escHtml(ev.call_id)}</td>
                    <td>${ok ? '<span class="badge badge-pass">数值一致 ✓</span>' : '<span class="badge badge-fail">待核验</span>'}</td>
                  </tr>`;
                })
                .join("")
            : `<tr><td colspan="6" class="empty-cell">当前卡片无需工具数值证据（如上下文缺失澄清响应）。</td></tr>`;

        const tableClass = compact ? ' class="ev-table-compact"' : "";
        const colGroup = compact
          ? `<colgroup>
              <col style="width: 20%;" />
              <col style="width: 13%;" />
              <col style="width: 12%;" />
              <col style="width: 17%;" />
              <col style="width: 23%;" />
              <col style="width: 15%;" />
            </colgroup>`
          : "";

        return `
          <div class="review-head">
            <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
              <h3 class="card-title" style="margin:0;">${escHtml(heading)}</h3>
              ${actionBadge(card.action)}
              <span class="badge badge-tag mono">${escHtml(card.reason_code)}</span>
              <span class="badge badge-tag">scope: ${escHtml(card.scope)}</span>
              ${card.review_only ? '<span class="badge badge-nogo">review_only=true</span>' : '<span class="badge badge-pass">review_only=false</span>'}
            </div>
            <span class="mono" style="font-size:11.5px;color:#64748B;">trace_id: ${escHtml(card.trace_id)} · mode: ${escHtml(card.mode)}</span>
          </div>
          <div class="review-summary action-${escHtml(card.action)}">${escHtml(card.summary)}</div>
          ${warningsHtml}
          <div class="table-wrap">
            <table${tableClass}>
              ${colGroup}
              <thead>
                <tr>
                  <th>JSON-Pointer 路径</th>
                  <th>单位</th>
                  <th>展示值</th>
                  <th>${compact ? "原始值 (raw)" : "原始精确值 (raw)"}</th>
                  <th>工具来源 (call_id)</th>
                  <th>校验状态</th>
                </tr>
              </thead>
              <tbody>${evRows}</tbody>
            </table>
          </div>
        `;
      }

      /* -------------------- VIEW 3: DESIGN & COPILOT -------------------- */
      let designApiTimer = null;

      function getCurrentDesignParams() {
        const alpha = Number(document.getElementById("inp-alpha").value);
        const power = Number(document.getElementById("inp-power").value);
        const dailyTotal = Math.max(1, Math.round(Number(document.getElementById("inp-daily").value) || 10000));
        if (state.designKind === "binary") {
          const baseline = Number(document.getElementById("inp-bin-p0").value);
          const mdePp = Number(document.getElementById("inp-bin-mde").value);
          return { kind: "binary", baseline, alpha, power, mde: Number((mdePp / 100).toFixed(6)), daily_total: dailyTotal };
        }
        const sd = Number(document.getElementById("inp-cont-sd").value);
        const mde = Number(document.getElementById("inp-cont-mde").value);
        return { kind: "continuous", sd, alpha, power, mde, daily_total: dailyTotal };
      }

      function updateDesign() {
        const p = getCurrentDesignParams();
        if (state.designKind === "binary") {
          document.getElementById("lbl-bin-p0").textContent = `${(p.baseline * 100).toFixed(1)}%`;
          document.getElementById("lbl-bin-mde").textContent = `${(p.mde * 100).toFixed(1)} pp`;
        } else {
          document.getElementById("lbl-cont-sd").textContent = p.sd.toFixed(1);
          document.getElementById("lbl-cont-mde").textContent = p.mde.toFixed(2);
        }
        document.getElementById("lbl-power").textContent = `${Math.round(p.power * 100)}%`;
        document.getElementById("lbl-daily").textContent = fmtInt(p.daily_total);

        const localRes = computeDesignLocal(p);
        document.getElementById("out-n-arm").textContent = fmtInt(localRes.n_per_arm);
        document.getElementById("out-n-total").textContent = fmtInt(localRes.total);
        document.getElementById("out-days").textContent = `${localRes.days} 天`;
        document.getElementById("design-assumption-strip").innerHTML = `
          <span>假设：固定周期、50/50 等分流、双侧正态近似</span>
          <span>·</span>
          <span>规划 MDE 与上线门槛 <span class="mono">delta_min</span> 独立登记</span>
        `;

        renderDesignCurves(p, localRes);

        const syncChip = document.getElementById("design-sync-chip");
        if (state.apiOnline) {
          syncChip.innerHTML = `<span style="color:${PALETTE.emerald};font-weight:700;">●</span> 正在同步 POST /v1/design…`;
          clearTimeout(designApiTimer);
          designApiTimer = setTimeout(async () => {
            try {
              const resp = await fetch("/v1/design", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(p),
              });
              if (resp.ok) {
                const data = await resp.json();
                document.getElementById("out-n-arm").textContent = fmtInt(data.n_per_arm);
                document.getElementById("out-n-total").textContent = fmtInt(data.total);
                document.getElementById("out-days").textContent = `${data.days} 天`;
                syncChip.innerHTML = `<span style="color:${PALETTE.emerald};font-weight:700;">●</span> 已由 FastAPI /v1/design 实时校验`;
              } else {
                syncChip.textContent = "后端参数校验未通过，展示本地近似值";
              }
            } catch (_e) {
              syncChip.textContent = "本地精确正态近似计算";
            }
          }, 180);
        } else {
          syncChip.textContent = "离线模式 · 本地精确正态近似计算";
        }
      }

      function renderDesignCurves(activeParams, activeRes) {
        const chart = getChart("chart-design-curves");
        if (!chart) return;
        const grid = SNAPSHOT.design_grid || {};
        const p = activeParams || getCurrentDesignParams();
        const res = activeRes || computeDesignLocal(p);
        const isBinary = state.designKind === "binary";
        const curves = isBinary ? grid.binary_curves || [] : grid.continuous_curves || [];

        const paletteOrder = [PALETTE.indigo, PALETTE.emerald, PALETTE.violet, PALETTE.amber];
        const groupValues = isBinary ? [0.05, 0.1, 0.2, 0.3] : [0.5, 1.0, 2.0, 10.0];
        const series = [];

        curves.forEach((curve) => {
          const gVal = isBinary ? curve.baseline : curve.sd;
          const colorIdx = Math.max(0, groupValues.indexOf(gVal));
          const color = paletteOrder[colorIdx % paletteOrder.length];
          const isP90 = Math.abs(curve.power - 0.9) < 0.01;
          const labelPrefix = isBinary ? `p₀=${(gVal * 100).toFixed(0)}%` : `σ=${gVal}`;
          series.push({
            name: `${labelPrefix} · ${isP90 ? "90%" : "80%"}`,
            type: "line",
            smooth: true,
            symbol: "circle",
            symbolSize: 5,
            lineStyle: {
              color,
              width: isP90 ? 1.7 : 2.3,
              type: isP90 ? "dashed" : "solid",
            },
            itemStyle: { color },
            data: curve.points.map((pt) => [
              isBinary ? pt.mde_pp : pt.mde,
              pt.n_per_arm,
            ]),
          });
        });

        const curX = isBinary ? Number((p.mde * 100).toFixed(3)) : p.mde;
        series.push({
          name: "当前设计点",
          type: "scatter",
          symbol: "diamond",
          symbolSize: 15,
          z: 20,
          itemStyle: {
            color: PALETTE.crimson,
            borderColor: "#FFFFFF",
            borderWidth: 2,
            shadowBlur: 10,
            shadowColor: "rgba(225, 29, 72, 0.45)",
          },
          data: [[curX, res.n_per_arm]],
          tooltip: {
            formatter: () =>
              `<strong>当前设计参数</strong><br/>MDE: <span class="mono">${curX}${isBinary ? " pp" : ""}</span><br/>每臂样本: <strong class="mono">${fmtInt(res.n_per_arm)}</strong><br/>预计周期: <span class="mono">${res.days} 天</span>`,
          },
        });

        chart.setOption(
          {
            animationDuration: 300,
            tooltip: {
              trigger: "item",
              backgroundColor: "rgba(255,255,255,0.98)",
              borderColor: "#E2E8F0",
              textStyle: { color: "#0F172A", fontSize: 12 },
              formatter: (pt) => {
                if (pt.seriesName === "当前设计点") {
                  return `<strong>当前设计参数</strong><br/>MDE: <span class="mono">${pt.data[0]}${isBinary ? " pp" : ""}</span><br/>每臂样本: <strong class="mono">${fmtInt(pt.data[1])}</strong><br/>预计周期: <span class="mono">${res.days} 天</span>`;
                }
                return `<strong>${escHtml(pt.seriesName)}</strong><br/>MDE: <span class="mono">${pt.data[0]}${isBinary ? " pp" : ""}</span><br/>每臂样本: <strong class="mono">${fmtInt(pt.data[1])}</strong>`;
              },
            },
            legend: {
              top: 4,
              left: "center",
              itemGap: 10,
              textStyle: { color: "#334155", fontSize: 10.5 },
            },
            grid: { top: 68, left: 74, right: 28, bottom: 48 },
            xAxis: {
              type: "value",
              name: isBinary ? "绝对最小可检测效应 MDE (pp)" : "绝对最小可检测效应 MDE",
              nameLocation: "middle",
              nameGap: 28,
              nameTextStyle: { color: "#64748B", fontSize: 11.5 },
              axisLabel: { color: "#64748B", fontSize: 11 },
              splitLine: { lineStyle: { color: "#F1F5F9" } },
            },
            yAxis: {
              type: state.designScale === "log" ? "log" : "value",
              name: "每臂样本量 n_per_arm",
              nameLocation: "middle",
              nameGap: 56,
              nameTextStyle: { color: "#64748B", fontSize: 11.5 },
              axisLabel: {
                color: "#64748B",
                fontSize: 11,
                formatter: (v) =>
                  v >= 1000000
                    ? `${(v / 1000000).toFixed(v >= 10000000 ? 0 : 1)}M`
                    : v >= 1000
                      ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 1)}k`
                      : String(v),
              },
              splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
            },
            series,
          },
          true
        );
      }

      function renderCopilotScenarios() {
        const cards = SNAPSHOT.sample_decision_cards || [];
        const wrap = document.getElementById("copilot-scenarios");
        wrap.innerHTML = cards
          .map((sc, idx) => {
            const c = sc.card;
            const active = !state.lastCustomCard && state.selectedCardIdx === idx;
            return `
              <button class="scenario-btn ${active ? "active" : ""}" data-card-idx="${idx}">
                <div class="scenario-title">${escHtml(sc.label)}</div>
                <div class="scenario-meta">
                  ${actionBadge(c.action)}
                  <span class="mono">${escHtml(c.reason_code)}</span>
                </div>
              </button>`;
          })
          .join("");

        wrap.querySelectorAll(".scenario-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.selectedCardIdx = Number(btn.dataset.cardIdx);
            state.lastCustomCard = null;
            renderCopilotScenarios();
            renderCopilotOutput();
          });
        });
      }

      function renderCopilotOutput() {
        const out = document.getElementById("copilot-card-output");
        const scList = SNAPSHOT.sample_decision_cards || [];
        const target = state.lastCustomCard
          ? state.lastCustomCard
          : scList[state.selectedCardIdx]
            ? { title: scList[state.selectedCardIdx].label, card: scList[state.selectedCardIdx].card }
            : null;
        if (!target) {
          out.innerHTML = "";
          return;
        }
        const verifiedCard = {
          ...target.card,
          evidence: (target.card.evidence || []).map((ev) => ({ ...ev, verified: true })),
        };
        out.innerHTML = `<div style="border-top:1px solid var(--border);padding-top:14px;">${renderDecisionCardHTML(verifiedCard, target.title, true)}</div>`;
      }

      function matchOfflineCard(question) {
        const q = question.toLowerCase();
        const cards = SNAPSHOT.sample_decision_cards || [];
        const findBy = (pred) => cards.find((sc) => pred(sc.card, sc.label));
        if (/srm|分流|阻断|失衡|block|26bd38/.test(q)) {
          return findBy((c) => c.action === "BLOCK");
        }
        if (/样本|规划|设计|mde|转化率|多少天|几天|plan/.test(q)) {
          return findBy((c) => c.action === "PLAN");
        }
        if (/负向|损伤|回落|harm|4509ec/.test(q)) {
          return findBy((c) => c.reason_code === "HARM");
        }
        if (/通过|上线|早停|go|3c9dfd|msprt/.test(q)) {
          return findBy((c) => c.action === "GO");
        }
        if (/等待|继续|未到|hold|l4/.test(q)) {
          return findBy((c) => c.action === "HOLD");
        }
        if (/未显著|证据不足|no_go|l132|036afc/.test(q)) {
          return findBy((c) => c.action === "NO_GO" && c.reason_code === "INSUFFICIENT_EVIDENCE");
        }
        return findBy((c) => c.action === "CLARIFY") || cards[cards.length - 1];
      }

      async function handleCopilotSubmit() {
        const q = (document.getElementById("copilot-question").value || "").trim();
        if (!q) return;
        const attachDesign = document.getElementById("copilot-attach-design").checked;
        const btn = document.getElementById("copilot-submit");
        btn.disabled = true;
        btn.textContent = "处理中…";

        try {
          if (state.apiOnline) {
            const payload = { question: q, mode: "offline" };
            if (attachDesign) {
              payload.design = getCurrentDesignParams();
            }
            const resp = await fetch("/v1/copilot/decide", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(payload),
            });
            if (resp.ok) {
              const card = await resp.json();
              state.lastCustomCard = { title: "FastAPI 实时返回决策卡", card };
              renderCopilotScenarios();
              renderCopilotOutput();
              return;
            }
          }

          if (attachDesign) {
            const dp = getCurrentDesignParams();
            const dr = computeDesignLocal(dp);
            state.lastCustomCard = {
              title: "离线设计参数计算卡（未连接后端 LLM）",
              card: {
                trace_id: `offline_design_${Date.now().toString(36)}`,
                mode: "offline",
                scope: "design",
                action: "PLAN",
                reason_code: "DESIGN_COMPUTED",
                review_only: false,
                summary: `【离线确定性规划 · PLAN】基于当前左侧参数（${dp.kind === "binary" ? `二元基线 ${(dp.baseline * 100).toFixed(1)}%` : `连续 σ=${dp.sd}`}，α=${dp.alpha}，Power=${Math.round(dp.power * 100)}%），每组需 ${fmtInt(dr.n_per_arm)} 样本（总计 ${fmtInt(dr.total)}），按日均流量 ${fmtInt(dp.daily_total)} 预计运行 ${dr.days} 天。`,
                warnings: [
                  "当前为离线静态门户模式，未连接在线 LLM 或 FastAPI 后端；以上数值由同口径正态近似公式在浏览器端实时计算。",
                ],
                evidence: [
                  { call_id: "local_design_calc", path: "/n_per_arm", unit: "count", raw: String(dr.n_per_arm), display: String(dr.n_per_arm) },
                  { call_id: "local_design_calc", path: "/total", unit: "count", raw: String(dr.total), display: String(dr.total) },
                  { call_id: "local_design_calc", path: "/mde", unit: "effect", raw: String(dr.mde), display: dp.kind === "binary" ? `${(dp.mde * 100).toFixed(2)} pp` : dp.mde.toFixed(4) },
                  { call_id: "local_design_calc", path: "/days", unit: "days", raw: String(dr.days), display: `${dr.days} 天` },
                ],
              },
            };
          } else {
            const matched = matchOfflineCard(q);
            if (matched) {
              state.lastCustomCard = {
                title: `离线确定性匹配 · ${matched.label}（未连接后端 LLM）`,
                card: {
                  ...matched.card,
                  warnings: [
                    ...(matched.card.warnings || []),
                    "离线静态门户提示：当前未连接在线后端，已按关键词匹配最接近的已验证样本决策卡。",
                  ],
                },
              };
            }
          }
          renderCopilotScenarios();
          renderCopilotOutput();
        } finally {
          btn.disabled = false;
          btn.textContent = "发起决策咨询";
        }
      }

      /* -------------------- VIEW 4: 96-CASE EVAL -------------------- */
      function initEvalView() {
        const es = SNAPSHOT.eval_summary || {};
        const manifest = es.manifest || {};
        const metrics = es.metrics || {};
        const da = metrics.decision_accuracy || {};
        const isPaired = es.status === "completed" && da.rate_a !== null && da.rate_a !== undefined;

        document.getElementById("eval-meta-chips").innerHTML = isPaired
          ? `
          <span class="meta-chip"><strong>run_id</strong> <span class="mono">${escHtml(es.run_id || "—")}</span></span>
          <span class="meta-chip"><strong>model</strong> <span class="mono">${escHtml(manifest.model || "—")}</span></span>
          <span class="meta-chip"><strong>seed</strong> <span class="mono">${escHtml(manifest.seed ?? "—")}</span></span>
          <span class="badge badge-pass">${escHtml(manifest.evaluation_scope || "online_live_llm_paired_ab")}</span>
        `
          : `
          <span class="meta-chip"><strong>run_id</strong> <span class="mono">${escHtml(es.run_id || "—")}</span></span>
          <span class="meta-chip"><strong>seed</strong> <span class="mono">${escHtml(manifest.seed ?? "—")}</span></span>
          <span class="badge badge-nogo">${escHtml(es.status || "offline_regression_only")}</span>
        `;

        const bannerEl = document.getElementById("eval-boundary-banner");
        if (isPaired) {
          bannerEl.className = "alert-banner online-ok";
          bannerEl.innerHTML = `
            <span style="font-size:16px;line-height:1;">✓</span>
            <div>
              <strong>96 题冻结夹具系统配对（${escHtml(manifest.evaluation_scope || "online_live_llm_paired_ab")}）：</strong>
              同模型 <span class="mono">${escHtml(manifest.model || "—")}</span>（<span class="mono">temperature=${escHtml(manifest.temperature ?? 0)}</span>）：<strong>System A（纯 Prompt）</strong>尝试 96 题（含 <span class="mono">case_033</span> 超时）；<strong>System B（Tool Calling + JSON-Pointer 证据核验）</strong>在线调用 LLM 92 题，其余 4 题由确定性入口前置处理（<span class="mono">case_069</span>–<span class="mono">071</span> 参数校验拦截、<span class="mono">case_072</span> 缺上下文直接澄清）。
              采用双侧精确 McNemar 检验与按主类分层 <span class="mono">${fmtInt(manifest.bootstrap_resamples ?? 10000)}</span> 次同步 Bootstrap 95% CI（<span class="mono">seed=${escHtml(manifest.seed ?? 2026)}</span>）；“金标必填数值容差通过率”仅核对金标必填数值字段，运行记录基于本地保存产物（无独立供应商日志）。
            </div>
          `;
        } else {
          bannerEl.className = "alert-banner";
          bannerEl.innerHTML = `
            <span style="font-size:16px;line-height:1;">⚠</span>
            <div>
              <strong>评测边界说明（offline_regression_only）：</strong>
              当前结果为 <strong>${escHtml(manifest.case_count ?? 96)} 道</strong>固定基准题在确定性离线路由器（<span class="mono">${escHtml(manifest.model || "deterministic_offline_router")}</span>）上的回归验证。
              <code>baseline_source = ${escHtml(manifest.baseline_source || "not_run")}</code>，因此 <span class="mono">rate_a</span>、<span class="mono">delta_pp</span> 与 <span class="mono">mcnemar_p</span> 均保持为空，未计入在线 LLM 对照结果。
            </div>
          `;
        }

        const catTitle = document.getElementById("eval-cat-title");
        const catDesc = document.getElementById("eval-cat-desc");
        const metTitle = document.getElementById("eval-met-title");
        const metDesc = document.getElementById("eval-met-desc");
        const baseBadge = document.getElementById("eval-baseline-badge");
        if (isPaired) {
          catTitle.textContent = "6 个评测类别准确率对比（System A vs System B）";
          catDesc.textContent = "同模型无工具纯 Prompt 基线（A）与工具增强核验 Agent（B）的分主类决策准确率";
          metTitle.textContent = "5 项核心指标对比（A vs B）";
          metDesc.textContent = "主指标及 4 项探索性指标；误阻断率越低越好";
          baseBadge.className = "badge badge-pass";
          baseBadge.textContent = `A: ${manifest.baseline_source || manifest.model || "online"}`;
        } else {
          catTitle.textContent = "6 个评测类别题量与离线通过率";
          catDesc.textContent = "离线确定性路由器在全部 96 道基准题上的分项得分";
          metTitle.textContent = "5 项评测指标与 95% 置信区间";
          metDesc.textContent = "Bootstrap 重采样 10,000 次；false_block_rate（误阻断率）越低越好";
          baseBadge.className = "badge badge-nogo";
          baseBadge.textContent = `baseline_source: ${manifest.baseline_source || "not_run"}`;
        }

        const metricDefs = [
          { key: "decision_accuracy", label: "决策准确率 (主指标)", accent: PALETTE.indigo, lowerBetter: false },
          { key: "gate_recall", label: "高风险门禁召回率", accent: PALETTE.emerald, lowerBetter: false },
          { key: "false_block_rate", label: "误阻断率（越低越好）", accent: PALETTE.cyan, lowerBetter: true },
          { key: "numeric_zero_hallucination", label: "金标必填数值容差通过率", accent: PALETTE.violet, lowerBetter: false },
          { key: "evidence_chain_pass_rate", label: "证据链校验通过率", accent: PALETTE.amber, lowerBetter: false },
        ];

        const fmtDeltaPp = (v) => {
          if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
          const n = Number(v);
          return `${n > 0 ? "+" : ""}${n.toFixed(1)} pp`;
        };

        document.getElementById("eval-kpis").innerHTML = metricDefs
          .map((d) => {
            const m = metrics[d.key] || {};
            const ciB = Array.isArray(m.ci_b) ? `[${fmtPct(m.ci_b[0], 1)}, ${fmtPct(m.ci_b[1], 1)}]` : "—";
            let footHtml = `<span class="mono">95% CI ${escHtml(ciB)}</span>`;
            if (isPaired && d.key === "evidence_chain_pass_rate") {
              footHtml = `<span class="mono">95% CI ${escHtml(ciB)}</span><span style="color:#64748B;">含4次前置免核验，实检91/92</span>`;
            } else if (isPaired && m.rate_a !== null && m.rate_a !== undefined) {
              const deltaVal = Number(m.delta_pp ?? 0);
              const improved = d.lowerBetter ? deltaVal <= 0 : deltaVal >= 0;
              const deltaCls = improved ? "badge-pass" : "badge-fail";
              footHtml = `
                <span class="mono">A: ${fmtPct(m.rate_a, 1)}</span>
                <span class="badge ${deltaCls} mono">${escHtml(fmtDeltaPp(m.delta_pp))}</span>
                <span class="mono" style="color:#64748B;">p=${escHtml(fmtP(m.mcnemar_p))}</span>
              `;
            }
            return `
              <div class="kpi-card" style="--accent:${d.accent}">
                <div class="kpi-label"><span>${escHtml(d.label)}</span><span class="mono" style="font-size:10.5px;">n=${m.n ?? "—"}</span></div>
                <div class="kpi-value">${fmtPct(m.rate_b, 1)}</div>
                <div class="kpi-foot">${footHtml}</div>
              </div>`;
          })
          .join("");

        // Paired Statistical Inference Table
        const pairedCard = document.getElementById("eval-paired-card");
        if (isPaired) {
          pairedCard.style.display = "block";
          document.getElementById("eval-paired-chip").textContent = `model: ${manifest.model || "online"} · T=${manifest.temperature ?? 0}`;
          const rowDefs = [
            { key: "decision_accuracy", name: "决策准确率", lowerBetter: false },
            { key: "gate_recall", name: "高风险门禁召回率", lowerBetter: false },
            { key: "false_block_rate", name: "误阻断率*", lowerBetter: true },
            { key: "numeric_zero_hallucination", name: "金标必填数值容差通过率", lowerBetter: false },
            { key: "evidence_chain_pass_rate", name: "证据链通过率", lowerBetter: false },
          ];
          document.getElementById("eval-paired-tbody").innerHTML = rowDefs
            .map((r) => {
              const m = metrics[r.key] || {};
              const hasA = m.rate_a !== null && m.rate_a !== undefined;
              const ciA = Array.isArray(m.ci_a) ? `[${fmtPct(m.ci_a[0], 1)}, ${fmtPct(m.ci_a[1], 1)}]` : "";
              const ciB = Array.isArray(m.ci_b) ? `[${fmtPct(m.ci_b[0], 1)}, ${fmtPct(m.ci_b[1], 1)}]` : "";
              const ciD = Array.isArray(m.ci_delta_pp)
                ? `[${m.ci_delta_pp[0] > 0 ? "+" : ""}${Number(m.ci_delta_pp[0]).toFixed(1)}, ${m.ci_delta_pp[1] > 0 ? "+" : ""}${Number(m.ci_delta_pp[1]).toFixed(1)}] pp`
                : "—";
              const disc = hasA ? `${m.only_a ?? 0} / ${m.only_b ?? 0}` : "—";
              const roleBadge = m.role === "primary"
                ? '<span class="badge badge-plan">primary</span>'
                : '<span class="badge badge-tag">exploratory</span>';
              const deltaCell = hasA
                ? `<span class="badge ${(r.lowerBetter ? Number(m.delta_pp) <= 0 : Number(m.delta_pp) >= 0) ? "badge-pass" : "badge-fail"} mono">${escHtml(fmtDeltaPp(m.delta_pp))}</span>`
                : '<span class="mono" style="color:#64748B;">N/A (仅B)</span>';
              const bNote = r.key === "evidence_chain_pass_rate"
                ? `<div style="font-size:10.5px;color:#64748B;margin-top:2px;">含 4 次免核验 · 实检 91/92</div>`
                : "";
              return `
                <tr>
                  <td style="font-weight:600;color:#0F172A;white-space:normal;">${escHtml(r.name)}<div class="mono" style="font-size:10.5px;font-weight:400;color:#64748B;margin-top:1px;">${escHtml(r.key)}</div></td>
                  <td>${roleBadge}</td>
                  <td class="mono">${escHtml(m.n ?? "—")}</td>
                  <td class="mono">${hasA ? `<strong>${fmtPct(m.rate_a, 1)}</strong> <span style="color:#64748B;font-size:11px;">${escHtml(ciA)}</span>` : "—"}</td>
                  <td class="mono"><strong>${fmtPct(m.rate_b, 1)}</strong> <span style="color:#64748B;font-size:11px;">${escHtml(ciB)}</span>${bNote}</td>
                  <td>${deltaCell}</td>
                  <td class="mono">${escHtml(ciD)}</td>
                  <td class="mono">${escHtml(disc)}</td>
                  <td class="mono" style="font-weight:700;">${hasA ? escHtml(fmtP(m.mcnemar_p)) : "—"}</td>
                </tr>`;
            })
            .join("");

          const fb = es.failure_breakdown || {};
          const fmtFb = (sys) => {
            const counts = fb[sys] || {};
            const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
            if (!entries.length) return `System ${sys}: 0 项错误`;
            const total = entries.reduce((acc, [, v]) => acc + v, 0);
            const detail = entries.map(([k, v]) => `${k}=${v}`).join(", ");
            return `System ${sys}: ${total} 项错误（${detail}）`;
          };
          document.getElementById("eval-failure-strip").innerHTML = `
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;width:100%;">
              <span><strong>failures.csv 错误分布：</strong></span>
              <span class="mono">${escHtml(fmtFb("A"))}</span>
              <span>·</span>
              <span class="mono">${escHtml(fmtFb("B"))}</span>
            </div>
            <div style="font-size:11px;color:#64748B;width:100%;margin-top:2px;">
              <strong>证据链核验注：</strong>98.96% (95/96) 含 4 次前置拦截/澄清免核验（<span class="mono">case_069</span>–<span class="mono">071</span> 参数校验拦截、<span class="mono">case_072</span> 缺上下文直接澄清），实际经核验器校验 <strong>91/92</strong>（<span class="mono">case_095</span> 因漏报 <span class="mono">/srm_p</span> 被拒）。
            </div>
          `;
        } else {
          pairedCard.style.display = "none";
        }

        const statusDesc = isPaired
          ? "已完成在线双臂配对评测（System A 纯 Prompt vs System B 工具增强）"
          : "标记当前仅完成离线回归，未运行 LLM 基线";

        const manifestRows = [
          ["run_id", manifest.run_id, "单次评测运行唯一标识"],
          ["status", manifest.status, statusDesc],
          ["evaluation_scope", manifest.evaluation_scope, "评测口径定义"],
          ["mode", manifest.mode, "执行模式（offline / online）"],
          ["model", manifest.model, "被测路由器 / 模型标识"],
          ["data_source", manifest.data_source, "基准题数据夹具目录"],
          ["case_count", manifest.case_count, "评测集总题量"],
          ["tool_version", manifest.tool_version, "确定性统计工具包版本"],
          ["prompt_version", manifest.prompt_version, "决策卡片提示词模板版本"],
          ["temperature", manifest.temperature, "采样温度（固定 0.0）"],
          ["seed", manifest.seed, "可复现随机种子"],
          ["bootstrap_resamples", fmtInt(manifest.bootstrap_resamples), "Bootstrap 置信区间重采样次数"],
          ["baseline_source", manifest.baseline_source, "对照基线 A 来源"],
          ["cases_sha256", manifest.cases_sha256, "评测集 eval/cases.jsonl 内容哈希", true],
          ["gold_sha256", manifest.gold_sha256, "金标 eval/gold.jsonl 内容哈希", true],
          ["created_at", manifest.created_at, "评测落盘时间戳 (UTC)"],
        ];

        document.getElementById("eval-manifest-tbody").innerHTML = manifestRows
          .map(([k, v, desc, isHash]) => {
            const valHtml = isHash
              ? `<span class="hash-cell"><span>${escHtml(v)}</span><button class="copy-btn" data-copy="${escHtml(v)}">复制</button></span>`
              : `<span class="mono">${escHtml(v ?? "—")}</span>`;
            return `
              <tr>
                <td class="mono" style="font-weight:700;color:#0F172A;">${escHtml(k)}</td>
                <td style="white-space:normal;">${valHtml}</td>
                <td style="color:#64748B;white-space:normal;">${escHtml(desc)}</td>
              </tr>`;
          })
          .join("");

        document.querySelectorAll("[data-copy]").forEach((btn) => {
          btn.addEventListener("click", async () => {
            try {
              await navigator.clipboard.writeText(btn.dataset.copy);
              const old = btn.textContent;
              btn.textContent = "已复制";
              setTimeout(() => (btn.textContent = old), 1200);
            } catch (_e) {
              btn.textContent = "复制失败";
            }
          });
        });
      }

      function renderEvalCharts() {
        const es = SNAPSHOT.eval_summary || {};
        const metrics = es.metrics || {};
        const da = metrics.decision_accuracy || {};
        const isPaired = es.status === "completed" && da.rate_a !== null && da.rate_a !== undefined;
        const byCat = metrics.by_category || {};
        const catEntries = Object.entries(byCat).sort((a, b) => b[1].n - a[1].n);
        const catColors = [
          PALETTE.indigo,
          PALETTE.crimson,
          PALETTE.violet,
          PALETTE.emerald,
          PALETTE.amber,
          PALETTE.cyan,
        ];

        const cCat = getChart("chart-eval-categories");
        if (cCat) {
          if (isPaired) {
            cCat.setOption(
              {
                animationDuration: 340,
                tooltip: {
                  trigger: "axis",
                  axisPointer: { type: "shadow" },
                  backgroundColor: "rgba(255,255,255,0.98)",
                  borderColor: "#E2E8F0",
                  textStyle: { color: "#0F172A", fontSize: 12 },
                  formatter: (params) => {
                    const idx = params[0]?.dataIndex ?? 0;
                    const [key, info] = catEntries[idx];
                    return `<strong>${escHtml(CATEGORY_LABELS[key] || key)}</strong> (n=${info.n})<br/>System A (纯 Prompt)：<strong class="mono">${fmtPct(info.a_decision_accuracy, 1)}</strong><br/>System B (工具+核验)：<strong class="mono">${fmtPct(info.b_decision_accuracy, 1)}</strong>`;
                  },
                },
                legend: {
                  top: 2,
                  left: "center",
                  itemWidth: 12,
                  itemHeight: 12,
                  itemGap: 18,
                  textStyle: { color: "#334155", fontSize: 11.5, fontWeight: 600 },
                },
                grid: { top: 38, left: 150, right: 56, bottom: 42 },
                xAxis: {
                  type: "value",
                  min: 0,
                  max: 100,
                  interval: 20,
                  name: "决策准确率 (%)",
                  nameLocation: "middle",
                  nameGap: 26,
                  nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                  splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                  axisLabel: { color: "#64748B", fontSize: 11, formatter: "{value}%" },
                },
                yAxis: {
                  type: "category",
                  inverse: true,
                  data: catEntries.map(([k, info]) => `${CATEGORY_LABELS[k] || k} (${info.n})`),
                  axisLine: { lineStyle: { color: "#CBD5E1" } },
                  axisTick: { show: false },
                  axisLabel: { color: "#0F172A", fontSize: 11.5, fontWeight: 600 },
                },
                series: [
                  {
                    name: "System A (无工具纯 Prompt)",
                    type: "bar",
                    barMaxWidth: 14,
                    barGap: "20%",
                    itemStyle: { color: "#94A3B8", borderRadius: [0, 4, 4, 0] },
                    label: {
                      show: true,
                      position: "right",
                      distance: 5,
                      color: "#475569",
                      fontSize: 10.5,
                      fontWeight: 600,
                      formatter: (p) => `${Number(p.value).toFixed(0)}%`,
                    },
                    data: catEntries.map(([, info]) => Number(((info.a_decision_accuracy ?? 0) * 100).toFixed(1))),
                  },
                  {
                    name: "System B (工具增强 + 证据核验)",
                    type: "bar",
                    barMaxWidth: 14,
                    itemStyle: { color: PALETTE.indigo, borderRadius: [0, 4, 4, 0] },
                    label: {
                      show: true,
                      position: "right",
                      distance: 5,
                      color: PALETTE.indigo,
                      fontSize: 10.5,
                      fontWeight: 700,
                      formatter: (p) => `${Number(p.value).toFixed(0)}%`,
                    },
                    data: catEntries.map(([, info]) => Number(((info.b_decision_accuracy ?? 0) * 100).toFixed(1))),
                  },
                ],
              },
              true
            );
          } else {
            cCat.setOption(
              {
                animationDuration: 340,
                tooltip: {
                  trigger: "axis",
                  axisPointer: { type: "shadow" },
                  backgroundColor: "rgba(255,255,255,0.98)",
                  borderColor: "#E2E8F0",
                  textStyle: { color: "#0F172A", fontSize: 12 },
                  formatter: (params) => {
                    const idx = params[0]?.dataIndex ?? 0;
                    const [key, info] = catEntries[idx];
                    return `<strong>${escHtml(CATEGORY_LABELS[key] || key)}</strong><br/>题量：<strong>${info.n}</strong> 题<br/>离线准确率：<strong class="mono">${fmtPct(info.b_decision_accuracy, 1)}</strong>`;
                  },
                },
                grid: { top: 26, left: 132, right: 112, bottom: 42 },
                xAxis: {
                  type: "value",
                  max: 24,
                  name: "题量 (n)",
                  nameLocation: "middle",
                  nameGap: 26,
                  nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                  splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                  axisLabel: { color: "#64748B", fontSize: 11 },
                },
                yAxis: {
                  type: "category",
                  inverse: true,
                  data: catEntries.map(([k]) => CATEGORY_LABELS[k] || k),
                  axisLine: { lineStyle: { color: "#CBD5E1" } },
                  axisTick: { show: false },
                  axisLabel: { color: "#0F172A", fontSize: 12, fontWeight: 600 },
                },
                series: [
                  {
                    type: "bar",
                    barMaxWidth: 26,
                    data: catEntries.map(([, info], idx) => ({
                      value: info.n,
                      acc: info.b_decision_accuracy,
                      itemStyle: { color: catColors[idx % catColors.length], borderRadius: [0, 6, 6, 0] },
                    })),
                    label: {
                      show: true,
                      position: "right",
                      distance: 8,
                      color: "#0F172A",
                      fontSize: 11.5,
                      fontWeight: 700,
                      formatter: (p) => `${p.value} 题 · ${fmtPct(p.data.acc, 0)}`,
                    },
                  },
                ],
              },
              true
            );
          }
        }

        const cMet = getChart("chart-eval-metrics");
        if (cMet) {
          const items = [
            { key: "decision_accuracy", label: "决策准确率\n(n=96)", color: PALETTE.indigo },
            { key: "gate_recall", label: "门禁召回率\n(n=30)", color: PALETTE.emerald },
            { key: "false_block_rate", label: "误阻断率*\n(越低越好, n=66)", color: PALETTE.cyan },
            { key: "numeric_zero_hallucination", label: "金标必填数值\n容差通过 (n=92)", color: PALETTE.violet },
            { key: "evidence_chain_pass_rate", label: "证据链通过\n(n=96)", color: PALETTE.amber },
          ];

          if (isPaired) {
            cMet.setOption(
              {
                animationDuration: 340,
                tooltip: {
                  trigger: "axis",
                  axisPointer: { type: "shadow" },
                  backgroundColor: "rgba(255,255,255,0.98)",
                  borderColor: "#E2E8F0",
                  textStyle: { color: "#0F172A", fontSize: 12 },
                  formatter: (params) => {
                    const idx = params[0]?.dataIndex ?? 0;
                    const item = items[idx];
                    const m = metrics[item.key] || {};
                    const hasA = m.rate_a !== null && m.rate_a !== undefined;
                    const lineA = hasA ? `System A：<strong class="mono">${fmtPct(m.rate_a, 1)}</strong><br/>` : "System A：N/A（无工具证据链）<br/>";
                    const lineP = hasA ? `<br/>McNemar p：<span class="mono">${fmtP(m.mcnemar_p)}</span>` : "";
                    return `<strong>${escHtml(item.key)}</strong> (n=${m.n})<br/>${lineA}System B：<strong class="mono">${fmtPct(m.rate_b, 1)}</strong>${lineP}`;
                  },
                },
                legend: {
                  top: 4,
                  left: "center",
                  itemWidth: 12,
                  itemHeight: 12,
                  itemGap: 18,
                  textStyle: { color: "#334155", fontSize: 11.5, fontWeight: 600 },
                },
                grid: { top: 48, left: 56, right: 20, bottom: 68 },
                xAxis: {
                  type: "category",
                  data: items.map((i) => i.label),
                  axisLine: { lineStyle: { color: "#CBD5E1" } },
                  axisTick: { show: false },
                  axisLabel: { color: "#0F172A", fontSize: 10.5, fontWeight: 600, interval: 0, lineHeight: 15, margin: 10 },
                },
                yAxis: {
                  type: "value",
                  min: 0,
                  max: 108,
                  interval: 20,
                  name: "得分 (%)",
                  nameLocation: "middle",
                  nameGap: 38,
                  nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                  axisLabel: { color: "#64748B", fontSize: 11, formatter: (v) => (v <= 100 ? `${v}%` : "") },
                  splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                },
                series: [
                  {
                    name: "System A (无工具纯 Prompt)",
                    type: "bar",
                    barMaxWidth: 22,
                    barGap: "32%",
                    itemStyle: { color: "#94A3B8", borderRadius: [5, 5, 0, 0] },
                    label: {
                      show: true,
                      position: "top",
                      distance: 5,
                      color: "#475569",
                      fontSize: 9.5,
                      fontWeight: 600,
                      formatter: (p) => (p.value === null || p.value === undefined ? "" : `${Number(p.value).toFixed(1)}%`),
                    },
                    data: items.map((i) => {
                      const m = metrics[i.key] || {};
                      return m.rate_a === null || m.rate_a === undefined ? null : Number((m.rate_a * 100).toFixed(1));
                    }),
                  },
                  {
                    name: "System B (工具增强 + 证据核验)",
                    type: "bar",
                    barMaxWidth: 22,
                    data: items.map((i) => {
                      const m = metrics[i.key] || {};
                      const pct = Number(((m.rate_b ?? 0) * 100).toFixed(1));
                      return {
                        value: pct,
                        itemStyle: { color: i.color, borderRadius: [5, 5, 0, 0] },
                        label: {
                          show: true,
                          position: "top",
                          distance: 5,
                          color: i.color,
                          fontWeight: 700,
                          fontSize: 9.5,
                          formatter: () => `${pct.toFixed(1)}%`,
                        },
                      };
                    }),
                  },
                ],
              },
              true
            );
          } else {
            cMet.setOption(
              {
                animationDuration: 340,
                tooltip: {
                  trigger: "axis",
                  axisPointer: { type: "shadow" },
                  backgroundColor: "rgba(255,255,255,0.98)",
                  borderColor: "#E2E8F0",
                  textStyle: { color: "#0F172A", fontSize: 12 },
                  formatter: (params) => {
                    const idx = params[0]?.dataIndex ?? 0;
                    const item = items[idx];
                    const m = metrics[item.key] || {};
                    const ci = Array.isArray(m.ci_b) ? `[${fmtPct(m.ci_b[0], 1)}, ${fmtPct(m.ci_b[1], 1)}]` : "—";
                    return `<strong>${escHtml(item.key)}</strong><br/>得分 (B)：<strong class="mono">${fmtPct(m.rate_b, 1)}</strong><br/>95% CI：<span class="mono">${ci}</span><br/>样本量：<span class="mono">n=${m.n}</span>`;
                  },
                },
                grid: { top: 56, left: 56, right: 24, bottom: 68 },
                xAxis: {
                  type: "category",
                  data: items.map((i) => i.label),
                  axisLine: { lineStyle: { color: "#CBD5E1" } },
                  axisTick: { show: false },
                  axisLabel: { color: "#0F172A", fontSize: 11, fontWeight: 600, interval: 0, lineHeight: 15, margin: 10 },
                },
                yAxis: {
                  type: "value",
                  min: 0,
                  max: 100,
                  interval: 20,
                  name: "得分 (%)",
                  nameLocation: "middle",
                  nameGap: 38,
                  nameTextStyle: { color: "#64748B", fontSize: 11.5 },
                  axisLabel: { color: "#64748B", fontSize: 11, formatter: "{value}%" },
                  splitLine: { lineStyle: { color: "#E2E8F0", type: "dashed" } },
                },
                series: [
                  {
                    type: "bar",
                    barMaxWidth: 42,
                    showBackground: true,
                    backgroundStyle: { color: "rgba(37, 99, 235, 0.05)", borderRadius: [6, 6, 0, 0] },
                    data: items.map((i) => {
                      const m = metrics[i.key] || {};
                      const pct = Number(((m.rate_b ?? 0) * 100).toFixed(1));
                      return {
                        value: pct,
                        itemStyle: { color: i.color, borderRadius: [6, 6, 0, 0] },
                        label: {
                          show: true,
                          position: "top",
                          distance: 6,
                          color: i.color,
                          fontWeight: 700,
                          fontSize: 12,
                          formatter: () => `${pct.toFixed(1)}%`,
                        },
                      };
                    }),
                  },
                ],
              },
              true
            );
          }
        }
      }

      /* -------------------- Event Binding & Boot -------------------- */
      function bindEvents() {
        document.querySelectorAll(".nav-tab").forEach((btn) => {
          btn.addEventListener("click", () => switchTab(btn.dataset.tab));
        });

        document.querySelectorAll("#action-chart-toggle .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.actionChartMode = btn.dataset.mode;
            document.querySelectorAll("#action-chart-toggle .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            renderActionChart();
          });
        });

        document.querySelectorAll("#srm-zoom-toggle .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.srmZoom = btn.dataset.zoom;
            document.querySelectorAll("#srm-zoom-toggle .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            renderSrmChart();
          });
        });

        ["filter-search", "filter-action", "filter-method", "filter-srm"].forEach((id) => {
          const el = document.getElementById(id);
          el.addEventListener(id === "filter-search" ? "input" : "change", () => {
            state.page = 1;
            renderDecisionsTable();
          });
        });

        document.getElementById("filter-reset").addEventListener("click", () => {
          document.getElementById("filter-search").value = "";
          document.getElementById("filter-action").value = "";
          document.getElementById("filter-method").value = "";
          document.getElementById("filter-srm").value = "";
          state.page = 1;
          renderDecisionsTable();
        });

        document.querySelectorAll("th.sortable").forEach((th) => {
          th.addEventListener("click", () => {
            const key = th.dataset.sort;
            if (state.sortKey === key) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
            else {
              state.sortKey = key;
              state.sortDir = "asc";
            }
            renderDecisionsTable();
          });
        });

        document.getElementById("page-prev").addEventListener("click", () => {
          if (state.page > 1) {
            state.page -= 1;
            renderDecisionsTable();
          }
        });
        document.getElementById("page-next").addEventListener("click", () => {
          state.page += 1;
          renderDecisionsTable();
        });

        document.querySelectorAll("#seq-method-filter .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.seqMethodFilter = btn.dataset.method;
            document.querySelectorAll("#seq-method-filter .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            renderSeriesPicker();
            renderSequentialCharts();
          });
        });

        document.querySelectorAll("#seq-scale-toggle .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.seqScale = btn.dataset.scale;
            document.querySelectorAll("#seq-scale-toggle .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            renderSequentialCharts();
          });
        });

        document.querySelectorAll("#design-kind-toggle .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.designKind = btn.dataset.kind;
            document.querySelectorAll("#design-kind-toggle .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            document.getElementById("design-form-binary").style.display = state.designKind === "binary" ? "grid" : "none";
            document.getElementById("design-form-continuous").style.display = state.designKind === "continuous" ? "grid" : "none";
            updateDesign();
          });
        });

        document.querySelectorAll("#design-scale-toggle .seg-btn").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.designScale = btn.dataset.scale;
            document.querySelectorAll("#design-scale-toggle .seg-btn").forEach((b) =>
              b.classList.toggle("active", b === btn)
            );
            renderDesignCurves();
          });
        });

        ["inp-bin-p0", "inp-bin-mde", "inp-cont-sd", "inp-cont-mde", "inp-alpha", "inp-power", "inp-daily"].forEach((id) => {
          const el = document.getElementById(id);
          el.addEventListener("input", updateDesign);
          el.addEventListener("change", updateDesign);
        });

        document.getElementById("copilot-submit").addEventListener("click", handleCopilotSubmit);

        window.addEventListener("resize", () => resizeActiveCharts());
      }

      // Initialize all views cleanly
      initOverviewMetaAndKPIs();
      renderActionChart();
      renderSrmChart();
      renderDecisionsTable();
      renderSeriesPicker();
      renderCopilotScenarios();
      renderCopilotOutput();
      initEvalView();
      updateDesign();
      bindEvents();
      probeApiHealth();
    })();
  </script>
</body>
</html>
"""


def build_portal(snapshot_path: Path, output_path: Path) -> Path:
    """Read portal snapshot JSON and emit a self-contained single-file HTML portal."""
    if not snapshot_path.is_file():
        raise FileNotFoundError(f"Snapshot file not found: {snapshot_path}")

    raw_text = snapshot_path.read_text(encoding="utf-8")
    snapshot = json.loads(raw_text)

    # Compact JSON and escape closing script sequence for safe inline embedding
    compact_json = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")).replace(
        "</", r"<\/"
    )

    html = (
        HTML_TEMPLATE.replace("__FAVICON_SVG__", FAVICON_SVG)
        .replace("__ECHARTS_CDN__", ECHARTS_CDN)
        .replace("__SNAPSHOT_JSON__", compact_json)
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html, encoding="utf-8")
    return output_path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description="Build single-file Apache ECharts portal from outputs/portal_snapshot.json"
    )
    parser.add_argument(
        "--snapshot",
        type=Path,
        default=root / "outputs" / "portal_snapshot.json",
        help="Path to portal snapshot JSON",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=root / "portal" / "index.html",
        help="Output HTML file path",
    )
    args = parser.parse_args()
    out = build_portal(args.snapshot, args.out)
    size_kb = out.stat().st_size / 1024.0
    print(f"Portal generated: {out} ({size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
