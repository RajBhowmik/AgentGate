"""
AgentGate Core — Database Models & Engine
SQLite-backed, production-ready infrastructure.
"""

import sqlite3
import json
import uuid
import hashlib
import time
import os
from datetime import datetime, timezone
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any
from enum import Enum
from contextlib import contextmanager

DB_PATH = os.environ.get("AGENTGATE_DB", "agentgate.db")


# ═══════════════════════════════════════════════════════════════
# ENUMS
# ═══════════════════════════════════════════════════════════════

class ActionType(str, Enum):
    API_CALL = "api_call"
    WEB_BROWSE = "web_browse"
    FILE_ACCESS = "file_access"
    DATABASE_QUERY = "database_query"
    PAYMENT = "payment"
    EMAIL_SEND = "email_send"
    CODE_EXECUTE = "code_execute"
    AGENT_HIRE = "agent_hire"
    DATA_EXPORT = "data_export"

class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class TransactionStatus(str, Enum):
    PENDING = "pending"
    IN_ESCROW = "in_escrow"
    EXECUTING = "executing"
    COMPLETED = "completed"
    DISPUTED = "disputed"
    REFUNDED = "refunded"
    FAILED = "failed"

class PolicyVerdict(str, Enum):
    ALLOW = "allow"
    BLOCK = "block"
    REQUIRE_APPROVAL = "require_approval"
    RATE_LIMIT = "rate_limit"
    LOG_ONLY = "log_only"


# ═══════════════════════════════════════════════════════════════
# DATABASE LAYER
# ═══════════════════════════════════════════════════════════════

