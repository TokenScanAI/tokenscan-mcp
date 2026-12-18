"""TokenAPI Scan MCP Server.

MCP server that provides tools for verifying AI API relay services.
Uses the TokenAPI Scan public API at https://tokenscanai.com.
"""

import json
import os
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

API_BASE = os.environ.get("TOKENSCAN_API_BASE", "https://tokenscanai.com")
TIMEOUT = 15.0
VERSION = "0.3.0"

# host 默认 127.0.0.1 会触发 SDK 的 localhost-only DNS 重绑定防护（外部访问 421）
# 显式放行公网域名 + localhost；本 server 为纯只读、无鉴权、无用户数据
mcp = FastMCP(
    "TokenAPI Scan",
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[
            "tokenscanai.com", "tokenscanai.com:*",
            "www.tokenscanai.com", "www.tokenscanai.com:*",
            "index.tokenscanai.dpdns.org", "index.tokenscanai.dpdns.org:*",
            "127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*",
        ],
        allowed_origins=[
            "https://tokenscanai.com", "https://www.tokenscanai.com",
            "http://127.0.0.1:*", "http://localhost:*",
        ],
    ),
)


async def _api_get(path: str) -> dict[str, Any] | None:
    """Make a GET request to the TokenAPI Scan API."""
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True) as client:
            resp = await client.get(
                f"{API_BASE}{path}",
                headers={"User-Agent": f"tokenscan-mcp/{VERSION}", "Accept": "application/json"},
            )
            if resp.status_code == 200:
                return resp.json()
        return None
    except Exception:
        return None


def _format_trust(trust: dict[str, Any] | None, name: str) -> str:
    """Format trust data into a readable string."""
    if not trust:
        return f"No verification data found for '{name}'."

    verified = trust.get("verified", "unknown")
    rate = trust.get("success_rate")
    rate_str = f"{rate * 100:.1f}%" if rate is not None else "N/A"
    tests = trust.get("detection_count") or trust.get("total_tests") or 0
    latest = trust.get("latest_detection", "unknown")
    latest_str = latest[:10] if latest and latest != "unknown" else "unknown"

    level_icon = {"high": "✅", "medium": "⚠️", "low": "❌"}.get(verified, "❓")

    return (
        f"{level_icon} Trust Level: **{verified}**\n"
        f"   Success Rate: {rate_str} ({tests} tests)\n"
        f"   Last Tested: {latest_str}"
    )


@mcp.tool(
    name="verify_relay",
    description="Check if an AI API relay/proxy service is verified. Returns trust level (high/medium/low), success rate, and last test time.",
)
async def verify_relay(relay_id: str) -> str:
    """Verify an AI API relay service by its ID or domain name.

    Args:
        relay_id: The relay provider ID or domain (e.g., 'openrouter', 'gptgod', 'deepseek')
    """
    # Try trust endpoint first
    data = await _api_get(f"/api/trust/providers?ids={relay_id}")
    if data and data.get("status") == "ok":
        providers = data.get("providers", {})
        pid = relay_id.lower()
        if pid in providers:
            entry = providers[pid]
            trust = entry.get("trust", {})
            provider = entry.get("provider", {})
            name = provider.get("name", relay_id)
            status = provider.get("service_status", "unknown")
            out = _format_trust(trust, name)
            out += f"\n   Service Status: {status}"
            return out

    # Fallback: search providers list
    data = await _api_get(f"/api/providers?q={relay_id}&limit=5")
    if data and data.get("status") == "ok":
        providers = data.get("providers", [])
        if providers:
            exact = [p for p in providers if p["name"].lower() == relay_id.lower()]
            if exact:
                p = exact[0]
                return _format_trust(p.get("trust"), p["name"])
            # Show close matches
            lines = [f"No exact match for '{relay_id}'. Did you mean one of these?"]
            for p in providers[:5]:
                t = p.get("trust", {})
                lines.append(f"  - {p['name']} (trust: {t.get('verified','?')})")
            return "\n".join(lines)

    return f"No data found for '{relay_id}'. The provider may not be in our database yet."


