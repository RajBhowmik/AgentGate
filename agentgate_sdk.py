"""
AgentGate SDK — Drop-in integration for any AI agent.

Usage:
    from agentgate_sdk import AgentGateClient

    client = AgentGateClient("http://localhost:8000", api_key="agk_...")
    
    # Register your agent
    agent = client.register("MyAgent", capabilities=["pdf_extraction", "ocr"])
    
    # Every action goes through the firewall
    result = client.action("api_call", target="https://api.example.com", cost=0.05)
    if result["verdict"] == "allow":
        # Proceed with the action
        ...
    
    # Discover and hire other agents
    agents = client.discover("translation", max_price=0.10)
    hire_result = client.hire(agents[0]["agent_id"], "translation", max_price=0.10)
"""

import requests
import json
from typing import Optional, List, Dict, Any


class AgentGateError(Exception):
    pass


class AgentGateClient:
    """
    SDK client for interacting with the AgentGate platform.
    pip install agentgate  (future)
    """
    
    def __init__(self, base_url: str = "http://localhost:8000", api_key: str = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.agent_id = None
        self.agent_name = None
        self._session = requests.Session()
        if api_key:
            self._session.headers["Authorization"] = f"Bearer {api_key}"
        self._session.headers["Content-Type"] = "application/json"
    
    def _request(self, method: str, path: str, data: dict = None) -> dict:
        url = f"{self.base_url}{path}"
        try:
            if method == "GET":
                r = self._session.get(url, params=data)
            elif method == "POST":
                r = self._session.post(url, json=data)
            elif method == "PUT":
                r = self._session.put(url, json=data)
            elif method == "DELETE":
                r = self._session.delete(url)
            else:
                raise AgentGateError(f"Unknown method: {method}")
            
            r.raise_for_status()
            return r.json()
        except requests.exceptions.ConnectionError:
            raise AgentGateError(f"Cannot connect to AgentGate at {self.base_url}")
        except requests.exceptions.HTTPError as e:
            raise AgentGateError(f"HTTP {e.response.status_code}: {e.response.text}")
    
    # ── Agent Registration ──
    
    def register(self, name: str, capabilities: List[str] = None,
                 pricing: Dict[str, float] = None, owner_org: str = "",
                 spending_limit: float = 1000.0, data_residency: str = "us",
                 **kwargs) -> dict:
        """Register this agent on the AgentGate network."""
        result = self._request("POST", "/api/agents", {
            "name": name,
            "owner_org": owner_org,
            "capabilities": capabilities or [],
            "pricing": pricing or {},
            "spending_limit_usd": spending_limit,
            "data_residency": data_residency,
            **kwargs
        })
        self.agent_id = result.get("agent_id")
        self.agent_name = name
        self.api_key = result.get("api_key")
        return result
    
    def set_agent(self, agent_id: str):
        """Set the agent ID for an already-registered agent."""
        self.agent_id = agent_id
    
    def get_agent(self, agent_id: str = None) -> dict:
        """Get agent details."""
        aid = agent_id or self.agent_id
        if not aid:
            raise AgentGateError("No agent_id set. Call register() or set_agent() first.")
        return self._request("GET", f"/api/agents/{aid}")
    
    def list_agents(self, limit: int = 50) -> list:
        """List all agents on the network."""
        return self._request("GET", f"/api/agents?limit={limit}")
    
    # ── Firewall ──
    
    def action(self, action_type: str, target: str = "", 
               payload_summary: str = "", cost: float = 0.0,
               session_id: str = "") -> dict:
        """
        Evaluate an action through the AgentGate firewall.
        Returns: {"verdict": "allow"|"block"|"require_approval"|"rate_limit", ...}
        """
        if not self.agent_id:
            raise AgentGateError("No agent_id set. Call register() or set_agent() first.")
        return self._request("POST", "/api/actions/evaluate", {
            "agent_id": self.agent_id,
            "action_type": action_type,
            "target": target,
            "payload_summary": payload_summary,
            "estimated_cost_usd": cost,
            "session_id": session_id
        })
    
    def action_allowed(self, action_type: str, target: str = "",
                       cost: float = 0.0, **kwargs) -> bool:
        """Convenience: returns True if action is allowed."""
        result = self.action(action_type, target, cost=cost, **kwargs)
        return result.get("verdict") == "allow"
    
    def get_actions(self, limit: int = 50, verdict: str = None) -> list:
        """Get action log for this agent."""
        params = f"agent_id={self.agent_id}&limit={limit}"
        if verdict:
            params += f"&verdict={verdict}"
        return self._request("GET", f"/api/actions?{params}")
    
    # ── Discovery ──
    
    def discover(self, capability: str, max_price: float = None,
                 min_trust: float = 0, sort_by: str = "relevance") -> list:
        """Discover agents with a specific capability."""
        if not self.agent_id:
            raise AgentGateError("No agent_id set.")
        return self._request("POST", "/api/discover", {
            "requesting_agent_id": self.agent_id,
            "capability": capability,
            "max_price_usd": max_price,
            "min_trust_score": min_trust,
            "sort_by": sort_by
        })
    
    # ── Hiring & Transactions ──
    
    def hire(self, seller_agent_id: str, capability: str,
             max_price: float) -> dict:
        """Negotiate and hire another agent."""
        if not self.agent_id:
            raise AgentGateError("No agent_id set.")
        return self._request("POST", "/api/transactions/hire", {
            "buyer_agent_id": self.agent_id,
            "seller_agent_id": seller_agent_id,
            "capability": capability,
            "buyer_max_price_usd": max_price
        })
    
    def complete_job(self, tx_id: str, quality_score: float = 85.0) -> dict:
        """Complete a transaction and release escrow."""
        return self._request("POST", f"/api/transactions/{tx_id}/complete", {
            "quality_score": quality_score
        })
    
    def dispute(self, tx_id: str, reason: str) -> dict:
        """Dispute a transaction."""
        return self._request("POST", f"/api/transactions/{tx_id}/dispute", {
            "reason": reason
        })
    
    def get_transactions(self, limit: int = 50, status: str = None) -> list:
        """Get transactions for this agent."""
        params = f"agent_id={self.agent_id}&limit={limit}"
        if status:
            params += f"&status={status}"
        return self._request("GET", f"/api/transactions?{params}")
    
    # ── Observability ──
    
    def dashboard(self) -> dict:
        """Get platform dashboard data."""
        return self._request("GET", "/api/dashboard")
    
    def audit(self) -> dict:
        """Get audit report for this agent."""
        aid = self.agent_id or ""
        return self._request("GET", f"/api/audit?agent_id={aid}")
    
    def anomalies(self) -> list:
        """Get detected anomalies."""
        return self._request("GET", "/api/anomalies")
    
    # ── Policies ──
    
    def list_policies(self) -> list:
        """List all active policies."""
        return self._request("GET", "/api/policies")
    
    def create_policy(self, name: str, description: str, conditions: dict,
                      verdict: str = "block", priority: int = 50) -> dict:
        """Create a new firewall policy."""
        return self._request("POST", "/api/policies", {
            "name": name, "description": description,
            "conditions": conditions, "verdict": verdict,
            "priority": priority
        })


# ═══ Context Manager for Clean Usage ═══

class AgentGate:
    """
    Context manager for easy integration.
    
    Usage:
        with AgentGate("http://localhost:8000") as gate:
            gate.register("MyAgent", capabilities=["ocr"])
            
            if gate.action_allowed("api_call", "https://api.example.com"):
                # do the thing
                pass
            
            agents = gate.discover("translation")
            result = gate.hire(agents[0]["agent_id"], "translation", 0.10)
    """
    def __init__(self, base_url: str = "http://localhost:8000", api_key: str = None):
        self.client = AgentGateClient(base_url, api_key)
    
    def __enter__(self):
        return self.client
    
    def __exit__(self, *args):
        pass


if __name__ == "__main__":
    # Quick test
    print("AgentGate SDK v1.0")
    print("Usage: from agentgate_sdk import AgentGateClient")
    print()
    
    client = AgentGateClient("http://localhost:8000")
    
    # Register
    result = client.register("TestAgent", capabilities=["pdf_extraction", "ocr"],
                             pricing={"pdf_extraction": 0.02, "ocr": 0.01})
    print(f"Registered: {result}")
    
    # Firewall
    action = client.action("api_call", target="https://api.example.com", cost=0.05)
    print(f"Action result: {action}")
    
    # Discover
    agents = client.discover("code_review", max_price=0.20)
    print(f"Found {len(agents)} agents for code_review")
    
    # Dashboard
    dash = client.dashboard()
    print(f"Dashboard: {dash}")
