FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml requirements.txt README.md LICENSE setup.py ./
COPY src ./src
COPY config ./config
RUN pip install --no-cache-dir -e .
# Point at an Ollama server reachable from the container
ENV RAG_OLLAMA_BASE_URL=http://host.docker.internal:11434 \
    RAG_LLM_MODEL_NAME=gemma4:e4b
EXPOSE 8080
CMD ["python", "-m", "src", "--server", "--host", "0.0.0.0", "--port", "8080"]