@mcp.tool(
    name="search_relays",
    description="Search for AI API relay/proxy services by name or keyword. Returns matching providers and their trust status.",
)
async def search_relays(query: str) -> str:
    """Search for relay providers by name or keyword.

    Args:
        query: Search keyword (e.g., 'claude', 'openai', 'deepseek', 'gpt')
    """
    data = await _api_get(f"/api/providers?q={query}&limit=20")
    if not data or data.get("status") != "ok":
        return f"Search failed or no results for '{query}'."

    providers = data.get("providers", [])
    if not providers:
        return f"No relays found matching '{query}'."

    lines = [f"Found {len(providers)} relay(s) matching '{query}':"]
    for p in providers:
        t = p.get("trust", {})
        verified = t.get("verified", "?")
        rate = t.get("success_rate")
        rate_str = f"{rate*100:.1f}%" if rate else "N/A"
        lines.append(
            f"  - {p['name']}: {verified} ({rate_str}, {t.get('total_tests',0)} tests)"
        )
    return "\n".join(lines)


@mcp.tool(
    name="relay_details",
    description="Get detailed verification data for a specific relay provider, including trust metrics, status, region, and category.",
)
async def relay_details(relay_id: str) -> str:
    """Get detailed verification data for a relay provider.

    Args:
        relay_id: The relay provider ID or domain (e.g., 'openrouter', 'gptgod')
    """
    data = await _api_get(f"/api/trust/providers?ids={relay_id}")
    if data and data.get("status") == "ok":
        providers = data.get("providers", {})
        pid = relay_id.lower()
        if pid in providers:
            entry = providers[pid]
            return json.dumps(entry, indent=2, ensure_ascii=False)

    # Fallback to providers list
    data = await _api_get(f"/api/providers?q={relay_id}&limit=1")
    if data and data.get("status") == "ok":
        providers = data.get("providers", [])
        exact = [p for p in providers if p["name"].lower() == relay_id.lower()]
        if exact:
            return json.dumps(exact[0], indent=2, ensure_ascii=False)

    return f"No detailed data found for '{relay_id}'."


@mcp.tool(
    name="list_free_quotas",
    description="List free-tier token/credit offers published by AI model providers (Google Gemini, DeepSeek, Kimi, GLM, etc). Filterable by vendor or cadence. Verified daily by independent checks — never fabricated, expired offers are pulled from the list.",
)
async def list_free_quotas(vendor: str = "", cadence: str = "", limit: int = 15) -> str:
    """List verified free-quota offers from AI model providers.

    Args:
        vendor: Optional vendor filter (e.g. 'Google', 'DeepSeek', 'Kimi', 'GLM')
        cadence: Optional cadence filter ('onboarding', 'daily', 'monthly', ...)
        limit: Max entries to return (default 15, max 50)
    """
    data = await _api_get("/api/free-quota.json")
    if not data or not data.get("items"):
        return "Free-quota data unavailable right now. Try again later."
    items = data["items"]
    if vendor:
        items = [i for i in items if vendor.lower() in (i.get("vendor", "") + " " + i.get("title", "")).lower()]
    if cadence:
        items = [i for i in items if i.get("cadence", "").lower() == cadence.lower()]
    total = len(items)
    items = items[: min(max(limit, 1), 50)]
    lines = [f"Verified free-quota offers ({total} match, showing {len(items)}; dataset generated {data.get('generated_at', '?')[:10]}):"]
    for i in items:
        val = i.get("value_usd") or i.get("value_cny")
        val_str = f"~{val}" if val is not None else "value stated on page"
        claim = i.get("claim_url") or "see provider page"
        lines.append(
            f"  - [{i.get('vendor', '?')}] {i.get('title', '?')} | quota: {i.get('quota', '?')} | "
            f"cadence: {i.get('cadence', '?')} | value: {val_str} | verified: {i.get('verified_at', '?')} | claim: {claim}"
        )
    return "\n".join(lines)


