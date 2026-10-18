"""Fine-tune a query/document cross-encoder from human-labelled TSV pairs.

TSV header: query<TAB>document<TAB>relevance
Use binary relevance labels 0/1 for this baseline. Hold out complete queries for
validation; never randomly split pairs from the same query across train/test.
"""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path


def read_examples(path: Path):
    from sentence_transformers import InputExample
    rows = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"query", "document", "relevance"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("TSV header must contain query, document, relevance")
        for line_no, row in enumerate(reader, 2):
            query = (row.get("query") or "").strip()
            document = (row.get("document") or "").strip()
            if not query or not document:
                raise ValueError(f"{path}:{line_no}: query and document must be non-empty")
            try:
                label = float(row["relevance"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"{path}:{line_no}: relevance must be 0 or 1") from exc
            if label not in (0.0, 1.0):
                raise ValueError(f"{path}:{line_no}: this baseline expects binary relevance 0 or 1")
            rows.append(InputExample(texts=[query, document], label=label))
    if len(rows) < 16:
        raise ValueError("Provide at least 16 labelled pairs; this is only a minimum for running the script, not a sufficient research dataset.")
    if len({round(x.label) for x in rows}) < 2:
        raise ValueError("Training data must contain both relevant (1) and non-relevant (0) pairs")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path, help="Training TSV with query/document/relevance")
    parser.add_argument("--output", default="models/neurir-cross-encoder", type=Path)
    parser.add_argument("--base-model", default="cross-encoder/ms-marco-MiniLM-L-6-v2")
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=2e-5)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 2:
        parser.error("--epochs must be >= 1 and --batch-size must be >= 2")

    from torch.utils.data import DataLoader
    from sentence_transformers import CrossEncoder
    examples = read_examples(args.train)
    model = CrossEncoder(args.base_model, num_labels=1)
    loader = DataLoader(examples, shuffle=True, batch_size=args.batch_size)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    model.fit(
        train_dataloader=loader,
        epochs=args.epochs,
        warmup_steps=max(1, int(len(loader) * args.epochs * 0.1)),
        optimizer_params={"lr": args.learning_rate},
        output_path=str(args.output),
        show_progress_bar=True,
    )
    print(json.dumps({"status":"trained", "examples":len(examples), "epochs":args.epochs,
                      "base_model":args.base_model, "saved_model":str(args.output),
                      "training_objective":"Cross-encoder supervised regression on binary relevance labels",
                      "evaluation":"Not run. Evaluate on disjoint held-out queries and qrels before claiming gains."}, indent=2))

if __name__ == "__main__":
    main()
