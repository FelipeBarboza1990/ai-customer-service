"""Avalia o classificador e grava docs/model_report.md.

Dois conjuntos escritos à mão, ambos dados de demonstração:
- tickets_eval.csv: usado durante o desenvolvimento. Depois da primeira avaliação (70,8%), as frases
  de treino foram ampliadas olhando os erros; por isso o número desse conjunto não é uma medida cega.
- tickets_holdout.csv: escrito depois desse ajuste e nunca usado para mudar o treino. É a medida honesta.

Uso: python -m app.ml.evaluate
"""

from pathlib import Path

from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from app.ml.model import EVAL_PATH, load_csv, train

HOLDOUT_PATH = EVAL_PATH.with_name("tickets_holdout.csv")
REPORT_PATH = Path(__file__).resolve().parents[2] / "docs" / "model_report.md"


def evaluate_file(model, path: Path) -> dict:
    texts, labels = load_csv(path)
    predicted = list(model.predict(texts))
    classes = sorted(set(labels))
    return {
        "n": len(labels),
        "accuracy": accuracy_score(labels, predicted),
        "report": classification_report(labels, predicted, labels=classes, digits=3, zero_division=0),
        "matrix": confusion_matrix(labels, predicted, labels=classes),
        "classes": classes,
        "errors": [(t, y, p) for t, y, p in zip(texts, labels, predicted, strict=True) if y != p],
    }


def evaluate() -> dict[str, dict]:
    model = train(save=True)
    return {"holdout": evaluate_file(model, HOLDOUT_PATH), "eval": evaluate_file(model, EVAL_PATH)}


def _section(title: str, result: dict) -> str:
    classes = result["classes"]
    header = "| real \\ previsto | " + " | ".join(classes) + " |"
    sep = "|---" * (len(classes) + 1) + "|"
    rows = [
        f"| {c} | " + " | ".join(str(v) for v in line) + " |"
        for c, line in zip(classes, result["matrix"], strict=True)
    ]
    errors = "\n".join(f'- "{t}": real `{y}`, previsto `{p}`' for t, y, p in result["errors"]) or "- nenhum"
    return f"""## {title}

**Acurácia:** {result["accuracy"]:.1%} ({result["n"]} chamados)

```
{result["report"]}
```

{header}
{sep}
{chr(10).join(rows)}

Erros:

{errors}
"""


def write_report(results: dict[str, dict]) -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        f"""# Relatório do classificador

Gerado por `python -m app.ml.evaluate`. Modelo: TF-IDF (palavras e n-gramas de caracteres) + regressão
logística, treinado na base sintética `data/demo/tickets_train.csv`.

Todos os arquivos são **dados de demonstração** escritos para este projeto. Os números abaixo medem o
modelo nessas frases; não representam o desempenho em chamados reais de uma empresa.

Como ler os dois números:

- **Holdout** (`tickets_holdout.csv`): escrito depois do último ajuste do treino e nunca usado para
  alterar o modelo ou as frases de treino. É a medida honesta.
- **Desenvolvimento** (`tickets_eval.csv`): na primeira avaliação o modelo acertou 70,8%. Depois disso,
  as frases de treino foram ampliadas olhando os erros; o número atual desse conjunto é otimista.

{_section("Holdout (medida honesta)", results["holdout"])}
{_section("Desenvolvimento (otimista)", results["eval"])}""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    outcome = evaluate()
    write_report(outcome)
    for name, result in outcome.items():
        print(f"{name}: acurácia {result['accuracy']:.1%} ({result['n']} chamados)")
    print(f"Relatório em {REPORT_PATH}")