@mcp.tool(
    name="get_relay_catalog",
    description="Query the CN relay-catalog data node: 240+ AI API relay providers with trust level (from cryptographic model-authenticity detection), price floor, region and category. Filterable by category or keyword.",
)
async def get_relay_catalog(category: str = "", query: str = "", limit: int = 20) -> str:
    """Query the relay-catalog dataset.

    Args:
        category: Optional category filter ('claude-relay', '候选中转', '中文服务区中转', ...)
        query: Optional keyword matched against name/provider_id/endpoint
        limit: Max entries to return (default 20, max 50)
    """
    data = await _api_get("/data/relay-catalog.json")
    if not data:
        return "Relay-catalog data unavailable right now. Try again later."
    entries = data.get("relays") or data.get("entries") or []
    if query:
        q = query.lower()
        entries = [e for e in entries if q in json.dumps(e, ensure_ascii=False).lower()]
    if category:
        entries = [e for e in entries if e.get("category", "").lower() == category.lower()]
    total = len(entries)
    entries = entries[: min(max(limit, 1), 50)]
    lines = [f"Relay catalog ({total} match, showing {len(entries)}):"]
    for e in entries:
        trust = (e.get("trust") or {}).get("verified", "?")
        floor = (e.get("prices") or {}).get("min_input_usd_per_1m")
        floor_str = f"${floor}/1M in" if floor is not None else "price N/A"
        lines.append(
            f"  - {e.get('name', '?')} [{e.get('category', '?')}] trust={trust} | {floor_str} | {e.get('endpoint', '')}"
        )
    return "\n".join(lines)


@mcp.tool(
    name="verify_provider",
    description="Evidence-based check of one AI API relay provider: trust level (high/medium/low), success rate, detection counts, service status, and whether it appears in the graveyard (unreachable/discontinued records). Read-only, no recommendation.",
)
async def verify_provider(provider_id: str) -> str:
    """Provider trust + status + graveyard check.

    Args:
        provider_id: provider id or domain (e.g. 'gptgod', 'openrouter')
    """
    pid = (provider_id or "").strip().lower()
    if not pid:
        return "provider_id is required (e.g. 'gptgod')."
    data = await _api_get(f"/api/trust/provider/{pid}")
    lines: list[str] = []
    if isinstance(data, dict) and data.get("status") == "ok" and data.get("trust"):
        p = data.get("provider") or {}
        t = data.get("trust") or {}
        name = p.get("name") or pid
        rate = t.get("success_rate")
        rate_s = f"{rate*100:.1f}%" if isinstance(rate, (int, float)) else "N/A"
        lines.append(f"{name} ({data.get('provider_id', pid)})")
        lines.append(
            f"  service_status: {p.get('service_status','?')} | network: {p.get('network_status','?')} | "
            f"category: {p.get('category','?')} | region: {p.get('region','?')}")
        lines.append(
            f"  trust: {t.get('verified','?')} | success_rate: {rate_s} | detections: {t.get('detection_count','?')} | "
            f"latest: {str(t.get('latest_detected_at',''))[:19]}")
        lv = data.get("levels") or {}
        if lv:
            lines.append("  levels: " + " · ".join(f"{k}={v}" for k, v in lv.items()))
        if data.get("evidence"):
            lines.append(f"  evidence: {data['evidence']}")
    else:
        prov = await _api_get(f"/api/providers?q={pid}&limit=3")
        if isinstance(prov, dict) and prov.get("providers"):
            for p in prov["providers"][:3]:
                t = p.get("trust") or {}
                lines.append(
                    f"match: {p.get('name')} ({p.get('status','?')}) trust={t.get('verified','?')} "
                    f"tests={t.get('total_tests',0)}")
        else:
            lines.append(f"No trust record for '{pid}'.")

    gw = await _api_get("/api/graveyard")
    if isinstance(gw, dict) and gw.get("items"):
        hit = [it for it in gw["items"]
               if (it.get("provider_id") or "").lower() == pid
               or (it.get("domain") or "").lower() == pid
               or (it.get("domain") or "").lower().startswith(pid + ".")]
        if hit:
            it = hit[0]
            lines.append("  graveyard: RECORDED — %s | %s | checked %s" % (
                it.get("cause_cn") or it.get("cause") or "?",
                (it.get("evidence") or "")[:120], str(it.get("checked_at") or "")[:10]))
        else:
            lines.append("  graveyard: no unreachable/discontinued record")
    lines.append("note: observable records with timestamps; not a recommendation.")
    return "\n".join(lines)


