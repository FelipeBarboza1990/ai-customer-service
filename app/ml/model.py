"""Treino e uso do classificador de categoria (TF-IDF + regressão logística).

O modelo é treinado com a base sintética de data/demo/tickets_train.csv e guardado em
app/ml/model.joblib. Se o arquivo não existir (por exemplo, num clone novo), é treinado na
primeira classificação: leva cerca de um segundo.
"""

import csv
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.ml.dataset import TRAIN_PATH

MODEL_PATH = Path(__file__).with_name("model.joblib")
EVAL_PATH = TRAIN_PATH.with_name("tickets_eval.csv")


@dataclass(frozen=True)
class Prediction:
    category: str
    confidence: float


def load_csv(path: Path) -> tuple[list[str], list[str]]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return [r["text"] for r in rows], [r["category"] for r in rows]


def build_pipeline() -> Pipeline:
    # Palavras (1-2 gramas) pegam o assunto; n-gramas de caracteres toleram erros de digitação e flexões.
    words = TfidfVectorizer(strip_accents="unicode", lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    chars = TfidfVectorizer(
        strip_accents="unicode", lowercase=True, analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True
    )
    features = FeatureUnion([("words", words), ("chars", chars)])
    return Pipeline([("features", features), ("clf", LogisticRegression(max_iter=3000, alpha=0.25))])


def train(save: bool = True) -> Pipeline:
    if not TRAIN_PATH.exists():
        from app.ml.dataset import main as generate_dataset

        generate_dataset()
    texts, labels = load_csv(TRAIN_PATH)
    pipeline = build_pipeline().fit(texts, labels)
    if save:
        joblib.dump(pipeline, MODEL_PATH)
    return pipeline


@lru_cache(maxsize=1)
def get_model() -> Pipeline:
    if MODEL_PATH.exists():
        return joblib.load(MODEL_PATH)
    return train()


def predict(text: str) -> Prediction:
    model = get_model()
    probabilities = model.predict_proba([text])[0]
    best = int(probabilities.argmax())
    return Prediction(category=str(model.classes_[best]), confidence=round(float(probabilities[best]), 4))


if __name__ == "__main__":
    train()
    print(f"Modelo salvo em {MODEL_PATH}")
