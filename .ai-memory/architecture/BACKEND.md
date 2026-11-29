# Backend

The API factory is ../../apps/api/agentflow/api.py. Contracts, graph validation, workflows and execution admission are in contracts.py, graph.py and service.py in the same package. Engine and integration boundaries are engine.py and integrations.py. The runnable worker lives at ../../apps/worker/main.py. Real PostgreSQL integration lives at ../../tests/integration/test_agentflow.py.
