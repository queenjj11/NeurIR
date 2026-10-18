# NeurIR Python compatibility

## Default app

The default API uses FastAPI, Uvicorn (without optional native extras), HTTPX, and Pydantic. It has an in-project BM25 implementation and does not install NumPy, PyYAML, rank-bm25, PyTorch, or SentenceTransformers. This removes the known PyYAML/C++ build and Torch-wheel failure paths from the normal setup.

From the project root on Windows PowerShell:

```powershell
.\setup-windows.ps1
```

Then run the command printed by the script to start the API. The script uses the Python selected by `python` to create `.venv`; it does not uninstall or modify any system Python installation.

## Optional neural models

Dense bi-encoder inference can run through Ollama’s local HTTP API, avoiding PyTorch and SentenceTransformers in the Python 3.15 environment. Install Ollama separately, pull `nomic-embed-text`, and set `NEURIR_EMBEDDING_PROVIDER=ollama` plus `NEURIR_DENSE_ENABLED=true`. NeurIR batches the query and candidate texts into the `/api/embed` endpoint and computes cosine similarity from the returned real vectors. Cross-encoder inference remains optional and still requires a compatible SentenceTransformers/PyTorch environment.

For the Ollama dense bi-encoder, no Python version change or Python neural stack is needed. Verify `dense_status: active` in a search response or `/api/lab`. The cross-encoder and training scripts still require a separate environment with compatible PyTorch/SentenceTransformers versions.
