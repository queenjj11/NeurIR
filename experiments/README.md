# Fine-tuning NeurIR models

The neural ranking lab can use pretrained open models or local fine-tuned checkpoints. These scripts are training scaffolds, not evidence that a model improves retrieval. A credible experiment needs enough human-judged scientific queries, disjoint query-level splits, baselines, ablations, and held-out evaluation.

## 1. Neural training environment (optional)

**Do not install the neural stack into the default NeurIR environment on Python 3.15.** PyTorch/SentenceTransformers may not yet provide a compatible Windows wheel set, and model weights can require several gigabytes of disk space. The base app does not need these packages. If you want to train models, create a separate environment using a Python version currently supported by the official PyTorch and SentenceTransformers installation guides, and install their dependencies there. Keep that training environment separate from the lightweight app environment.

These scripts are training scaffolds, not evidence that a model improves retrieval. The API's dense and cross-encoder components only become active when compatible dependencies and model checkpoints are available; otherwise the API reports them as unavailable.

## 2. Train the bi-encoder

Create a UTF-8 JSONL file with one line per query-positive pair:

```json
{"query":"graph neural networks for molecular property prediction","positive_text":"A paper title and abstract judged relevant to the query."}
```

The above is a schema example, not benchmark data. Use real title/abstract text and relevance judgments collected for your project. MultipleNegativesRankingLoss treats other positive documents in a batch as in-batch negatives, so avoid duplicate/near-duplicate positives in a batch where possible.

From the repository root:

```powershell
python experiments/train_biencoder.py --train data/train_pairs.jsonl --output models/neurir-bi-encoder --epochs 2 --batch-size 16
```

## 3. Train the cross-encoder

Create a TSV with the header `query`, `document`, `relevance`, separated by tabs. Use relevance `1` for judged relevant and `0` for judged non-relevant. Include hard, plausible negatives, not only unrelated documents.

```powershell
python experiments/train_cross_encoder.py --train data/train_labels.tsv --output models/neurir-cross-encoder --epochs 1 --batch-size 8
```

Split train/dev/test by **query**, not by individual pairs, to avoid leakage. Keep a test set untouched until final reporting. The scripts do not automatically claim or report evaluation gains.

## 4. Connect local checkpoints to the app

PowerShell, before launching Uvicorn:

```powershell
$env:NEURIR_EMBEDDING_MODEL = "D:\neurir\models\neurir-bi-encoder"
$env:NEURIR_CROSS_ENCODER_MODEL = "D:\neurir\models\neurir-cross-encoder"
$env:NEURIR_DENSE_ENABLED = "auto"
$env:NEURIR_CROSS_ENCODER_ENABLED = "auto"
```

Then restart the API. In the ranking lab, verify that the named local models show as active. Model loading and first inference can be slow.

## 5. Evaluation protocol

Use held-out queries with relevance judgments and compare lexical-only, dense-only, cross-encoder and hybrid rankings. Report nDCG@10, MRR@10, Recall@K, latency, model versions, data split, and run configuration. `../eval/score.py` computes metrics from run files and qrels. Never use training pairs as the test set or invent accuracy numbers.
