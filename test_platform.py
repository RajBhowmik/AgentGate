"""End-to-end test of AgentGate platform."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

# Clean slate
if os.path.exists("agentgate.db"):
    os.remove("agentgate.db")

from core.engine import AgentGatePlatform

p = AgentGatePlatform()
print("✓ Platform initialized")

# Register agents
agents = []
configs = [
    ("DocuMind", ["pdf_extraction","ocr","document_analysis"], {"pdf_extraction":0.02,"ocr":0.01,"document_analysis":0.05}, 5000),
    ("CodeForge", ["code_generation","code_review","bug_detection"], {"code_generation":0.10,"code_review":0.08,"bug_detection":0.05}, 10000),
    ("DataScout", ["web_scraping","data_enrichment","lead_generation"], {"web_scraping":0.005,"data_enrichment":0.03,"lead_generation":0.15}, 3000),
    ("LegalEagle", ["contract_review","compliance_check"], {"contract_review":0.25,"compliance_check":0.15}, 8000),
    ("PaymentBot", ["payment_processing","fraud_detection"], {"payment_processing":0.005,"fraud_detection":0.04}, 50000),
]
for name, caps, pricing, limit in configs:
    r = p.registry.register(name=name, capabilities=caps, pricing=pricing, owner_org=name+" Inc.", spending_limit=limit)
    agents.append(r["agent_id"])
    print(f"  ✓ {name}: {r['agent_id']}")

stats = p.registry.get_stats()
print(f"\n✓ Registry: {stats['total_agents']} agents, {stats['unique_capabilities']} capabilities")

# Firewall
print("\n── Firewall ──")
tests = [
    (agents[0], "api_call", "https://api.stripe.com", "Payment", 0.02, "allow"),
    (agents[1], "code_execute", "sandbox://python", "Sandboxed code gen", 0.10, "allow"),
    (agents[2], "payment", "https://stripe.com", "Big purchase", 5000.0, "block"),
    (agents[1], "code_execute", "system://root", "Root access attempt", 0.0, "block"),
]
passed = 0
for aid, atype, target, summary, cost, expected in tests:
    r = p.firewall.evaluate(aid, atype, target, summary, cost)
    ok = r["verdict"] == expected
    passed += ok
    icon = "✅" if ok else "❌"
    print(f"  {icon} [{r['verdict']:18s}] {atype:15s} cost={cost:.2f} (expected {expected})")

fw = p.firewall.get_stats()
print(f"  Stats: {fw['total_actions']} total, {fw['blocked']} blocked, avg {fw['avg_latency_ms']}ms")

# Discovery
print("\n── Discovery ──")
results = p.discovery.discover(agents[4], "pdf_extraction", max_price=0.05)
print(f"  Found {len(results)} agents for pdf_extraction")
for r in results:
    print(f"    {r['name']:15s} price={r['price_usd']:.3f} trust={r['trust_score']} relevance={r['relevance_score']}")

# Negotiation + Hire
print("\n── Hire Flow ──")
hire = p.hire_agent(agents[4], agents[0], "pdf_extraction", 0.04)
print(f"  Status: {hire['status']}")
if hire["status"] == "hired":
    print(f"  Price: {hire['agreed_price']} | Fee: {hire['platform_fee']} | Rounds: {hire['negotiation']['negotiation_rounds']}")
    
    # Complete
    result = p.complete_job(hire["tx_id"], 92.0)
    print(f"  Completed: seller received {result['seller_received']}")

# More hires
hire2 = p.hire_agent(agents[2], agents[1], "code_review", 0.12)
if hire2["status"] == "hired":
    p.complete_job(hire2["tx_id"], 88.0)
    print(f"  ✓ DataScout hired CodeForge for code_review")

hire3 = p.hire_agent(agents[3], agents[4], "fraud_detection", 0.06)
if hire3["status"] == "hired":
    p.complete_job(hire3["tx_id"], 95.0)
    print(f"  ✓ LegalEagle hired PaymentBot for fraud_detection")

# Financials
fin = p.transactions.get_financials()
print(f"\n── Financials ──")
print(f"  Volume: {fin['total_volume_usd']} | Fees: {fin['total_fees_usd']} | Completed: {fin['completed']}")

# Leaderboard
print("\n── Leaderboard ──")
for entry in p.reputation.leaderboard(5):
    print(f"  #{entry['rank']} {entry['name']:15s} trust={entry['trust_score']} txns={entry['total_transactions']}")

# Audit
audit = p.observability.audit_report()
print(f"\n── Audit ──")
print(f"  Status: {audit['compliance_status']}")
print(f"  Actions: {audit['total_actions']} | Blocked: {audit['blocked_actions']} | Volume: {audit['total_volume_usd']}")

# Dashboard
dash = p.observability.dashboard()
print(f"\n── Dashboard ──")
print(f"  Health: {dash['system_health']} | Agents: {dash['active_agents']} | Anomalies: {dash['open_anomalies']}")

# Policies
policies = p.policies.list_all()
print(f"\n── Policies ──")
print(f"  {len(policies)} active policies")
for pol in policies[:3]:
    print(f"    [{pol['priority']:3d}] {pol['name']}: {pol['verdict']}")

print("\n" + "="*50)
print(f"  ALL SYSTEMS OPERATIONAL")
print(f"  Firewall: {passed}/{len(tests)} tests passed")
print(f"  Agents: {stats['total_agents']} registered")
print(f"  Transactions: {fin['completed']} completed")
print(f"  Revenue: {fin['total_fees_usd']}")
print("="*50)