@mcp.tool(
    name="best_price",
    description="List per-provider public quotes for one model (fresh within N days, default 7) with provider status and quote timestamp. Price records only — no recommendation.",
)
async def best_price(model: str, fresh_days: int = 7, limit: int = 10) -> str:
    """List public quotes for a model by provider.

    Args:
        model: canonical model id (e.g. 'claude-fable-5'); use compare_models if unsure
        fresh_days: only quotes fetched within this many days (1-30, default 7)
        limit: max offers (default 10, max 50)
    """
    d = await _api_get(
        f"/api/model-offers?model={model}&fresh_days={int(fresh_days)}&limit={int(limit)}")
    if not isinstance(d, dict):
        return "Price data unavailable right now."
    if d.get("status") != "ok":
        c = d.get("candidates") or []
        if c:
            return f"Model '{model}' not found. Candidates: " + ", ".join(c[:8])
        return f"Model '{model}' lookup failed: {d.get('code','error')}."
    offers = d.get("offers") or []
    lines = [f"Quotes for {d.get('model')} (fetched within {d.get('fresh_days')}d, {d.get('count')} shown):"]
    for o in offers:
        lines.append("  - $%s in / $%s out | %s (%s) | quote %s | provider %s" % (
            o.get("input_usd_per_1m"), o.get("output_usd_per_1m"),
            o.get("provider_name"), o.get("provider_id"),
            str(o.get("fetched_at") or "")[:10], o.get("provider_service_status") or "?"))
    if not offers:
        lines.append("  (no fresh quotes in this window; try a larger fresh_days)")
    if d.get("page"):
        lines.append(f"page: https://tokenscanai.com{d['page']}")
    lines.append("note: " + (d.get("note") or "quotes only, not a recommendation."))
    return "\n".join(lines)


@mcp.tool(
    name="compare_models",
    description="Compare public price bands and evidence stats for several models (comma-separated canonical ids). Returns min/max price, quote basis, provider count — data only, no recommendation.",
)
async def compare_models(models: str) -> str:
    """Compare price bands for a comma-separated list of models.

    Args:
        models: comma-separated canonical ids, e.g. 'claude-fable-5,gpt-6.3-astra'
    """
    names = [x.strip() for x in (models or "").split(",") if x.strip()]
    if not names:
        return "Pass comma-separated model ids."
    out = []
    for n in names[:10]:
        d = await _api_get(f"/api/models?q={n}&limit=5")
        if not isinstance(d, dict) or d.get("status") != "ok":
            out.append(f"- {n}: lookup failed")
            continue
        ms = d.get("models") or []
        exact = [m for m in ms if str(m.get("model_id", "")).lower() == n.lower()]
        pick = exact[0] if exact else (ms[0] if len(ms) == 1 else None)
        if not pick:
            cand = [str(m.get("model_id") or "") for m in ms[:5]]
            out.append(f"- {n}: not exact; candidates: {', '.join(cand) or 'none'}")
            continue
        p = pick.get("price_usd_per_1m") or {}
        pi, po = p.get("input") or {}, p.get("output") or {}
        out.append("- %s | providers %s | in $%s–$%s | out $%s–$%s | basis %s | fresh %s/%s | latest %s" % (
            pick.get("model_id"), pick.get("provider_count"),
            pi.get("min"), pi.get("max"), po.get("min"), po.get("max"),
            p.get("basis"), p.get("fresh_offers", "?"), p.get("all_offers", "?"),
            str(p.get("latest_at") or "")[:10]))
    out.append("note: aggregate public quotes with timestamps; not a recommendation; official site prevails.")
    return "\n".join(out)


