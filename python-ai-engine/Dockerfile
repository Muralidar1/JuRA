FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Install CPU-only PyTorch from the official PyTorch CPU wheel index and lock it
# via a pip constraint so requirements.txt cannot silently replace it with a CUDA build.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch

COPY requirements.txt .
RUN python -c "import torch; print(f'torch=={torch.__version__}')" > /tmp/torch-constraint.txt && \
    pip install --no-cache-dir --timeout 120 --retries 10 --extra-index-url https://download.pytorch.org/whl/cpu -c /tmp/torch-constraint.txt -r requirements.txt && \
    rm -f /tmp/torch-constraint.txt && \
    python -c "import subprocess, torch, sentence_transformers; assert '+cpu' in torch.__version__, torch.__version__; assert not torch.cuda.is_available(); pkgs = subprocess.check_output(['pip', 'list'], text=True); assert not any('nvidia' in l.lower() or 'cuda' in l.lower() for l in pkgs.splitlines())"

COPY app ./app
RUN useradd -m -u 10001 jura && chown -R jura:jura /app
USER jura

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
