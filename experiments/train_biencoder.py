"""Fine-tune a scientific query/document bi-encoder with in-batch negatives.

Input JSONL: one object per line with `query` and `positive_text` strings.
Keep training and evaluation queries disjoint. This script trains a model; it does
not claim quality improvement until evaluated against held-out relevance judgments.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path


def read_pairs(path: Path):
    from sentence_transformers import InputExample
    examples = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            row = json.loads(line)
            query = str(row.get("query", "")).strip()
            positive = str(row.get("positive_text", "")).strip()
            if not query or not positive:
                raise ValueError(f"{path}:{line_no}: each row needs non-empty query and positive_text")
            examples.append(InputExample(texts=[query, positive]))
    if len(examples) < 8:
        raise ValueError("Provide at least 8 judged query-positive pairs; more diverse data is strongly recommended.")
    return examples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path, help="Training JSONL of query/positive_text pairs")
    parser.add_argument("--output", default="models/neurir-bi-encoder", type=Path)
    parser.add_argument("--base-model", default="sentence-transformers/all-MiniLM-L6-v2")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=2e-5)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 2:
        parser.error("--epochs must be >= 1 and --batch-size must be >= 2")

    from torch.utils.data import DataLoader
    from sentence_transformers import SentenceTransformer, losses
    examples = read_pairs(args.train)
    model = SentenceTransformer(args.base_model)
    loader = DataLoader(examples, shuffle=True, batch_size=args.batch_size)
    objective = losses.MultipleNegativesRankingLoss(model)
    warmup_steps = max(1, int(len(loader) * args.epochs * 0.1))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    model.fit(
        train_objectives=[(loader, objective)],
        epochs=args.epochs,
        warmup_steps=warmup_steps,
        optimizer_params={"lr": args.learning_rate},
        output_path=str(args.output),
        show_progress_bar=True,
    )
    print(json.dumps({"status":"trained", "examples":len(examples), "epochs":args.epochs,
                      "base_model":args.base_model, "saved_model":str(args.output),
                      "training_objective":"MultipleNegativesRankingLoss with in-batch negatives",
                      "evaluation":"Not run. Evaluate on disjoint held-out queries and qrels before claiming gains."}, indent=2))

if __name__ == "__main__":
    main()