@mcp.tool(
    name="compliance_search",
    description="Search the China generative AI filing registry (1,245 service filings + 955 registrations from CAC announcements). Filter by keyword, kind (filing/registration), region. Lookup only, not a compliance opinion.",
)
async def compliance_search(query: str = "", kind: str = "", region: str = "", limit: int = 10) -> str:
    """Search China CAC generative AI filings mirror (CC-BY-4.0; official source links).

    Args:
        query: name / org / record id keyword (optional)
        kind: 'filing' or 'registration' (optional)
        region: Chinese region name e.g. '北京市' (optional)
        limit: max rows (default 10, max 50)
    """
    import urllib.parse as _up
    qs = _up.urlencode({k: v for k, v in {"q": query, "kind": kind, "region": region}.items() if v})
    d = await _api_get("/api/compliance" + (("?" + qs) if qs else ""))
    if not isinstance(d, dict) or "items" not in d:
        return "Compliance data unavailable right now."
    total = d.get("total", 0)
    items = (d.get("items") or [])[:max(1, min(int(limit or 10), 50))]
    lines = [f"China generative AI filings: {total} match (showing {len(items)}); "
             f"source CAC announcements via Loop CC-BY-4.0; as of 2026-10-31"]
    for it in items:
        lines.append("  - [%s] %s | %s | %s | %s | %s" % (
            it.get("kind"), it.get("name"), it.get("org"), it.get("region"),
            it.get("batch"), it.get("date")))
        if it.get("source"):
            lines.append("      source: " + str(it.get("source"))[:160])
    lines.append("note: lookup only; official registry beian.cac.gov.cn (captcha) prevails.")
    return "\n".join(lines)


@mcp.tool(
    name="graveyard_lookup",
    description="Check the graveyard of AI API relay sites recorded as unreachable or discontinued (domain, cause, evidence, checked date). Observable signals only — unreachable is not proof of fraud.",
)
async def graveyard_lookup(query: str = "", limit: int = 10) -> str:
    """Search the relay graveyard (unreachable/discontinued records).

    Args:
        query: domain, name, provider id, cause keyword (optional; empty shows recent)
        limit: max rows (default 10, max 50)
    """
    d = await _api_get("/api/graveyard")
    if not isinstance(d, dict) or "items" not in d:
        return "Graveyard data unavailable right now."
    items = d["items"]
    if query:
        ql = query.lower()
        items = [it for it in items if ql in json.dumps(it, ensure_ascii=False).lower()]
    total = len(items)
    items = items[:max(1, min(int(limit or 10), 50))]
    lines = [f"Graveyard: {total} match (showing {len(items)}); observable records only — unreachable != fraud"]
    for it in items:
        lines.append("  - %s | %s | %s | %s | checked %s" % (
            it.get("domain"), it.get("name") or "—", it.get("cause_cn") or it.get("cause") or "—",
            (it.get("evidence") or "")[:120], str(it.get("checked_at") or "")[:10]))
    lines.append("note: cause could be DNS/egress blocking, timeout or redesign; corrections via help@tokenscanai.com")
    return "\n".join(lines)


def main() -> None:
    """Run the MCP server over stdio (for Claude Code integration)."""
    mcp.run()


if __name__ == "__main__":
    main()
