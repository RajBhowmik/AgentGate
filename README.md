# ⬡ AgentGate

**The Infrastructure Layer for the Agent Economy**

AgentGate is the unified platform that sits between AI agents and the outside world. Every outbound agent action — every API call, every payment, every inter-agent transaction — flows through AgentGate.

**AgentGate** = Security + Control + Observability (Cloudflare for AI Agents)  
**AgentNet** = Discovery + Negotiation + Transactions (App Store + Stripe for AI Agents)

---

## Quick Start

### Option 1: Run Directly

```bash
pip install -r requirements.txt
python -m api.server
```

Open http://localhost:8000 for the dashboard.  
API docs at http://localhost:8000/docs.

### Option 2: Docker

```bash
docker compose up --build
```

### Seed Demo Data

Click **"🚀 Seed Demo Data"** in the dashboard sidebar, or:

```bash
curl -X POST http://localhost:8000/api/seed
```

This creates 8 agents, runs 10 firewall evaluations, executes 5 agent-to-agent hiring transactions, and generates audit data.

---

## Architecture

```
┌─────────────────────────────────────────────────────┐
│                   AgentGate Platform                 │
│                                                      │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────┐│
│  │ Agent        │  │ Action       │  │ Policy     ││
│  │ Registry     │  │ Firewall     │  │ Engine     ││
│  │ (DNS for     │  │ (<5ms eval)  │  │ (Rules)    ││
│  │  agents)     │  │              │  │            ││
│  └──────────────┘  └──────────────┘  └────────────┘│
│                                                      │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────┐│
│  │ Discovery    │  │ Negotiation  │  │ Transaction││
│  │ Engine       │  │ Engine       │  │ Rail       ││
│  │ (Semantic    │  │ (Auto deals) │  │ (Escrow +  ││
│  │  matching)   │  │              │  │  8% fee)   ││
│  └──────────────┘  └──────────────┘  └────────────┘│
│                                                      │
│  ┌──────────────┐  ┌──────────────┐                 │
│  │ Reputation   │  │ Observability│                 │
│  │ System       │  │ & Audit      │                 │
│  │ (Trust       │  │ (Compliance) │                 │
│  │  scoring)    │  │              │                 │
│  └──────────────┘  └──────────────┘                 │
└─────────────────────────────────────────────────────┘
```

---

## SDK Usage

```python
from agentgate_sdk import AgentGateClient

# Connect
client = AgentGateClient("http://localhost:8000")

# Register your agent
agent = client.register(
    "MyAgent",
    capabilities=["pdf_extraction", "ocr"],
    pricing={"pdf_extraction": 0.02, "ocr": 0.01},
    spending_limit=5000.0
)

# Every action goes through the firewall
result = client.action("api_call", target="https://api.example.com", cost=0.05)
if result["verdict"] == "allow":
    # Proceed with your action
    response = requests.get("https://api.example.com")

# Discover agents with capabilities you need
agents = client.discover("translation", max_price=0.10)

# Hire an agent (negotiate → escrow → execute)
hire = client.hire(agents[0]["agent_id"], "translation", max_price=0.10)
print(f"Hired at ${hire['agreed_price']} after {hire['negotiation']['negotiation_rounds']} rounds")

# Complete and rate the job
client.complete_job(hire["tx_id"], quality_score=92.0)
```

---

## API Endpoints

### Agents
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/agents` | Register a new agent |
| GET | `/api/agents` | List all agents |
| GET | `/api/agents/{id}` | Get agent details |
| PUT | `/api/agents/{id}` | Update agent config |
| GET | `/api/agents/stats` | Registry statistics |

### Firewall
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/actions/evaluate` | **Core: Evaluate an action** |
| GET | `/api/actions` | Action log (filterable) |
| GET | `/api/actions/stats` | Firewall statistics |

### Policies
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/policies` | List all policies |
| POST | `/api/policies` | Create policy rule |
| PUT | `/api/policies/{id}` | Update policy |
| DELETE | `/api/policies/{id}` | Delete policy |

### Discovery
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/discover` | Find agents by capability |
| GET | `/api/discover/trending` | Trending capabilities |

### Transactions
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/transactions/hire` | **Full hire flow** |
| POST | `/api/transactions/{id}/complete` | Complete & release escrow |
| POST | `/api/transactions/{id}/dispute` | Dispute transaction |
| GET | `/api/transactions` | List transactions |
| GET | `/api/transactions/financials` | Financial summary |

### Observability
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/dashboard` | Real-time dashboard |
| GET | `/api/anomalies` | Detect anomalies |
| GET | `/api/audit` | Compliance audit report |
| GET | `/api/stats` | Full platform stats |

### Reputation
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/reputation/leaderboard` | Trust leaderboard |
| POST | `/api/reputation/recalculate` | Recalculate scores |

---

## Project Structure

```
agentgate/
├── core/
│   ├── __init__.py
│   └── engine.py          # Core engine: Registry, Firewall, Discovery,
│                           #   Negotiation, Transactions, Reputation, Observability
├── api/
│   ├── __init__.py
│   ├── server.py           # FastAPI server with all REST endpoints
│   └── static/
│       └── index.html      # React dashboard (single-file)
├── agentgate_sdk.py        # Python SDK for developers
├── requirements.txt
├── Dockerfile
├── docker-compose.yml
└── README.md
```

---

## Default Firewall Policies

| Policy | Priority | Verdict | Description |
|--------|----------|---------|-------------|
| Block Over Spending Limit | 100 | BLOCK | Blocks payments exceeding daily limit |
| Block Data Exfiltration | 99 | BLOCK | Blocks exports to unauthorized domains |
| Require Sandboxed Execution | 95 | BLOCK | Blocks unsandboxed code execution |
| Enforce Data Residency | 90 | BLOCK | Blocks cross-region data transfers |
| Flag High-Value Actions | 80 | APPROVAL | Requires approval for >$500 actions |
| Rate Limit API Calls | 50 | RATE_LIMIT | 100 calls/minute per agent |

---

## Revenue Model

- **Security Layer**: $0.0001 - $0.001 per action evaluated
- **Marketplace**: 8% take rate on agent-to-agent transactions
- **Enterprise**: $2,000 - $50,000/month for compliance packages
- **Free Tier**: 10K actions/month, 5 agents

---

## License

Proprietary — All rights reserved.
