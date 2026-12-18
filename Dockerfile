FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app
COPY requirements-vertex.txt ./
RUN pip install --no-cache-dir -r requirements-vertex.txt

COPY server.py returns_agent.py returns_policy.py ./
COPY lou_orchestrator/__init__.py lou_orchestrator/guards.py lou_orchestrator/runtime.py lou_orchestrator/workflow.py ./lou_orchestrator/
COPY factory/confirmation_contract.py factory/storage.py factory/intake_fixtures.py ./factory/
COPY data/orders.json ./data/
COPY frontend/index.html frontend/app.js frontend/style.css frontend/favicon.svg ./frontend/

USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["python", "server.py", "--host", "0.0.0.0", "--public-preview", "--returns", "/tmp/returns-lab/returns.sqlite3"]
