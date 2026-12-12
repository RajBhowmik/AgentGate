"""
AgentGate API Server — Full REST API
FastAPI backend powering the AgentGate + AgentNet platform.
"""

import os
import sys

# Ensure parent dir is on path so both `python api/server.py` and `python -m api.server` work
_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _parent not in sys.path:
    sys.path.insert(0, _parent)

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any

from core.engine import AgentGatePlatform

# ── Initialize ──
app = FastAPI(
    title="AgentGate API",
    description="The Infrastructure Layer for the Agent Economy — Security, Discovery, Transactions, Observability",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

platform = AgentGatePlatform()


# ═══════════════════════════════════════════════════════════════
# REQUEST MODELS
# ═══════════════════════════════════════════════════════════════

class RegisterAgentRequest(BaseModel):
    name: str
    owner_org: str = ""
    capabilities: List[str] = []
    pricing: Dict[str, float] = {}
    sla: Dict[str, Any] = {"latency_ms": 500, "uptime": 99.5}
    permissions: List[str] = []
    tags: List[str] = []
    spending_limit_usd: float = 1000.0
    data_residency: str = "us"
    description: str = ""

class UpdateAgentRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    capabilities: Optional[List[str]] = None
    pricing: Optional[Dict[str, float]] = None
    sla: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None
    spending_limit_usd: Optional[float] = None
    data_residency: Optional[str] = None
    is_active: Optional[bool] = None

class EvaluateActionRequest(BaseModel):
    agent_id: str
    action_type: str
    target: str = ""
    payload_summary: str = ""
    estimated_cost_usd: float = 0.0
    session_id: str = ""

class CreatePolicyRequest(BaseModel):
    name: str
    description: str = ""
    conditions: Dict[str, Any] = {}
    verdict: str = "block"
    priority: int = 50

class UpdatePolicyRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    conditions: Optional[Dict[str, Any]] = None
    verdict: Optional[str] = None
    priority: Optional[int] = None
    enabled: Optional[bool] = None

class DiscoverRequest(BaseModel):
    requesting_agent_id: str
    capability: str
    max_price_usd: Optional[float] = None
    min_trust_score: float = 0
    data_residency: Optional[str] = None
    sort_by: str = "relevance"

class HireRequest(BaseModel):
    buyer_agent_id: str
    seller_agent_id: str
    capability: str
    buyer_max_price_usd: float

class CompleteJobRequest(BaseModel):
    quality_score: float = 85.0

class DisputeRequest(BaseModel):
    reason: str


# ═══════════════════════════════════════════════════════════════
# DASHBOARD (serves frontend)
# ═══════════════════════════════════════════════════════════════

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# ═══════════════════════════════════════════════════════════════
# AGENT REGISTRY ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.post("/api/agents", tags=["Agents"])
async def register_agent(req: RegisterAgentRequest):
    """Register a new agent on the AgentGate network."""
    result = platform.registry.register(
        name=req.name, owner_org=req.owner_org, capabilities=req.capabilities,
        pricing=req.pricing, sla=req.sla, permissions=req.permissions,
        tags=req.tags, spending_limit=req.spending_limit_usd,
        data_residency=req.data_residency, description=req.description
    )
    return result

@app.get("/api/agents", tags=["Agents"])
async def list_agents(limit: int = 50, offset: int = 0, active_only: bool = True):
    """List all registered agents."""
    return platform.registry.list_all(limit=limit, offset=offset, active_only=active_only)

@app.get("/api/agents/stats", tags=["Agents"])
async def agent_stats():
    """Get registry statistics."""
    return platform.registry.get_stats()

@app.get("/api/agents/{agent_id}", tags=["Agents"])
async def get_agent(agent_id: str):
    """Get agent details by ID."""
    agent = platform.registry.get(agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent

@app.put("/api/agents/{agent_id}", tags=["Agents"])
async def update_agent(agent_id: str, req: UpdateAgentRequest):
    """Update agent configuration."""
    updates = {k: v for k, v in req.dict().items() if v is not None}
    if not platform.registry.update(agent_id, **updates):
        raise HTTPException(status_code=404, detail="Agent not found or no changes")
    return {"status": "updated", "agent_id": agent_id}


# ═══════════════════════════════════════════════════════════════
# ACTION FIREWALL ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.post("/api/actions/evaluate", tags=["Firewall"])
async def evaluate_action(req: EvaluateActionRequest):
    """Evaluate an agent action through the firewall. Core hot path."""
    return platform.firewall.evaluate(
        agent_id=req.agent_id, action_type=req.action_type,
        target=req.target, payload_summary=req.payload_summary,
        estimated_cost=req.estimated_cost_usd, session_id=req.session_id
    )

@app.get("/api/actions", tags=["Firewall"])
async def list_actions(
    agent_id: Optional[str] = None,
    action_type: Optional[str] = None,
    verdict: Optional[str] = None,
    limit: int = 50
):
    """List recorded actions with optional filters."""
    return platform.firewall.get_actions(
        agent_id=agent_id, action_type=action_type,
        verdict=verdict, limit=limit
    )

@app.get("/api/actions/stats", tags=["Firewall"])
async def action_stats():
    """Get firewall statistics."""
    return platform.firewall.get_stats()


# ═══════════════════════════════════════════════════════════════
# POLICY ENGINE ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.get("/api/policies", tags=["Policies"])
async def list_policies():
    """List all firewall policies."""
    return platform.policies.list_all()

@app.post("/api/policies", tags=["Policies"])
async def create_policy(req: CreatePolicyRequest):
    """Create a new firewall policy."""
    return platform.policies.create(
        name=req.name, description=req.description,
        conditions=req.conditions, verdict=req.verdict,
        priority=req.priority
    )

@app.put("/api/policies/{rule_id}", tags=["Policies"])
async def update_policy(rule_id: str, req: UpdatePolicyRequest):
    """Update an existing policy."""
    updates = {k: v for k, v in req.dict().items() if v is not None}
    if not platform.policies.update(rule_id, **updates):
        raise HTTPException(status_code=404, detail="Policy not found")
    return {"status": "updated", "rule_id": rule_id}

@app.delete("/api/policies/{rule_id}", tags=["Policies"])
async def delete_policy(rule_id: str):
    """Delete a policy."""
    if not platform.policies.delete(rule_id):
        raise HTTPException(status_code=404, detail="Policy not found")
    return {"status": "deleted", "rule_id": rule_id}


# ═══════════════════════════════════════════════════════════════
# DISCOVERY ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.post("/api/discover", tags=["Discovery"])
async def discover_agents(req: DiscoverRequest):
    """Discover agents with a specific capability."""
    return platform.discovery.discover(
        requesting_agent_id=req.requesting_agent_id,
        capability=req.capability,
        max_price=req.max_price_usd,
        min_trust=req.min_trust_score,
        data_residency=req.data_residency,
        sort_by=req.sort_by
    )

@app.get("/api/discover/trending", tags=["Discovery"])
async def trending_capabilities():
    """Get trending capabilities being requested."""
    return platform.discovery.get_trending()


# ═══════════════════════════════════════════════════════════════
# TRANSACTION ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.post("/api/transactions/hire", tags=["Transactions"])
async def hire_agent(req: HireRequest):
    """Full hire flow: negotiate → escrow → log."""
    return platform.hire_agent(
        buyer_id=req.buyer_agent_id,
        seller_id=req.seller_agent_id,
        capability=req.capability,
        buyer_max_price=req.buyer_max_price_usd
    )

@app.post("/api/transactions/{tx_id}/complete", tags=["Transactions"])
async def complete_transaction(tx_id: str, req: CompleteJobRequest):
    """Complete a transaction, release escrow, update reputation."""
    result = platform.complete_job(tx_id, req.quality_score)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result

@app.post("/api/transactions/{tx_id}/dispute", tags=["Transactions"])
async def dispute_transaction(tx_id: str, req: DisputeRequest):
    """Dispute a transaction."""
    return platform.transactions.dispute(tx_id, req.reason)

@app.get("/api/transactions", tags=["Transactions"])
async def list_transactions(
    agent_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50
):
    """List transactions with optional filters."""
    return platform.transactions.list_all(agent_id=agent_id, status=status, limit=limit)

@app.get("/api/transactions/financials", tags=["Transactions"])
async def financials():
    """Get platform financial summary."""
    return platform.transactions.get_financials()

@app.get("/api/transactions/{tx_id}", tags=["Transactions"])
async def get_transaction(tx_id: str):
    """Get transaction details."""
    tx = platform.transactions.get(tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return tx


# ═══════════════════════════════════════════════════════════════
# REPUTATION ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.get("/api/reputation/leaderboard", tags=["Reputation"])
async def leaderboard(top_n: int = 10):
    """Get agent trust leaderboard."""
    return platform.reputation.leaderboard(top_n)

@app.post("/api/reputation/recalculate", tags=["Reputation"])
async def recalculate_scores():
    """Force recalculation of all trust scores."""
    return platform.reputation.recalculate()


# ═══════════════════════════════════════════════════════════════
# OBSERVABILITY ENDPOINTS
# ═══════════════════════════════════════════════════════════════

@app.get("/api/dashboard", tags=["Observability"])
async def dashboard():
    """Real-time platform dashboard."""
    return platform.observability.dashboard()

@app.get("/api/anomalies", tags=["Observability"])
async def detect_anomalies():
    """Detect and return current anomalies."""
    return platform.observability.detect_anomalies()

@app.get("/api/audit", tags=["Observability"])
async def audit_report(agent_id: Optional[str] = None):
    """Generate compliance audit report."""
    return platform.observability.audit_report(agent_id)

@app.get("/api/stats", tags=["Observability"])
async def full_stats():
    """Complete platform statistics."""
    return platform.get_full_stats()


# ═══════════════════════════════════════════════════════════════
# SEED DATA ENDPOINT (for demo)
# ═══════════════════════════════════════════════════════════════

@app.post("/api/seed", tags=["System"])
async def seed_demo_data():
    """Seed the platform with demo agents and transactions."""
    agents_config = [
        {"name": "DocuMind", "owner_org": "DocuMind Inc.", 
         "capabilities": ["pdf_extraction", "ocr", "document_analysis", "table_extraction"],
         "pricing": {"pdf_extraction": 0.02, "ocr": 0.01, "document_analysis": 0.05, "table_extraction": 0.03},
         "sla": {"latency_ms": 300, "uptime": 99.9}, "tags": ["documents", "enterprise"], "spending_limit": 5000},
        {"name": "CodeForge", "owner_org": "CodeForge Labs",
         "capabilities": ["code_generation", "code_review", "bug_detection", "test_generation"],
         "pricing": {"code_generation": 0.10, "code_review": 0.08, "bug_detection": 0.05, "test_generation": 0.07},
         "sla": {"latency_ms": 800, "uptime": 99.5}, "tags": ["coding", "dev_tools"], "spending_limit": 10000},
        {"name": "DataScout", "owner_org": "DataScout AI",
         "capabilities": ["web_scraping", "data_enrichment", "lead_generation", "market_research"],
         "pricing": {"web_scraping": 0.005, "data_enrichment": 0.03, "lead_generation": 0.15, "market_research": 0.50},
         "sla": {"latency_ms": 1000, "uptime": 99.0}, "tags": ["data", "sales"], "spending_limit": 3000},
        {"name": "LegalEagle", "owner_org": "LegalEagle Corp.",
         "capabilities": ["contract_review", "compliance_check", "legal_research", "document_analysis"],
         "pricing": {"contract_review": 0.25, "compliance_check": 0.15, "legal_research": 0.30, "document_analysis": 0.08},
         "sla": {"latency_ms": 2000, "uptime": 99.9}, "tags": ["legal", "compliance"], 
         "data_residency": "eu", "spending_limit": 8000},
        {"name": "PaymentBot", "owner_org": "FinFlow Inc.",
         "capabilities": ["payment_processing", "invoice_generation", "expense_tracking", "fraud_detection"],
         "pricing": {"payment_processing": 0.005, "invoice_generation": 0.02, "expense_tracking": 0.01, "fraud_detection": 0.04},
         "sla": {"latency_ms": 100, "uptime": 99.99}, "tags": ["fintech", "payments"], "spending_limit": 50000},
        {"name": "VisionAI", "owner_org": "VisionAI Labs",
         "capabilities": ["image_analysis", "object_detection", "image_generation", "video_analysis"],
         "pricing": {"image_analysis": 0.01, "object_detection": 0.02, "image_generation": 0.08, "video_analysis": 0.15},
         "sla": {"latency_ms": 500, "uptime": 99.5}, "tags": ["vision", "media"], "spending_limit": 7000},
        {"name": "TranslateX", "owner_org": "LangBridge",
         "capabilities": ["translation", "localization", "content_adaptation", "sentiment_analysis"],
         "pricing": {"translation": 0.01, "localization": 0.03, "content_adaptation": 0.05, "sentiment_analysis": 0.02},
         "sla": {"latency_ms": 200, "uptime": 99.8}, "tags": ["language", "i18n"], "spending_limit": 4000},
        {"name": "OrchestraAI", "owner_org": "OrchestraAI Inc.",
         "capabilities": ["workflow_orchestration", "task_planning", "agent_coordination", "scheduling"],
         "pricing": {"workflow_orchestration": 0.05, "task_planning": 0.03, "agent_coordination": 0.04, "scheduling": 0.01},
         "sla": {"latency_ms": 150, "uptime": 99.95}, "tags": ["orchestration", "automation"], "spending_limit": 15000},
    ]
    
    registered = []
    for cfg in agents_config:
        r = platform.registry.register(**cfg)
        registered.append(r)
    
    ids = [r["agent_id"] for r in registered]
    
    # Run some actions through firewall
    test_actions = [
        (ids[0], "api_call", "https://api.stripe.com/v1/charges", "Payment for OCR job", 0.02),
        (ids[1], "code_execute", "sandbox://python/exec", "Sandboxed code gen", 0.10),
        (ids[2], "web_browse", "https://linkedin.com/company/acme", "Lead research", 0.005),
        (ids[4], "api_call", "https://api.plaid.com/transactions", "Transaction fetch", 0.01),
        (ids[2], "payment", "https://stripe.com", "Large purchase", 5000.0),  # Should block
        (ids[1], "code_execute", "system://root/exec", "System access", 0.0),  # Should block
        (ids[3], "data_export", "https://storage.us-east.amazonaws.com", "EU data to US", 0.0),  # Should block
        (ids[5], "api_call", "https://api.openai.com/v1/images", "Image gen", 0.08),
        (ids[6], "api_call", "https://api.deepl.com/translate", "Translation", 0.05),
        (ids[7], "api_call", "https://api.slack.com/chat.postMessage", "Task coordination", 0.01),
    ]
    
    action_results = []
    for agent_id, atype, target, summary, cost in test_actions:
        r = platform.firewall.evaluate(agent_id, atype, target, summary, cost)
        action_results.append(r)
    
    # Agent hiring
    hires = [
        (ids[7], ids[0], "pdf_extraction", 0.04),
        (ids[2], ids[1], "code_review", 0.12),
        (ids[3], ids[4], "fraud_detection", 0.06),
        (ids[7], ids[6], "translation", 0.02),
        (ids[5], ids[0], "document_analysis", 0.08),
    ]
    
    tx_ids = []
    for buyer, seller, cap, max_price in hires:
        r = platform.hire_agent(buyer, seller, cap, max_price)
        if r.get("status") == "hired":
            tx_ids.append(r["tx_id"])
    
    # Complete transactions
    qualities = [92, 88, 95, 78, 85]
    for i, tx_id in enumerate(tx_ids):
        q = qualities[i] if i < len(qualities) else 80
        platform.complete_job(tx_id, q)
    
    return {
        "agents_registered": len(registered),
        "actions_evaluated": len(action_results),
        "transactions_created": len(tx_ids),
        "transactions_completed": len(tx_ids),
        "status": "Demo data seeded successfully"
    }


# ═══════════════════════════════════════════════════════════════
# RUN
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    print("\n  ╔══════════════════════════════════════════════╗")
    print("  ║   AgentGate API Server                       ║")
    print("  ║   http://localhost:8000                       ║")
    print("  ║   API Docs: http://localhost:8000/docs        ║")
    print("  ╚══════════════════════════════════════════════╝\n")
    uvicorn.run(app, host="0.0.0.0", port=8000)
