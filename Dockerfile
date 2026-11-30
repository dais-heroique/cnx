# Image complète CNX : app web + serveur MCP + modèle 3D (CadQuery/OpenCascade)
#   docker build -t cnx .
#   docker run -p 8000:8000 -e ANTHROPIC_API_KEY=... -e CNX_MOT_DE_PASSE=... cnx               (interface web)
#   docker run -p 8765:8765 -e CNX_HOTE=0.0.0.0 cnx python -m cnx.serveur_mcp --http 8765       (MCP HTTP)
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY cnx ./cnx
RUN pip install --no-cache-dir ".[tout]"
COPY api ./api
COPY public ./public
COPY exemples ./exemples

ENV CNX_PUBLIC=0 PYTHONUNBUFFERED=1
EXPOSE 8000 8765
CMD ["uvicorn", "api.index:app", "--host", "0.0.0.0", "--port", "8000"]