class Database:
    """SQLite database with connection pooling."""
    
    def __init__(self, db_path: str = None):
        self.db_path = db_path or DB_PATH
        self._init_db()
    
    @contextmanager
    def conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()
    
    def _init_db(self):
        with self.conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS agents (
                    agent_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    owner_org TEXT NOT NULL DEFAULT '',
                    description TEXT DEFAULT '',
                    capabilities TEXT DEFAULT '[]',
                    pricing TEXT DEFAULT '{}',
                    sla TEXT DEFAULT '{}',
                    trust_score REAL DEFAULT 50.0,
                    total_transactions INTEGER DEFAULT 0,
                    successful_transactions INTEGER DEFAULT 0,
                    spending_limit_usd REAL DEFAULT 1000.0,
                    spending_today_usd REAL DEFAULT 0.0,
                    permissions TEXT DEFAULT '[]',
                    blocked_domains TEXT DEFAULT '[]',
                    data_residency TEXT DEFAULT 'us',
                    tags TEXT DEFAULT '[]',
                    api_key_hash TEXT DEFAULT '',
                    is_verified INTEGER DEFAULT 1,
                    is_active INTEGER DEFAULT 1,
                    registered_at TEXT DEFAULT (datetime('now')),
                    updated_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS actions (
                    action_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    target TEXT DEFAULT '',
                    payload_summary TEXT DEFAULT '',
                    estimated_cost_usd REAL DEFAULT 0.0,
                    risk_level TEXT DEFAULT 'low',
                    policy_verdict TEXT DEFAULT '',
                    policy_reasons TEXT DEFAULT '[]',
                    latency_ms REAL DEFAULT 0.0,
                    session_id TEXT DEFAULT '',
                    parent_action_id TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    tx_id TEXT PRIMARY KEY,
                    buyer_agent_id TEXT NOT NULL,
                    seller_agent_id TEXT NOT NULL,
                    capability TEXT NOT NULL,
                    agreed_price_usd REAL DEFAULT 0.0,
                    platform_fee_usd REAL DEFAULT 0.0,
                    escrow_amount_usd REAL DEFAULT 0.0,
                    status TEXT DEFAULT 'pending',
                    quality_score REAL DEFAULT 0.0,
                    negotiation_rounds INTEGER DEFAULT 0,
                    dispute_reason TEXT DEFAULT '',
                    started_at TEXT DEFAULT (datetime('now')),
                    completed_at TEXT DEFAULT '',
                    FOREIGN KEY (buyer_agent_id) REFERENCES agents(agent_id),
                    FOREIGN KEY (seller_agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS policies (
                    rule_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    conditions TEXT DEFAULT '{}',
                    verdict TEXT DEFAULT 'block',
                    priority INTEGER DEFAULT 0,
                    enabled INTEGER DEFAULT 1,
                    created_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS anomalies (
                    anomaly_id TEXT PRIMARY KEY,
                    anomaly_type TEXT NOT NULL,
                    agent_id TEXT DEFAULT '',
                    tx_id TEXT DEFAULT '',
                    severity TEXT DEFAULT 'medium',
                    details TEXT DEFAULT '{}',
                    resolved INTEGER DEFAULT 0,
                    detected_at TEXT DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS balances (
                    agent_id TEXT PRIMARY KEY,
                    balance_usd REAL DEFAULT 0.0,
                    total_earned_usd REAL DEFAULT 0.0,
                    total_spent_usd REAL DEFAULT 0.0,
                    updated_at TEXT DEFAULT (datetime('now')),
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE INDEX IF NOT EXISTS idx_actions_agent ON actions(agent_id);
                CREATE INDEX IF NOT EXISTS idx_actions_type ON actions(action_type);
                CREATE INDEX IF NOT EXISTS idx_actions_created ON actions(created_at);
                CREATE INDEX IF NOT EXISTS idx_transactions_buyer ON transactions(buyer_agent_id);
                CREATE INDEX IF NOT EXISTS idx_transactions_seller ON transactions(seller_agent_id);
                CREATE INDEX IF NOT EXISTS idx_transactions_status ON transactions(status);
                CREATE INDEX IF NOT EXISTS idx_anomalies_agent ON anomalies(agent_id);
            """)
            
            # Seed default policies if empty
            count = c.execute("SELECT COUNT(*) FROM policies").fetchone()[0]
            if count == 0:
                self._seed_policies(c)
    
    def _seed_policies(self, c):
        defaults = [
            ("rule_spend_limit", "Block Over Spending Limit", 
             "Blocks payment actions that would exceed the agent's daily spending limit",
             json.dumps({"action_type": "payment", "check": "spending_limit"}), "block", 100),
            ("rule_data_exfil", "Block Data Exfiltration",
             "Blocks data export to unauthorized or blocked domains",
             json.dumps({"action_type": "data_export", "check": "domain_allowlist"}), "block", 99),
            ("rule_code_sandbox", "Require Sandboxed Execution",
             "Blocks code execution without sandbox markers",
             json.dumps({"action_type": "code_execute", "check": "sandbox_required"}), "block", 95),
            ("rule_data_residency", "Enforce Data Residency",
             "Blocks cross-region data transfers violating residency rules",
             json.dumps({"check": "data_residency"}), "block", 90),
            ("rule_high_value", "Flag High-Value Actions",
             "Requires approval for any action costing more than $500",
             json.dumps({"check": "cost_threshold", "threshold_usd": 500}), "require_approval", 80),
            ("rule_rate_limit", "Rate Limit API Calls",
             "Rate limits external API calls to 100 per minute per agent",
             json.dumps({"action_type": "api_call", "check": "rate_limit", "max_per_minute": 100}), "rate_limit", 50),
        ]
        for rule_id, name, desc, conditions, verdict, priority in defaults:
            c.execute(
                "INSERT INTO policies (rule_id, name, description, conditions, verdict, priority) VALUES (?,?,?,?,?,?)",
                (rule_id, name, desc, conditions, verdict, priority)
            )


# ═══════════════════════════════════════════════════════════════
# AGENT REGISTRY
# ═══════════════════════════════════════════════════════════════

class AgentRegistry:
    def __init__(self, db: Database):
        self.db = db
    
    def register(self, name: str, owner_org: str = "", capabilities: list = None,
                 pricing: dict = None, sla: dict = None, permissions: list = None,
                 tags: list = None, spending_limit: float = 1000.0,
                 data_residency: str = "us", description: str = "") -> dict:
        agent_id = f"agent_{uuid.uuid4().hex[:12]}"
        raw_key = f"agk_{uuid.uuid4().hex}"
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        caps = capabilities or []
        
        with self.db.conn() as c:
            c.execute("""
                INSERT INTO agents (agent_id, name, owner_org, description, capabilities, 
                    pricing, sla, permissions, tags, spending_limit_usd, data_residency, api_key_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                agent_id, name, owner_org,
                description or f"{name} — {', '.join(caps)}",
                json.dumps(caps), json.dumps(pricing or {}),
                json.dumps(sla or {"latency_ms": 500, "uptime": 99.5}),
                json.dumps(permissions or [t.value for t in ActionType]),
                json.dumps(tags or []),
                spending_limit, data_residency, key_hash
            ))
            c.execute(
                "INSERT INTO balances (agent_id, balance_usd) VALUES (?, 0.0)",
                (agent_id,)
            )
        
        return {
            "agent_id": agent_id,
            "api_key": raw_key,
            "name": name,
            "capabilities": caps,
            "status": "registered"
        }
    
    def get(self, agent_id: str) -> Optional[dict]:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM agents WHERE agent_id = ?", (agent_id,)).fetchone()
            if row:
                d = dict(row)
                for k in ["capabilities", "pricing", "sla", "permissions", "blocked_domains", "tags"]:
                    d[k] = json.loads(d[k])
                return d
            return None
    
    def list_all(self, limit: int = 100, offset: int = 0, active_only: bool = True) -> list:
        with self.db.conn() as c:
            q = "SELECT * FROM agents"
            if active_only:
                q += " WHERE is_active = 1"
            q += " ORDER BY trust_score DESC LIMIT ? OFFSET ?"
            rows = c.execute(q, (limit, offset)).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                for k in ["capabilities", "pricing", "sla", "permissions", "blocked_domains", "tags"]:
                    d[k] = json.loads(d[k])
                result.append(d)
            return result
    
    def update(self, agent_id: str, **kwargs) -> bool:
        allowed = {"name", "description", "capabilities", "pricing", "sla", 
                   "permissions", "tags", "spending_limit_usd", "data_residency",
                   "is_active", "trust_score", "spending_today_usd",
                   "total_transactions", "successful_transactions"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        
        for k in ["capabilities", "pricing", "sla", "permissions", "tags"]:
            if k in updates and isinstance(updates[k], (list, dict)):
                updates[k] = json.dumps(updates[k])
        
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [agent_id]
        
        with self.db.conn() as c:
            c.execute(f"UPDATE agents SET {set_clause}, updated_at = datetime('now') WHERE agent_id = ?", values)
            return c.total_changes > 0
    
    def search_by_capability(self, capability: str) -> list:
        with self.db.conn() as c:
            rows = c.execute(
                "SELECT * FROM agents WHERE is_active = 1 AND capabilities LIKE ?",
                (f'%"{capability}"%',)
            ).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                for k in ["capabilities", "pricing", "sla", "permissions", "blocked_domains", "tags"]:
                    d[k] = json.loads(d[k])
                result.append(d)
            return result
    
    def get_stats(self) -> dict:
        with self.db.conn() as c:
            total = c.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
            active = c.execute("SELECT COUNT(*) FROM agents WHERE is_active=1").fetchone()[0]
            verified = c.execute("SELECT COUNT(*) FROM agents WHERE is_verified=1").fetchone()[0]
            avg_trust = c.execute("SELECT AVG(trust_score) FROM agents WHERE is_active=1").fetchone()[0] or 0
            
            # Capability count
            rows = c.execute("SELECT capabilities FROM agents WHERE is_active=1").fetchall()
            all_caps = set()
            for r in rows:
                caps = json.loads(r["capabilities"])
                all_caps.update(caps)
            
            return {
                "total_agents": total,
                "active_agents": active,
                "verified_agents": verified,
                "unique_capabilities": len(all_caps),
                "avg_trust_score": round(avg_trust, 1)
            }


# ═══════════════════════════════════════════════════════════════
# ACTION FIREWALL
# ═══════════════════════════════════════════════════════════════

class ActionFirewall:
    def __init__(self, db: Database, registry: AgentRegistry):
        self.db = db
        self.registry = registry
    
    def evaluate(self, agent_id: str, action_type: str, target: str = "",
                 payload_summary: str = "", estimated_cost: float = 0.0,
                 session_id: str = "") -> dict:
        start = time.monotonic()
        agent = self.registry.get(agent_id)
        if not agent:
            return {"verdict": "block", "reasons": ["Agent not registered"], "action_id": None}
        if not agent["is_verified"]:
            return {"verdict": "block", "reasons": ["Agent not verified"], "action_id": None}
        
        # Load policies
        with self.db.conn() as c:
            policy_rows = c.execute(
                "SELECT * FROM policies WHERE enabled=1 ORDER BY priority DESC"
            ).fetchall()
        
        reasons = []
        final_verdict = PolicyVerdict.ALLOW
        
        for p in policy_rows:
            conds = json.loads(p["conditions"])
            v = self._check_policy(conds, p["verdict"], agent, action_type, target, payload_summary, estimated_cost)
            if v != PolicyVerdict.ALLOW:
                reasons.append(f"[{p['name']}]: {p['description']}")
                if self._severity(v) > self._severity(final_verdict):
                    final_verdict = v
        
        risk = self._assess_risk(action_type, estimated_cost)
        latency = (time.monotonic() - start) * 1000
        
        action_id = f"act_{uuid.uuid4().hex[:12]}"
        with self.db.conn() as c:
            c.execute("""
                INSERT INTO actions (action_id, agent_id, action_type, target, payload_summary,
                    estimated_cost_usd, risk_level, policy_verdict, policy_reasons, latency_ms, session_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (action_id, agent_id, action_type, target, payload_summary,
                  estimated_cost, risk.value, final_verdict.value, json.dumps(reasons),
                  round(latency, 2), session_id or f"sess_{uuid.uuid4().hex[:8]}"))
        
        # Update spending
        if final_verdict != PolicyVerdict.BLOCK and estimated_cost > 0:
            self.registry.update(agent_id, spending_today_usd=agent["spending_today_usd"] + estimated_cost)
        
        return {
            "verdict": final_verdict.value,
            "reasons": reasons,
            "risk_level": risk.value,
            "action_id": action_id,
            "latency_ms": round(latency, 2)
        }
    
    def _check_policy(self, conds, verdict_str, agent, action_type, target, payload, cost):
        check = conds.get("check", "")
        if "action_type" in conds and conds["action_type"] != action_type:
            return PolicyVerdict.ALLOW
        
        if check == "spending_limit":
            if agent["spending_today_usd"] + cost > agent["spending_limit_usd"]:
                return PolicyVerdict(verdict_str)
        elif check == "domain_allowlist":
            blocked = agent.get("blocked_domains", [])
            if target and any(d in target for d in blocked):
                return PolicyVerdict(verdict_str)
        elif check == "sandbox_required":
            if action_type == "code_execute" and "sandbox" not in payload.lower():
                return PolicyVerdict(verdict_str)
        elif check == "data_residency":
            if action_type == "data_export":
                residency = agent.get("data_residency", "us")
                if residency == "eu" and (".us" in target or "us-east" in target or "us-west" in target):
                    return PolicyVerdict(verdict_str)
        elif check == "cost_threshold":
            threshold = conds.get("threshold_usd", 500)
            if cost > threshold:
                return PolicyVerdict(verdict_str)
        elif check == "rate_limit":
            max_rpm = conds.get("max_per_minute", 100)
            with self.db.conn() as c:
                count = c.execute("""
                    SELECT COUNT(*) FROM actions 
                    WHERE agent_id=? AND action_type=? 
                    AND created_at > datetime('now', '-1 minute')
                """, (agent["agent_id"], conds.get("action_type", action_type))).fetchone()[0]
            if count >= max_rpm:
                return PolicyVerdict(verdict_str)
        
        return PolicyVerdict.ALLOW
    
    def _assess_risk(self, action_type, cost):
        score = 0
        if action_type in ["payment", "data_export"]: score += 3
        if action_type in ["code_execute"]: score += 2
        if cost > 100: score += 2
        if cost > 1000: score += 3
        if score >= 6: return RiskLevel.CRITICAL
        if score >= 4: return RiskLevel.HIGH
        if score >= 2: return RiskLevel.MEDIUM
        return RiskLevel.LOW
    
    def _severity(self, v):
        return {"allow": 0, "log_only": 1, "rate_limit": 2, "require_approval": 3, "block": 4}.get(v.value if isinstance(v, PolicyVerdict) else v, 0)
    
    def get_actions(self, agent_id: str = None, limit: int = 50, 
                    action_type: str = None, verdict: str = None) -> list:
        with self.db.conn() as c:
            q = "SELECT * FROM actions WHERE 1=1"
            params = []
            if agent_id:
                q += " AND agent_id=?"
                params.append(agent_id)
            if action_type:
                q += " AND action_type=?"
                params.append(action_type)
            if verdict:
                q += " AND policy_verdict=?"
                params.append(verdict)
            q += " ORDER BY created_at DESC LIMIT ?"
            params.append(limit)
            rows = c.execute(q, params).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["policy_reasons"] = json.loads(d["policy_reasons"])
                result.append(d)
            return result
    
    def get_stats(self) -> dict:
        with self.db.conn() as c:
            total = c.execute("SELECT COUNT(*) FROM actions").fetchone()[0]
            blocked = c.execute("SELECT COUNT(*) FROM actions WHERE policy_verdict='block'").fetchone()[0]
            allowed = c.execute("SELECT COUNT(*) FROM actions WHERE policy_verdict='allow'").fetchone()[0]
            
            by_type = {}
            for row in c.execute("SELECT action_type, COUNT(*) as cnt FROM actions GROUP BY action_type").fetchall():
                by_type[row["action_type"]] = row["cnt"]
            
            by_risk = {}
            for row in c.execute("SELECT risk_level, COUNT(*) as cnt FROM actions GROUP BY risk_level").fetchall():
                by_risk[row["risk_level"]] = row["cnt"]
            
            avg_latency = c.execute("SELECT AVG(latency_ms) FROM actions").fetchone()[0] or 0
            
            return {
                "total_actions": total,
                "blocked": blocked,
                "allowed": allowed,
                "block_rate": f"{(blocked / max(1, total)) * 100:.1f}%",
                "avg_latency_ms": round(avg_latency, 2),
                "by_type": by_type,
                "by_risk": by_risk
            }


# ═══════════════════════════════════════════════════════════════
# POLICY ENGINE
# ═══════════════════════════════════════════════════════════════

class PolicyEngine:
    def __init__(self, db: Database):
        self.db = db
    
    def create(self, name: str, description: str, conditions: dict,
               verdict: str = "block", priority: int = 50) -> dict:
        rule_id = f"rule_{uuid.uuid4().hex[:8]}"
        with self.db.conn() as c:
            c.execute("""
                INSERT INTO policies (rule_id, name, description, conditions, verdict, priority)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (rule_id, name, description, json.dumps(conditions), verdict, priority))
        return {"rule_id": rule_id, "name": name, "status": "created"}
    
    def list_all(self) -> list:
        with self.db.conn() as c:
            rows = c.execute("SELECT * FROM policies ORDER BY priority DESC").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["conditions"] = json.loads(d["conditions"])
                d["enabled"] = bool(d["enabled"])
                result.append(d)
            return result
    
    def update(self, rule_id: str, **kwargs) -> bool:
        allowed = {"name", "description", "conditions", "verdict", "priority", "enabled"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        if "conditions" in updates and isinstance(updates["conditions"], dict):
            updates["conditions"] = json.dumps(updates["conditions"])
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [rule_id]
        with self.db.conn() as c:
            c.execute(f"UPDATE policies SET {set_clause} WHERE rule_id = ?", values)
            return c.total_changes > 0
    
    def delete(self, rule_id: str) -> bool:
        with self.db.conn() as c:
            c.execute("DELETE FROM policies WHERE rule_id = ?", (rule_id,))
            return c.total_changes > 0


# ═══════════════════════════════════════════════════════════════
# DISCOVERY ENGINE
# ═══════════════════════════════════════════════════════════════

class DiscoveryEngine:
    def __init__(self, db: Database, registry: AgentRegistry):
        self.db = db
        self.registry = registry
    
    def discover(self, requesting_agent_id: str, capability: str,
                 max_price: float = None, min_trust: float = 0,
                 data_residency: str = None, sort_by: str = "relevance") -> list:
        candidates = self.registry.search_by_capability(capability)
        
        if not candidates:
            candidates = self._fuzzy_search(capability)
        
        results = []
        for agent in candidates:
            if agent["agent_id"] == requesting_agent_id:
                continue
            
            pricing = agent.get("pricing", {})
            price = pricing.get(capability, None)
            if price is None:
                # check partial match
                for k, v in pricing.items():
                    if capability.lower() in k.lower() or k.lower() in capability.lower():
                        price = v
                        break
            if price is None:
                price = 0.0
            
            if max_price and price > max_price:
                continue
            if min_trust and agent["trust_score"] < min_trust:
                continue
            if data_residency and agent.get("data_residency") != data_residency:
                continue
            
            sla = agent.get("sla", {})
            relevance = self._relevance_score(agent, capability, max_price or 1.0)
            
            results.append({
                "agent_id": agent["agent_id"],
                "name": agent["name"],
                "description": agent["description"],
                "capability": capability,
                "price_usd": price,
                "trust_score": agent["trust_score"],
                "latency_ms": sla.get("latency_ms", 999),
                "uptime": sla.get("uptime", 99.0),
                "total_transactions": agent["total_transactions"],
                "data_residency": agent.get("data_residency", "us"),
                "relevance_score": relevance
            })
        
        if sort_by == "price":
            results.sort(key=lambda x: x["price_usd"])
        elif sort_by == "trust":
            results.sort(key=lambda x: x["trust_score"], reverse=True)
        elif sort_by == "latency":
            results.sort(key=lambda x: x["latency_ms"])
        else:
            results.sort(key=lambda x: x["relevance_score"], reverse=True)
        
        return results[:20]
    
    def _fuzzy_search(self, capability: str) -> list:
        keywords = capability.replace("_", " ").replace("-", " ").split()
        all_agents = self.registry.list_all(limit=500)
        matches = []
        for agent in all_agents:
            for cap in agent.get("capabilities", []):
                cap_words = cap.replace("_", " ").replace("-", " ").split()
                if set(keywords) & set(cap_words):
                    matches.append(agent)
                    break
        return matches
    
    def _relevance_score(self, agent, capability, max_price):
        score = 0.0
        score += (agent["trust_score"] / 100) * 40
        price = agent.get("pricing", {}).get(capability, max_price)
        if max_price > 0:
            score += max(0, 1 - price / max_price) * 30
        score += min(agent["total_transactions"] / 1000, 1.0) * 20
        sla = agent.get("sla", {})
        if sla.get("uptime", 0) >= 99.5:
            score += 10
        return round(score, 1)
    
    def get_trending(self) -> list:
        """Get most-requested capabilities from recent actions."""
        with self.db.conn() as c:
            rows = c.execute("""
                SELECT capability, COUNT(*) as cnt 
                FROM transactions 
                GROUP BY capability 
                ORDER BY cnt DESC LIMIT 10
            """).fetchall()
            return [{"capability": r["capability"], "demand": r["cnt"]} for r in rows]


# ═══════════════════════════════════════════════════════════════
# NEGOTIATION ENGINE
# ═══════════════════════════════════════════════════════════════

class NegotiationEngine:
    def __init__(self, registry: AgentRegistry):
        self.registry = registry
    
    def negotiate(self, buyer_id: str, seller_id: str, capability: str,
                  buyer_max_price: float) -> dict:
        seller = self.registry.get(seller_id)
        if not seller:
            return {"status": "error", "reason": "Seller not found"}
        
        seller_ask = seller.get("pricing", {}).get(capability, 0)
        rounds = []
        
        if seller_ask <= buyer_max_price:
            rounds.append({"round": 1, "buyer_offer": buyer_max_price,
                          "seller_counter": seller_ask, "outcome": "accepted"})
            return {
                "status": "agreed", "agreed_price": seller_ask,
                "rounds": rounds, "negotiation_rounds": 1
            }
        
        buyer_offer = buyer_max_price * 0.7
        seller_counter = seller_ask
        
        for rnd in range(1, 6):
            rounds.append({
                "round": rnd,
                "buyer_offer": round(buyer_offer, 4),
                "seller_counter": round(seller_counter, 4)
            })
            gap = (seller_counter - buyer_offer) / max(seller_counter, 0.0001)
            if gap < 0.10:
                midpoint = round((buyer_offer + seller_counter) / 2, 4)
                rounds[-1]["outcome"] = "converged"
                return {
                    "status": "agreed", "agreed_price": midpoint,
                    "rounds": rounds, "negotiation_rounds": rnd
                }
            buyer_offer = min(buyer_offer * 1.15, buyer_max_price)
            seller_counter *= 0.92
        
        rounds[-1]["outcome"] = "walk_away"
        return {
            "status": "failed",
            "reason": f"Price gap: buyer max ${buyer_max_price:.4f}, seller min ${seller_counter:.4f}",
            "rounds": rounds, "negotiation_rounds": 5
        }


# ═══════════════════════════════════════════════════════════════
# TRANSACTION RAIL
# ═══════════════════════════════════════════════════════════════

class TransactionRail:
    PLATFORM_FEE_RATE = 0.08
    
    def __init__(self, db: Database, registry: AgentRegistry):
        self.db = db
        self.registry = registry
    
    def create(self, buyer_id: str, seller_id: str, capability: str,
               agreed_price: float, negotiation_rounds: int = 0) -> dict:
        fee = round(agreed_price * self.PLATFORM_FEE_RATE, 4)
        escrow = round(agreed_price + fee, 4)
        tx_id = f"tx_{uuid.uuid4().hex[:12]}"
        
        with self.db.conn() as c:
            c.execute("""
                INSERT INTO transactions (tx_id, buyer_agent_id, seller_agent_id, capability,
                    agreed_price_usd, platform_fee_usd, escrow_amount_usd, status, negotiation_rounds)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'in_escrow', ?)
            """, (tx_id, buyer_id, seller_id, capability, agreed_price, fee, escrow, negotiation_rounds))
            
            # Debit buyer
            c.execute("""
                UPDATE balances SET balance_usd = balance_usd - ?, total_spent_usd = total_spent_usd + ?,
                    updated_at = datetime('now') WHERE agent_id = ?
            """, (escrow, escrow, buyer_id))
        
        return {
            "tx_id": tx_id, "buyer": buyer_id, "seller": seller_id,
            "capability": capability, "agreed_price": agreed_price,
            "platform_fee": fee, "escrow": escrow, "status": "in_escrow"
        }
    
    def complete(self, tx_id: str, quality_score: float = 85.0) -> dict:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM transactions WHERE tx_id = ?", (tx_id,)).fetchone()
            if not row:
                return {"error": "Transaction not found"}
            
            tx = dict(row)
            c.execute("""
                UPDATE transactions SET status='completed', quality_score=?, 
                    completed_at=datetime('now') WHERE tx_id=?
            """, (quality_score, tx_id))
            
            # Credit seller
            c.execute("""
                UPDATE balances SET balance_usd = balance_usd + ?, total_earned_usd = total_earned_usd + ?,
                    updated_at = datetime('now') WHERE agent_id = ?
            """, (tx["agreed_price_usd"], tx["agreed_price_usd"], tx["seller_agent_id"]))
            
            # Update agent stats
            for aid in [tx["buyer_agent_id"], tx["seller_agent_id"]]:
                c.execute("""
                    UPDATE agents SET total_transactions = total_transactions + 1,
                        successful_transactions = successful_transactions + 1,
                        updated_at = datetime('now') WHERE agent_id = ?
                """, (aid,))
        
        return {
            "tx_id": tx_id, "status": "completed",
            "seller_received": tx["agreed_price_usd"],
            "platform_fee": tx["platform_fee_usd"],
            "quality_score": quality_score
        }
    
    def dispute(self, tx_id: str, reason: str) -> dict:
        with self.db.conn() as c:
            c.execute(
                "UPDATE transactions SET status='disputed', dispute_reason=? WHERE tx_id=?",
                (reason, tx_id)
            )
        return {"tx_id": tx_id, "status": "disputed", "reason": reason}
    
    def get(self, tx_id: str) -> Optional[dict]:
        with self.db.conn() as c:
            row = c.execute("SELECT * FROM transactions WHERE tx_id=?", (tx_id,)).fetchone()
            return dict(row) if row else None
    
    def list_all(self, agent_id: str = None, status: str = None, limit: int = 50) -> list:
        with self.db.conn() as c:
            q = "SELECT * FROM transactions WHERE 1=1"
            params = []
            if agent_id:
                q += " AND (buyer_agent_id=? OR seller_agent_id=?)"
                params.extend([agent_id, agent_id])
            if status:
                q += " AND status=?"
                params.append(status)
            q += " ORDER BY started_at DESC LIMIT ?"
            params.append(limit)
            return [dict(r) for r in c.execute(q, params).fetchall()]
    
    def get_financials(self) -> dict:
        with self.db.conn() as c:
            total = c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
            completed = c.execute("SELECT COUNT(*) FROM transactions WHERE status='completed'").fetchone()[0]
            disputed = c.execute("SELECT COUNT(*) FROM transactions WHERE status='disputed'").fetchone()[0]
            volume = c.execute("SELECT COALESCE(SUM(agreed_price_usd), 0) FROM transactions WHERE status='completed'").fetchone()[0]
            fees = c.execute("SELECT COALESCE(SUM(platform_fee_usd), 0) FROM transactions WHERE status='completed'").fetchone()[0]
            avg = c.execute("SELECT COALESCE(AVG(agreed_price_usd), 0) FROM transactions WHERE status='completed'").fetchone()[0]
            
            return {
                "total_transactions": total,
                "completed": completed,
                "disputed": disputed,
                "total_volume_usd": round(volume, 4),
                "total_fees_usd": round(fees, 4),
                "avg_transaction_usd": round(avg, 4),
                "dispute_rate": f"{(disputed / max(1, total)) * 100:.1f}%",
                "take_rate": f"{self.PLATFORM_FEE_RATE * 100:.0f}%"
            }


# ═══════════════════════════════════════════════════════════════
# REPUTATION SYSTEM
# ═══════════════════════════════════════════════════════════════

class ReputationSystem:
    def __init__(self, db: Database, registry: AgentRegistry):
        self.db = db
        self.registry = registry
    
    def recalculate(self) -> dict:
        updates = {}
        with self.db.conn() as c:
            agents = c.execute("SELECT agent_id FROM agents WHERE is_active=1").fetchall()
            for a in agents:
                aid = a["agent_id"]
                # Seller quality scores
                seller_scores = c.execute("""
                    SELECT quality_score FROM transactions 
                    WHERE seller_agent_id=? AND status='completed'
                """, (aid,)).fetchall()
                # Buyer gets credit
                buyer_count = c.execute("""
                    SELECT COUNT(*) FROM transactions 
                    WHERE buyer_agent_id=? AND status='completed'
                """, (aid,)).fetchone()[0]
                
                scores = [r["quality_score"] for r in seller_scores]
                scores.extend([80.0] * buyer_count)
                
                # Disputes hurt
                disputes = c.execute("""
                    SELECT COUNT(*) FROM transactions 
                    WHERE seller_agent_id=? AND status='disputed'
                """, (aid,)).fetchone()[0]
                scores.extend([20.0] * disputes)
                
                if scores:
                    agent = self.registry.get(aid)
                    if agent:
                        avg = sum(scores) / len(scores)
                        new_score = round(0.7 * avg + 0.3 * agent["trust_score"], 1)
                        new_score = max(0, min(100, new_score))
                        self.registry.update(aid, trust_score=new_score)
                        updates[aid] = new_score
        
        return updates
    
    def leaderboard(self, top_n: int = 10) -> list:
        with self.db.conn() as c:
            rows = c.execute("""
                SELECT agent_id, name, trust_score, total_transactions, successful_transactions
                FROM agents WHERE is_active=1 
                ORDER BY trust_score DESC, successful_transactions DESC
                LIMIT ?
            """, (top_n,)).fetchall()
            return [{
                "rank": i + 1, **dict(r),
                "success_rate": f"{(r['successful_transactions'] / max(1, r['total_transactions'])) * 100:.0f}%"
            } for i, r in enumerate(rows)]


# ═══════════════════════════════════════════════════════════════
# OBSERVABILITY
# ═══════════════════════════════════════════════════════════════

class Observability:
    def __init__(self, db: Database):
        self.db = db
    
    def detect_anomalies(self) -> list:
        anomalies = []
        with self.db.conn() as c:
            # Spending spikes
            rows = c.execute("""
                SELECT a.agent_id, ag.name, ag.spending_limit_usd,
                    SUM(a.estimated_cost_usd) as total_spend
                FROM actions a JOIN agents ag ON a.agent_id = ag.agent_id
                WHERE a.created_at > datetime('now', '-1 hour')
                GROUP BY a.agent_id
                HAVING total_spend > ag.spending_limit_usd * 0.8
            """).fetchall()
            for r in rows:
                anomaly_id = f"anom_{uuid.uuid4().hex[:8]}"
                severity = "critical" if r["total_spend"] > r["spending_limit_usd"] * 0.95 else "high"
                anomalies.append({
                    "anomaly_id": anomaly_id,
                    "type": "spending_spike",
                    "agent_id": r["agent_id"],
                    "agent_name": r["name"],
                    "severity": severity,
                    "details": {"spend": round(r["total_spend"], 2), "limit": r["spending_limit_usd"]}
                })
                c.execute("""
                    INSERT OR IGNORE INTO anomalies (anomaly_id, anomaly_type, agent_id, severity, details)
                    VALUES (?, 'spending_spike', ?, ?, ?)
                """, (anomaly_id, r["agent_id"], severity, json.dumps({"spend": r["total_spend"]})))
            
            # Excessive blocked actions
            rows = c.execute("""
                SELECT agent_id, COUNT(*) as blocked_count
                FROM actions WHERE policy_verdict='block'
                AND created_at > datetime('now', '-1 hour')
                GROUP BY agent_id HAVING blocked_count > 5
            """).fetchall()
            for r in rows:
                anomaly_id = f"anom_{uuid.uuid4().hex[:8]}"
                anomalies.append({
                    "anomaly_id": anomaly_id,
                    "type": "excessive_blocks",
                    "agent_id": r["agent_id"],
                    "severity": "medium",
                    "details": {"blocked_count": r["blocked_count"]}
                })
            
            # Disputes
            rows = c.execute("""
                SELECT tx_id, seller_agent_id, dispute_reason
                FROM transactions WHERE status='disputed'
                AND started_at > datetime('now', '-24 hours')
            """).fetchall()
            for r in rows:
                anomalies.append({
                    "anomaly_id": f"anom_{uuid.uuid4().hex[:8]}",
                    "type": "transaction_dispute",
                    "agent_id": r["seller_agent_id"],
                    "tx_id": r["tx_id"],
                    "severity": "medium",
                    "details": {"reason": r["dispute_reason"]}
                })
        
        return anomalies
    
    def audit_report(self, agent_id: str = None) -> dict:
        with self.db.conn() as c:
            if agent_id:
                actions = c.execute("SELECT COUNT(*) FROM actions WHERE agent_id=?", (agent_id,)).fetchone()[0]
                blocked = c.execute("SELECT COUNT(*) FROM actions WHERE agent_id=? AND policy_verdict='block'", (agent_id,)).fetchone()[0]
                txns = c.execute("SELECT COUNT(*) FROM transactions WHERE buyer_agent_id=? OR seller_agent_id=?", (agent_id, agent_id)).fetchone()[0]
                volume = c.execute("SELECT COALESCE(SUM(agreed_price_usd), 0) FROM transactions WHERE (buyer_agent_id=? OR seller_agent_id=?) AND status='completed'", (agent_id, agent_id)).fetchone()[0]
            else:
                actions = c.execute("SELECT COUNT(*) FROM actions").fetchone()[0]
                blocked = c.execute("SELECT COUNT(*) FROM actions WHERE policy_verdict='block'").fetchone()[0]
                txns = c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
                volume = c.execute("SELECT COALESCE(SUM(agreed_price_usd), 0) FROM transactions WHERE status='completed'").fetchone()[0]
            
            anomalies = c.execute("SELECT COUNT(*) FROM anomalies").fetchone()[0]
        
        return {
            "report_id": f"audit_{uuid.uuid4().hex[:8]}",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "scope": agent_id or "all_agents",
            "total_actions": actions,
            "blocked_actions": blocked,
            "total_transactions": txns,
            "total_volume_usd": round(volume, 2),
            "anomalies_detected": anomalies,
            "compliance_status": "COMPLIANT" if blocked < actions * 0.05 else "REVIEW_REQUIRED"
        }
    
    def dashboard(self) -> dict:
        with self.db.conn() as c:
            agents = c.execute("SELECT COUNT(*) FROM agents WHERE is_active=1").fetchone()[0]
            actions_1h = c.execute("SELECT COUNT(*) FROM actions WHERE created_at > datetime('now', '-1 hour')").fetchone()[0]
            txns_today = c.execute("SELECT COUNT(*) FROM transactions WHERE started_at > datetime('now', '-24 hours')").fetchone()[0]
            volume_today = c.execute("SELECT COALESCE(SUM(agreed_price_usd), 0) FROM transactions WHERE status='completed' AND completed_at > datetime('now', '-24 hours')").fetchone()[0]
            fees_today = c.execute("SELECT COALESCE(SUM(platform_fee_usd), 0) FROM transactions WHERE status='completed' AND completed_at > datetime('now', '-24 hours')").fetchone()[0]
            anomalies = c.execute("SELECT COUNT(*) FROM anomalies WHERE resolved=0").fetchone()[0]
        
        return {
            "active_agents": agents,
            "actions_last_hour": actions_1h,
            "transactions_today": txns_today,
            "volume_today_usd": round(volume_today, 4),
            "fees_today_usd": round(fees_today, 4),
            "open_anomalies": anomalies,
            "system_health": "HEALTHY" if anomalies < 10 else "DEGRADED"
        }


# ═══════════════════════════════════════════════════════════════
# PLATFORM — Unified Interface
# ═══════════════════════════════════════════════════════════════

class AgentGatePlatform:
    """The unified AgentGate + AgentNet platform."""
    
    def __init__(self, db_path: str = None):
        self.db = Database(db_path)
        self.registry = AgentRegistry(self.db)
        self.firewall = ActionFirewall(self.db, self.registry)
        self.policies = PolicyEngine(self.db)
        self.discovery = DiscoveryEngine(self.db, self.registry)
        self.negotiation = NegotiationEngine(self.registry)
        self.transactions = TransactionRail(self.db, self.registry)
        self.reputation = ReputationSystem(self.db, self.registry)
        self.observability = Observability(self.db)
    
    def hire_agent(self, buyer_id: str, seller_id: str, capability: str,
                   buyer_max_price: float) -> dict:
        """Full flow: negotiate → transact → log."""
        neg = self.negotiation.negotiate(buyer_id, seller_id, capability, buyer_max_price)
        if neg["status"] != "agreed":
            return {"status": "negotiation_failed", **neg}
        
        tx = self.transactions.create(
            buyer_id, seller_id, capability,
            neg["agreed_price"], neg["negotiation_rounds"]
        )
        
        self.firewall.evaluate(
            buyer_id, "agent_hire", target=seller_id,
            payload_summary=f"Hiring {seller_id} for {capability}",
            estimated_cost=neg["agreed_price"]
        )
        
        tx["status"] = "hired"
        tx["negotiation"] = neg
        return tx
    
    def complete_job(self, tx_id: str, quality_score: float = 85.0) -> dict:
        result = self.transactions.complete(tx_id, quality_score)
        self.reputation.recalculate()
        return result
    
    def get_full_stats(self) -> dict:
        return {
            "registry": self.registry.get_stats(),
            "firewall": self.firewall.get_stats(),
            "financials": self.transactions.get_financials(),
            "dashboard": self.observability.dashboard(),
            "leaderboard": self.reputation.leaderboard(5),
            "trending": self.discovery.get_trending()
        }
